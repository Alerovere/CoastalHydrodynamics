"""One common interpolated surface, with a rebuilt coastal transition band."""
import numpy as np
import shapely
from shapely.ops import polygonize
from scipy.spatial import Delaunay,cKDTree,QhullError,ConvexHull
from scipy.interpolate import LinearNDInterpolator,CloughTocher2DInterpolator
from rasterio.transform import from_origin
from .io import prepare_aoi,transformed_samples,require


class OverlapChoiceRequired(ValueError):
    def __init__(self,count,preview):
        super().__init__(f'Found {count:,} cells where topography and bathymetry overlap. Choose interpolation, topography or bathymetry and recompute.')
        self.count=count;self.preview=preview


def aggregate_samples(points,priorities,spacing,origin):
    keys=np.floor((points[:,:2]-origin)/spacing).astype('int64')
    _,index=np.unique(keys,axis=0,return_inverse=True)
    best=np.full(index.max()+1,-np.inf);np.maximum.at(best,index,priorities)
    keep=priorities==best[index];ids=index[keep];count=np.bincount(ids,minlength=len(best))
    out=np.column_stack([np.bincount(ids,weights=points[keep,k],minlength=len(best))/np.maximum(count,1) for k in range(3)])
    return out[count>0]


def coastal_regions(context,coast,bathy_points):
    # The coastline reaches 1 m beyond the context (see io.transformed_samples), so it
    # crosses the boundary instead of ending on it; endpoints that land on the boundary only
    # up to rounding error do not split it (observed with GEOS 3.13). Dangles are dropped.
    network=shapely.union_all([context.boundary,coast.intersection(context.buffer(1.0))])
    regions=[p for p in polygonize(network) if context.covers(p.representative_point()) and p.area>1.]
    require(len(regions)>=2,'The coastline does not separate land and sea in the AOI. Complete the line or disable land/sea separation.')
    require(len(bathy_points)>0,'Recognising the sea requires bathymetric elevations below the coastline elevation.')
    seeds=shapely.points(bathy_points[:,:2])
    counts=[int(shapely.intersects(p,seeds).sum()) for p in regions]
    sea=[p for p,c in zip(regions,counts) if c>0];land=[p for p,c in zip(regions,counts) if c==0]
    require(sea and land,'The land/sea separation is ambiguous: check the coastline, the elevation sign and the source roles.')
    return shapely.union_all(land),shapely.union_all(sea),dict(regions=len(regions),bathymetric_samples_per_region=counts)


def interpolate(points,query,method,max_edge_m,max_distance_m):
    require(len(points)>=3 and np.linalg.matrix_rank(points[:,:2]-points[:,:2].mean(axis=0))==2,
            'At least three non-collinear positions are needed to interpolate a 2D surface.')
    center=points[:,:2].mean(axis=0);xy=points[:,:2]-center;q=query-center
    try:tri=Delaunay(xy)
    except QhullError as exc:raise ValueError('Triangulation failed: check the data distribution and duplicates.') from exc
    interpolator=(LinearNDInterpolator if method=='linear' else CloughTocher2DInterpolator)(tri,points[:,2])
    values=interpolator(q)
    simplex=tri.find_simplex(q);inside=simplex>=0
    vertices=xy[tri.simplices]
    largest=np.maximum.reduce([np.linalg.norm(vertices[:,i]-vertices[:,(i+1)%3],axis=1) for i in range(3)])
    edges=np.full(len(query),np.nan);edges[inside]=largest[simplex[inside]]
    distance,nearest=cKDTree(xy).query(q)
    supported=inside&(edges<=max_edge_m)&(distance<=max_distance_m)
    values[~supported]=np.nan
    return values,distance,edges,points[nearest,2]


