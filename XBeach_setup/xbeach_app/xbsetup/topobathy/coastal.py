"""Coast-constrained surfaces and emergent features inferred only from measured topography."""
import numpy as np
import shapely
from scipy.ndimage import label
from scipy.spatial import cKDTree
from rasterio.features import shapes
from .io import require


def sample_boundary(geometry,step):
    """Keep every original corner, adding samples along each segment."""
    if hasattr(geometry,'geoms'):
        parts=[sample_boundary(g,step) for g in geometry.geoms]
        return np.concatenate(parts) if parts else np.empty((0,2))
    if geometry.is_empty:return np.empty((0,2))
    coordinates=np.asarray(geometry.coords)[:,:2]
    segments=[]
    for a,b in zip(coordinates[:-1],coordinates[1:]):
        n=max(1,int(np.ceil(np.linalg.norm(b-a)/step)))
        segments.append(a+(b-a)*np.linspace(0,1,n+1)[:,None])
    return np.concatenate(segments) if segments else coordinates


def observed_islands(points,shape,transform,land,grid_x,grid_y,level):
    """Preserve every disconnected positive component; never use interpolated coverage.

    At raster resolution the footprint is the union of observed pixel areas, not
    a surveyed shoreline. No area or height threshold removes small structures.
    """
    positive=points[points[:,2]>level]
    mask=np.zeros(shape,bool)
    if len(positive):
        cols=np.floor((positive[:,0]-transform.c)/transform.a).astype(int)
        rows=np.floor((transform.f-positive[:,1])/abs(transform.e)).astype(int)
        inside=(rows>=0)&(rows<shape[0])&(cols>=0)&(cols<shape[1])
        mask[rows[inside],cols[inside]]=True
    components,count=label(mask,np.ones((3,3),dtype=int))
    mainland=shapely.intersects(land,shapely.points(grid_x,grid_y))
    attached=np.unique(components[mainland]);keep=np.setdiff1d(np.arange(1,count+1),attached)
    island_mask=np.isin(components,keep)&mask
    polygons=[]
    if island_mask.any():
        for geometry,value in shapes(island_mask.astype('uint8'),mask=island_mask,transform=transform):
            if value:polygons.append(shapely.geometry.shape(geometry))
    geometry=shapely.union_all(polygons) if polygons else shapely.GeometryCollection()
    return geometry,island_mask,len(keep)