def offshore_linear_extension(all_points,bathy_points,query):
    """Linear slopes anchored to the interpolated convex-hull edge, continuous at that edge."""
    # Queries still inside the hull use the original linear triangles without the diagnostic support limits.
    linear=LinearNDInterpolator(all_points[:,:2],all_points[:,2])
    output=linear(query);outside=~np.isfinite(output)
    if not outside.any():return output
    hull=ConvexHull(all_points[:,:2]);indices=np.r_[hull.vertices,hull.vertices[0]]
    vertices=all_points[indices];xy=vertices[:,:2]
    ring=shapely.LineString(xy);lengths=np.linalg.norm(np.diff(xy,axis=0),axis=1);cumulative=np.r_[0,np.cumsum(lengths)]
    q=query[outside];at=shapely.line_locate_point(ring,shapely.points(q))
    boundary=shapely.get_coordinates(shapely.line_interpolate_point(ring,at))
    edge=np.clip(np.searchsorted(cumulative,at,side='right')-1,0,len(lengths)-1)
    fraction=(at-cumulative[edge])/lengths[edge]
    boundary_z=vertices[edge,2]*(1-fraction)+vertices[edge+1,2]*fraction
    tree=cKDTree(bathy_points[:,:2]);predictions=[]
    for start in range(0,len(q),512):
        part=q[start:start+512];dist,ix=tree.query(part,k=min(256,len(bathy_points)))
        if dist.ndim==1:dist=dist[:,None];ix=ix[:,None]
        neighbors=bathy_points[ix];delta=neighbors[:,:,:2]-part[:,None,:]
        # A local least-squares plane estimates the gradient; its intercept is replaced by the exact hull-edge value.
        scale=np.maximum(1.,np.std(delta,axis=1).max(axis=1))
        A=np.concatenate([delta/scale[:,None,None],np.ones((*delta.shape[:2],1))],axis=2)
        weights=1/np.maximum(dist,1.)**2
        normal=np.einsum('nki,nk,nkj->nij',A,weights,A)
        rhs=np.einsum('nki,nk,nk->ni',A,weights,neighbors[:,:,2])
        coeff=np.einsum('nij,nj->ni',np.linalg.pinv(normal,rcond=1e-10),rhs)
        gradients=coeff[:,:2]/scale[:,None]
        stop=start+len(part)
        predictions.append(boundary_z[start:stop]+np.sum(gradients*(part-boundary[start:stop]),axis=1))
    output[outside]=np.concatenate(predictions)
    return output