def coast_constrained_surface(groups,coast,land,sea,query,grid_x,grid_y,transform,*,
                              level,resolution,shore_width,method,max_edge,max_distance):
    """Use separate land/sea observations and a continuous coastal boundary.

    Each side uses a TIN tapered to the coast by distances to coast and observations.
    The taper is one at measured points, zero at the coast, and vanishes beyond
    shore_width. Negative marine boundary estimates avoid artificial zero-depth
    connections between islands. A raster resolves the constraint to pixel scale.
    """
    from .surface import interpolate
    islands,island_grid,island_count=observed_islands(groups['topography'],grid_x.shape,transform,
                                                    land,grid_x,grid_y,level)
    model_land=shapely.union_all([land,islands]);model_sea=sea.difference(islands)
    inferred_boundary=islands.boundary if not islands.is_empty else shapely.GeometryCollection()
    boundary=shapely.union_all([coast,inferred_boundary])
    boundary_xy=np.unique(sample_boundary(boundary,resolution/4),axis=0)
    constraint_points=np.c_[boundary_xy,np.full(len(boundary_xy),level)]
    land_query=shapely.intersects(model_land,shapely.points(query))
    values=np.full(len(query),np.nan);nearest=np.full(len(query),np.nan);data_distance=np.full(len(query),np.inf)
    edges=np.full(len(query),np.nan);used={};clipped=0
    for role,domain,select in [('topography',model_land,land_query),('bathymetry',model_sea,~land_query)]:
        p=groups[role]
        valid=shapely.intersects(domain,shapely.points(p[:,:2])) if len(p) else np.zeros(0,bool)
        if role=='bathymetry':valid&=p[:,2]<level
        p=p[valid]
        distance=shapely.distance(shapely.points(p[:,:2]),boundary)
        p=p[distance>1e-8];distance=distance[distance>1e-8]
        used[role]=p
        if not len(p) or not select.any():continue
        tree=cKDTree(p[:,:2]);dist,ix=tree.query(boundary_xy,k=min(8,len(p)))
        if dist.ndim==1:dist=dist[:,None];ix=ix[:,None]
        weights=1/np.maximum(dist,resolution/4)**2
        boundary_z=(weights*p[ix,2]).sum(axis=1)/weights.sum(axis=1)
        augmented=np.r_[p,np.c_[boundary_xy,boundary_z]]
        base,_,edge,_=interpolate(augmented,query[select],method,max_edge,max_distance)
        bounded=np.clip(base,min(level,p[:,2].min()) if role=='topography' else p[:,2].min(),
                        max(level,p[:,2].max()) if role=='topography' else p[:,2].max())
        clipped+=int((np.isfinite(base)&(base!=bounded)).sum())
        d=shapely.distance(shapely.points(query[select]),boundary)
        data_distance[select],nearest_index=tree.query(query[select])
        fraction=np.clip(d/max(shore_width,resolution),0,1)
        weight=1-fraction*fraction*(3-2*fraction)
        factor=1-weight*data_distance[select]/np.maximum(d+data_distance[select],1e-12)
        values[select]=level+(bounded-level)*factor
        nearest[select]=p[nearest_index,2];edges[select]=edge
    d=shapely.distance(shapely.points(query),boundary)
    values[d<1e-8]=level
    require(any(len(p) for p in used.values()),'No elevation is compatible with the land/sea sides defined by the coastline.')
    statistics=dict(coast_constraint=True,coast_constraint_level_m=float(level),
                    coast_constraint_samples=len(constraint_points),
                    inferred_emergent_components=island_count,inferred_emergent_observed_cells=int(island_grid.sum()),
                    island_footprint_method='connected positive observed topography pixels; no interpolated pixels or external layers',
                    topography_samples_used_on_land=len(used['topography']),
                    topography_samples_excluded_from_open_water=len(groups['topography'])-len(used['topography']),
                    marine_bathymetry_samples_used=len(used['bathymetry']),bounded_interpolation_cells=clipped)
    return dict(values=values,nearest=nearest,distance=data_distance,edges=edges,land=model_land,sea=model_sea,
                constraint_coast=boundary,constraints=constraint_points,observations=used,
                inferred_emergent_areas=islands,inferred_emergent_mask=island_grid,statistics=statistics)


def raster_coast_diagnostics(z,x,y,coast,level):
    """Measure the actual sampled raster, rather than only the analytic constraint."""
    from scipy.interpolate import RegularGridInterpolator
    import contourpy
    xy=sample_boundary(coast,abs(x[0,1]-x[0,0])/2)
    sample=RegularGridInterpolator((y[:,0][::-1],x[0]),z[::-1],bounds_error=False,fill_value=np.nan)
    elevations=sample(xy[:,::-1]);valid=np.isfinite(elevations)
    result={}
    if valid.any():
        result['raster_elevation_on_loaded_coast_abs_median_m']=float(np.median(np.abs(elevations[valid]-level)))
        result['raster_elevation_on_loaded_coast_abs_max_m']=float(np.max(np.abs(elevations[valid]-level)))
    lines=contourpy.contour_generator(x=x[0],y=y[:,0],z=np.ma.masked_invalid(z)).lines(level)
    if lines and valid.any():
        contour=shapely.union_all([shapely.LineString(line) for line in lines if len(line)>1])
        distances=shapely.distance(shapely.points(xy[valid]),contour)
        result.update(raster_loaded_coast_to_zero_distance_median_m=float(np.median(distances)),
                      raster_loaded_coast_to_zero_distance_p95_m=float(np.percentile(distances,95)),
                      raster_loaded_coast_to_zero_distance_max_m=float(distances.max()))
    return result