def build_surface(aoi_path,sources,*,resolution_m=5.,context_buffer_m=100.,coastal_band_m=50.,
                  method='linear',max_edge_m=500.,max_distance_m=300.,separate_land_sea=True,
                  fill_distance_m=0.,offshore_linear=True,overlap_policy=None,constrain_coast=True,max_cells=4000000,max_samples=300000,work_crs=None,
                  aoi_layer=None,aoi_crs_if_missing=None,progress=None):
    def report(message):
        if progress:progress(message)
    require(method in ['linear','smooth'],'Interpolation: linear or smooth.')
    require(resolution_m>0 and context_buffer_m>=0 and coastal_band_m>=0,'Invalid step, buffer or blending width.')
    require(max_edge_m>0 and max_distance_m>0 and fill_distance_m>=0,'Invalid support distances.')
    require(len(sources)>0,'Load at least one elevation source.')
    require(overlap_policy in [None,'interpolate','topography','bathymetry'],'Unrecognised overlap choice.')
    aoi=prepare_aoi(aoi_path,layer=aoi_layer,crs_if_missing=aoi_crs_if_missing,work_crs=work_crs)
    context=aoi['geometry'].buffer(context_buffer_m);left,bottom,right,top=context.bounds;r=float(resolution_m)
    left=np.floor(left/r)*r;top=np.ceil(top/r)*r
    width=int(np.ceil((right-left)/r));height=int(np.ceil((top-bottom)/r))
    require(width*height<=max_cells,f'Raster of {width*height:,} cells exceeds the limit of {max_cells:,}. Increase the step.')
    transform=from_origin(left,top,r,r)
    gx,gy=np.meshgrid(left+(np.arange(width)+.5)*r,top-(np.arange(height)+.5)*r)
    chunks=[];metadata=[];coasts=[]
    for i,spec in enumerate(sources):
        report(f'Reading and transforming source {i+1}/{len(sources)}: {spec["path"]}')
        samples,meta=transformed_samples(spec,aoi,context,gx,gy,transform)
        coast=meta.pop('coast_geometry',None)
        if coast is not None and not coast.is_empty:coasts.append(coast)
        chunks.append(samples);metadata.append(meta)
    coast=shapely.union_all(coasts) if coasts else None
    level=float(np.median(np.concatenate([p[:,2] for p,m in zip(chunks,metadata) if m['role']=='coastline']))) if coasts else 0.
    region_report=None;land=sea=None
    if coast is not None and separate_land_sea:
        bathy=[p[p[:,2]<level-1e-6] for p,m in zip(chunks,metadata) if m['role']=='bathymetry']
        require(bool(bathy),'Provide at least one bathymetric source to separate land and sea.')
        land,sea,region_report=coastal_regions(context,coast,np.concatenate(bathy))
    constrained=bool(constrain_coast and coast is not None)
    if constrained:
        require(land is not None,'The coastal constraint requires land/sea separation. Enable it or disable the constraint.')
        coast_values=np.concatenate([p[:,2] for p,m in zip(chunks,metadata) if m['role']=='coastline'])
        require(np.ptp(coast_values)<1e-6,'For the constraint choose one uniform elevation for all coastlines.')
    origin=np.array([left,top])
    aoi_mask=shapely.intersects(aoi['geometry'],shapely.points(gx,gy))
    require(aoi_mask.any(),'AOI smaller than the chosen output step.')
    query=np.c_[gx[aoi_mask],gy[aoi_mask]]
    groups={};group_results={}
    for role in ['topography','bathymetry']:
        pp=[];priorities=[]
        for p,m in zip(chunks,metadata):
            if m['role']==role:selected=p
            elif m['role']=='mixed':selected=p[p[:,2]>=level] if role=='topography' else p[p[:,2]<level]
            else:continue
            pp.append(selected);priorities.append(np.full(len(selected),m['priority']))
        if not pp or sum(map(len,pp))==0:
            groups[role]=np.empty((0,3));group_results[role]=np.full(len(query),np.nan);continue
        points=aggregate_samples(np.concatenate(pp),np.concatenate(priorities),r,origin)
        require(len(points)<=max_samples,f'Too many {role} samples: increase the step or the limit.')
        report(f'Separate {role} interpolation: {len(points):,} samples.')
        groups[role]=points
        group_results[role]=interpolate(points,query,method,max_edge_m,max_distance_m)[0]
    tz,bz=group_results['topography'],group_results['bathymetry']
    tvalid,bvalid=np.isfinite(tz),np.isfinite(bz);overlap=tvalid&bvalid
    require(any(len(p)>0 for p in groups.values()),'Load at least one elevation source besides the coastline.')
    topo_grid=np.full(gx.shape,np.nan);topo_grid[aoi_mask]=tz
    bathy_grid=np.full(gx.shape,np.nan);bathy_grid[aoi_mask]=bz
    overlap_grid=np.zeros(gx.shape,bool);overlap_grid[aoi_mask]=overlap
    if overlap.any() and overlap_policy is None and not constrained:
        raise OverlapChoiceRequired(int(overlap.sum()),dict(x=gx,y=gy,topography=topo_grid,bathymetry=bathy_grid,overlap=overlap_grid,crs=aoi['crs']))
    baseline=np.where(tvalid,tz,bz);selected=baseline.copy()
    if overlap_policy=='bathymetry':selected[overlap]=bz[overlap]
    elif overlap_policy=='interpolate' and overlap.any():
        from scipy.ndimage import distance_transform_edt
        dt=distance_transform_edt(np.pad(np.isfinite(topo_grid),1))[1:-1,1:-1][aoi_mask]*r
        db=distance_transform_edt(np.pad(np.isfinite(bathy_grid),1))[1:-1,1:-1][aoi_mask]*r
        wt=np.minimum(dt,max(coastal_band_m,r));wb=np.minimum(db,max(coastal_band_m,r))
        if coast is not None and land is not None:
            signed=shapely.distance(shapely.points(query),coast)
            signed[shapely.intersects(sea,shapely.points(query))]*=-1
            wt*=np.exp(np.clip(signed/max(coastal_band_m,r),-4,4))
        weight=wt/np.maximum(wt+wb,1e-10)
        selected[overlap]=weight[overlap]*tz[overlap]+(1-weight[overlap])*bz[overlap]
    baseline=selected.copy()
    constraint_result=None
    if constrained:
        from .coastal import coast_constrained_surface
        constraint_result=coast_constrained_surface(groups,coast,land,sea,query,gx,gy,transform,
            level=level,resolution=r,shore_width=coastal_band_m,method=method,max_edge=max_edge_m,max_distance=max_distance_m)
        values=constraint_result['values'];nearest=constraint_result['nearest'];edges=constraint_result['edges']
        land=constraint_result['land'];sea=constraint_result['sea']
        supported=np.isfinite(values)
        d=shapely.distance(shapely.points(query),constraint_result['constraint_coast'])
        reconciled=supported&(d<max(coastal_band_m,r))
        points=np.r_[np.c_[query[supported],values[supported]],constraint_result['constraints']]
        require(len(points)<=max_samples,f'Merge of {len(points):,} samples: increase the step or the limit.')
        report(f"Coastal constraint at {level:g} m; {constraint_result['statistics']['inferred_emergent_components']} observed emergent features preserved.")
        for p,m in zip(chunks,metadata):
            m['removed_for_coastal_reinterpolation']=0;m['used_samples']=len(p)
            if m['role']=='coastline':m['coast_constraints_used']=len(p)
            elif m['role'] in ['topography','bathymetry']:
                domain=land if m['role']=='topography' else sea
                accepted=shapely.intersects(domain,shapely.points(p[:,:2]))
                if m['role']=='bathymetry':accepted&=p[:,2]<level
                m['used_samples']=int(accepted.sum());m['excluded_wrong_domain_samples']=int((~accepted).sum())
    else:
        reconciled=np.zeros(len(query),bool)
        if coastal_band_m>0:
            from scipy.ndimage import distance_transform_edt
            if overlap_policy=='topography':anchors=tvalid;secondary=bvalid&~tvalid
            elif overlap_policy=='bathymetry':anchors=bvalid;secondary=tvalid&~bvalid
            else:
                anchors=overlap;secondary=tvalid^bvalid
                if sea is not None:secondary&=shapely.intersects(sea,shapely.points(query))
            if anchors.any():
                anchor_grid=np.zeros(gx.shape,bool);anchor_grid[aoi_mask]=anchors
                distances,indices=distance_transform_edt(~anchor_grid,sampling=r,return_indices=True)
                selected_grid=np.full(gx.shape,np.nan);selected_grid[aoi_mask]=selected
                neighbor=selected_grid[indices[0],indices[1]][aoi_mask]
                d=distances[aoi_mask]
                reconciled=secondary&(d<coastal_band_m)&np.isfinite(neighbor)
                fade=np.clip(d[reconciled]/coastal_band_m,0,1);fade=fade*fade*(3-2*fade)
                selected[reconciled]=(1-fade)*neighbor[reconciled]+fade*selected[reconciled]
        supported=np.isfinite(selected)
        # Preserve the selected onland/bathymetric surfaces. Rebuild only gaps between them.
        fusion=[np.c_[query[supported],selected[supported]]];fusion_priorities=[np.full(supported.sum(),100.)]
        for p,m in zip(chunks,metadata):
            m['removed_for_coastal_reinterpolation']=0;m['used_samples']=len(p)
            if m['role']!='coastline':continue
            distance_to_grid,ix=cKDTree(query).query(p[:,:2])
            use=(distance_to_grid<=2*r)&~supported[ix]
            fusion.append(p[use]);fusion_priorities.append(np.zeros(use.sum()))
            m['coast_constraints_used_in_gaps']=int(use.sum())
        points=aggregate_samples(np.concatenate(fusion),np.concatenate(fusion_priorities),r,origin)
        require(len(points)<=max_samples,f'Merge of {len(points):,} samples: increase the step or the limit.')
        report(f'Merging and gap blending: {len(points):,} samples; overlap {overlap.sum():,} cells ({overlap_policy or "none"}).')
        values,distance,edges,nearest=interpolate(points,query,method,max_edge_m,max_distance_m)
    observation_groups=constraint_result['observations'] if constrained else groups
    raw_observations=np.concatenate([p for p in observation_groups.values() if len(p)])
    distance=constraint_result['distance'] if constrained else cKDTree(raw_observations[:,:2]).query(query)[0]
    if not constrained:values[supported]=selected[supported]
    linear_filled=np.zeros(len(query),bool)
    if offshore_linear and len(groups['bathymetry'])>0:
        bp=observation_groups['bathymetry'];bp=bp[bp[:,2]<level]
        if len(bp)>=3:
            if sea is not None:water=shapely.intersects(sea,shapely.points(query))
            else:
                # Without a coast partition, only extrapolate where the closest observation is below the coast reference.
                water=nearest<level
            linear_filled=(~np.isfinite(values))&water
            if linear_filled.any():
                report(f'Linear offshore extension to the AOI: {linear_filled.sum():,} cells.')
                extension_points=points
                if constrained:
                    extension_points=points[shapely.intersects(sea,shapely.points(points[:,:2]))&(points[:,2]<=level)]
                values[linear_filled]=offshore_linear_extension(extension_points,bp,query[linear_filled])
                if constrained:values[linear_filled]=np.minimum(values[linear_filled],level)
    unsupported=~np.isfinite(values);filled=unsupported&(distance<=fill_distance_m) if fill_distance_m>0 else np.zeros(len(query),bool)
    values[filled]=nearest[filled]
    if constrained:
        constraint_result['statistics']['open_water_positive_cells']=int((shapely.intersects(sea,shapely.points(query))&(values>level+1e-10)).sum())
        observed=observation_groups['topography']
        dd,ix=cKDTree(query).query(observed[:,:2]);aligned=(dd<1e-7)&np.isfinite(values[ix])
        constraint_result['statistics']['observed_topography_nodes_checked']=int(aligned.sum())
        constraint_result['statistics']['observed_topography_max_change_m']=float(np.max(np.abs(values[ix[aligned]]-observed[aligned,2]))) if aligned.any() else None
    z=np.full(gx.shape,np.nan);z[aoi_mask]=values
    before=np.full(gx.shape,np.nan);before[aoi_mask]=baseline
    distance_grid=np.full(gx.shape,np.nan);distance_grid[aoi_mask]=distance
    edge_grid=np.full(gx.shape,np.nan);edge_grid[aoi_mask]=edges
    coast_distance=shapely.distance(shapely.points(gx,gy),coast) if coast is not None else np.full(gx.shape,np.inf)
    in_band=aoi_mask&(coast_distance<coastal_band_m)
    flags=np.zeros(gx.shape,dtype='uint8');flags[aoi_mask]=1
    reconstructed=np.zeros(gx.shape,bool);reconstructed[aoi_mask]=~supported
    flags[in_band&reconstructed]=2
    flags.flat[np.flatnonzero(aoi_mask)[reconciled]]=2
    locations=np.flatnonzero(aoi_mask);flags.flat[locations[linear_filled]]=3;flags.flat[locations[filled]]=5;flags[aoi_mask&~np.isfinite(z)]=4
    finite=z[np.isfinite(z)]
    require(len(finite)>0,'No data-supported surface in the AOI: check the CRSs and the distances.')
    dzx=np.abs(np.diff(z,axis=1));dzy=np.abs(np.diff(z,axis=0))
    intertidal=np.isfinite(z)&(np.abs(z-level)<=2)
    deltas=np.r_[dzx[(intertidal[:,:-1]&intertidal[:,1:])&np.isfinite(dzx)],dzy[(intertidal[:-1]&intertidal[1:])&np.isfinite(dzy)]]
    cfg=dict(resolution_m=r,context_buffer_m=context_buffer_m,coastal_band_m=coastal_band_m,method=method,
             max_edge_m=max_edge_m,max_distance_m=max_distance_m,separate_land_sea=separate_land_sea,
             fill_distance_m=fill_distance_m,offshore_linear=offshore_linear,max_cells=max_cells,max_samples=max_samples)
    cfg['overlap_policy']=overlap_policy
    cfg['constrain_coast']=constrained
    if constrained:cfg['coastal_band_role']='coastal transition width; the coastline remains constrained even at width zero'
    quality=dict(aoi_cells=int(aoi_mask.sum()),valid_cells=int(np.isfinite(z[aoi_mask]).sum()),
                 missing_cells=int((~np.isfinite(z[aoi_mask])).sum()),outside_aoi_cells=int((~aoi_mask).sum()),
                 aggregated_samples=len(points),baseline_samples=sum(len(p) for p in groups.values()),coastal_band_cells=int(in_band.sum()),
                 overlap_cells=int(overlap.sum()),overlap_policy=overlap_policy,
                 valid_selected_cells_preserved=int(supported.sum()-reconciled.sum()),secondary_transition_cells=int(reconciled.sum()),
                 filled_by_nearest=int(filled.sum()),max_fill_distance_m=float(distance[filled].max()) if filled.any() else 0.,
                 offshore_linear_cells=int(linear_filled.sum()),
                 offshore_linear_max_distance_to_data_m=float(distance[linear_filled].max()) if linear_filled.any() else 0.,
                 z_range_m=[float(finite.min()),float(finite.max())],coast_level_m=level,coastal_partition=region_report,
                 intertidal_max_adjacent_delta_m=float(deltas.max()) if len(deltas) else None,
                 interpolation_continuity='piecewise-linear C0 on supported triangles' if method=='linear' else 'Clough-Tocher C1 on supported triangles',
                 vertical_reference='Z preserved with explicit per-source sign, unit and offset; no geoid conversion',
                 ready_for_grid=bool(np.isfinite(z[aoi_mask]).all()))
    if constrained:
        quality.update(constraint_result['statistics'])
        from .coastal import raster_coast_diagnostics
        quality.update(raster_coast_diagnostics(z,gx,gy,coast.intersection(aoi['geometry']),level))
        quality['valid_selected_cells_preserved']=int((supported&np.isfinite(baseline)&np.isclose(values,baseline,atol=1e-9,rtol=0)).sum())
        quality['coast_constraint_band_cells']=int(reconciled.sum())
        quality['secondary_transition_cells']=0
        quality['overlap_policy']='topography_on_land_bathymetry_in_water'
        quality['interpolation_continuity']='C0 separate land/sea TINs with coastal taper; coastline at assigned level; raster sampled at output resolution'
    if overlap.any():quality['overlap_z_difference_m']=[float(np.min(tz[overlap]-bz[overlap])),float(np.max(tz[overlap]-bz[overlap]))]
    land_mask=shapely.intersects(land,shapely.points(gx,gy)) if land is not None else topo_grid>=level
    comparable=land_mask&aoi_mask&np.isfinite(topo_grid)&np.isfinite(z)
    quality['onland_max_change_from_separate_surface_m']=float(np.max(np.abs(z[comparable]-topo_grid[comparable]))) if comparable.any() else None
    # Crop the context grid back to the smallest north-up rectangle containing the AOI.
    rows,cols=np.nonzero(aoi_mask);j0,j1,i0,i1=rows.min(),rows.max()+1,cols.min(),cols.max()+1
    sl=np.s_[j0:j1,i0:i1];cropped=from_origin(left+i0*r,top-j0*r,r,r)
    return dict(aoi=aoi,crs=aoi['crs'],z=z[sl],baseline=before[sl],x=gx[sl],y=gy[sl],
                aoi_mask=aoi_mask[sl],coastal_mask=in_band[sl],flags=flags[sl],distance=distance_grid[sl],
                triangle_edge=edge_grid[sl],transform=cropped,coast=coast,land=land,sea=sea,
                topography=topo_grid[sl],bathymetry=bathy_grid[sl],overlap=overlap_grid[sl],
                config=cfg,quality=quality,sources=metadata,samples=points,
                constraint_coast=constraint_result['constraint_coast'] if constrained else coast,
                inferred_emergent_areas=constraint_result['inferred_emergent_areas'] if constrained else None,
                inferred_emergent_mask=constraint_result['inferred_emergent_mask'][sl] if constrained else np.zeros(z[sl].shape,bool))
