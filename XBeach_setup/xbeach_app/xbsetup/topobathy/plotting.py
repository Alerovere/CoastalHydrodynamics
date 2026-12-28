"""Scientific maps and cross-shore diagnostics, independent of the interface widgets."""
import numpy as np
import shapely
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.colors import Normalize,ListedColormap,BoundaryNorm,LinearSegmentedColormap
from scipy.interpolate import RegularGridInterpolator


def boundary_lines(geometry):
    b=geometry.boundary if geometry.geom_type in ['Polygon','MultiPolygon'] else geometry
    if hasattr(b,'geoms'):
        for g in b.geoms:yield from boundary_lines(g)
    elif hasattr(b,'coords'):yield np.asarray(b.coords)[:,:2]


def make_profiles(result,length_m=200.):
    coast=result['coast']
    if coast is None:return []
    merged=coast.intersection(result['aoi']['geometry'])
    parts=list(merged.geoms) if hasattr(merged,'geoms') else [merged]
    lines=[g for g in parts if g.geom_type=='LineString' and g.length>1]
    if not lines:return []
    cloud=np.concatenate([shapely.get_coordinates(shapely.line_interpolate_point(g,np.linspace(0,g.length,max(2,int(g.length/5)+1)))) for g in lines])
    center=cloud.mean(axis=0);_,_,vt=np.linalg.svd(cloud-center,full_matrices=False)
    along=vt[0]
    if along[1]<0:along=-along
    across=np.array([-along[1],along[0]])
    station=(cloud-center)@along;off=(cloud-center)@across
    xx=result['x'][0];yy=result['y'][:,0][::-1]
    after=RegularGridInterpolator((yy,xx),result['z'][::-1],bounds_error=False,fill_value=np.nan)
    transition=RegularGridInterpolator((yy,xx),(result['flags'][::-1]==2).astype(float),method='nearest',bounds_error=False,fill_value=0)
    profiles=[];t=np.linspace(-length_m,length_m,401)
    for i,fraction in enumerate([.2,.5,.8]):
        at=station.min()+fraction*np.ptp(station);local=np.abs(station-at)<=100
        if local.sum()<3:local=np.abs(station-at)<=200
        beta,intercept=np.polyfit(station[local]-at,off[local],1)
        anchor=center+at*along+intercept*across
        tangent=along+beta*across;tangent/=np.linalg.norm(tangent)
        normal=np.array([-tangent[1],tangent[0]])
        # Use the coast-wide trend over 200 m, rather than the edge of an individual pier.
        crossing=shapely.LineString([anchor-1000*normal,anchor+1000*normal]).intersection(coast)
        candidates=shapely.get_coordinates(crossing)
        if len(candidates):anchor=candidates[np.argmin(np.linalg.norm(candidates-anchor,axis=1))]
        xy=anchor+t[:,None]*normal
        values=after(xy[:,::-1])
        if result.get('sea') is not None:
            water=shapely.intersects(result['sea'],shapely.points(xy));reverse=water[:100].sum()>water[-100:].sum()
        else:reverse=np.nanmean(values[:100])<np.nanmean(values[-100:])
        if reverse:normal=-normal;xy=anchor+t[:,None]*normal;values=after(xy[:,::-1])
        profiles.append(dict(name=f'P{i+1}',distance_m=t,x=xy[:,0],y=xy[:,1],z=values,
                             transition=transition(xy[:,::-1])>.5,
                             cross_shore_normal=normal.tolist(),coast_tangent=tangent.tolist(),coast_window_m=200.,
                             orthogonality_error=float(abs(np.dot(normal,tangent)))))
    return profiles


def preview(result,focus_range_m=5.):
    x,y,z=result['x'],result['y'],result['z'];q=result['quality']
    fig,axes=plt.subplots(1,2,figsize=(15,8.5));fig.subplots_adjust(left=.07,right=.9,bottom=.24,top=.81,wspace=.3)
    extent=[x.min()/1000,x.max()/1000,y.min()/1000,y.max()/1000]
    onland=shapely.intersects(result['land'],shapely.points(x,y)) if result.get('land') is not None else z>=q['coast_level_m']
    land_values=z[onland&np.isfinite(z)];sea_values=z[~onland&np.isfinite(z)]
    land_cm=LinearSegmentedColormap.from_list('onland',['#ede1be','#a6bf7d','#7f7351','#f5f2eb'])
    if len(land_values):
        m=axes[0].imshow(np.ma.masked_where(~onland|~np.isfinite(z),z),extent=extent,origin='upper',cmap=land_cm,
                         norm=Normalize(0 if focus_range_m else min(0,float(land_values.min())),focus_range_m or max(1,float(land_values.max()))),interpolation='nearest')
        cax=axes[0].inset_axes([0,-.20,.44,.035]);fig.colorbar(m,cax=cax,orientation='horizontal',label='Onland elevation (m)',extend='both' if focus_range_m else 'neither')
    if len(sea_values):
        m=axes[0].imshow(np.ma.masked_where(onland|~np.isfinite(z),z),extent=extent,origin='upper',cmap='Blues_r',
                         norm=Normalize(-focus_range_m if focus_range_m else min(-1,float(sea_values.min())),0 if focus_range_m else max(0,float(sea_values.max()))),interpolation='nearest')
        cax=axes[0].inset_axes([.56,-.20,.44,.035]);fig.colorbar(m,cax=cax,orientation='horizontal',label='Bathymetric elevation (m)',extend='both' if focus_range_m else 'neither')
    finite=z[np.isfinite(z)]
    for level,color in [(-5,'#15517e'),(0,'#1b242a'),(5,'#9b4b1b')]:
        if finite.min()<level<finite.max():
            contours=axes[0].contour(x/1000,y/1000,np.ma.masked_invalid(z),levels=[level],colors=[color],linewidths=1.)
            axes[0].clabel(contours,fmt={level:f'{level:+g} m' if level else '0 m'},fontsize=8)
    axes[0].set_title('Continuous topobathymetry',fontweight='bold')
    cm=ListedColormap(['#ffffff','#95b8c5','#f2bd66','#aa7fba','#c44640','#888888'])
    m=axes[1].imshow(result['flags'],extent=extent,origin='upper',cmap=cm,norm=BoundaryNorm(np.arange(7)-.5,6),interpolation='nearest')
    cb=fig.colorbar(m,ax=axes[1],ticks=[1,2,3,4,5],shrink=.75)
    constrained=result['config'].get('constrain_coast',False)
    cb.ax.set_yticklabels(['Interpolated','Coastal constraint' if constrained else 'Junction blending','Linear offshore','Unsupported','Explicit nearest'])
    axes[1].set_title('Coverage and blending',fontweight='bold')
    profiles=make_profiles(result)
    for ax in axes:
        for line in boundary_lines(result['aoi']['geometry']):ax.plot(line[:,0]/1000,line[:,1]/1000,color='#253d4a',lw=1)
        if result['coast'] is not None:
            for line in boundary_lines(result['coast'].intersection(result['aoi']['geometry'])):ax.plot(line[:,0]/1000,line[:,1]/1000,color='#b20b97',ls='--',lw=1.)
        islands=result.get('inferred_emergent_areas')
        if islands is not None and not islands.is_empty:
            for line in boundary_lines(islands):ax.plot(line[:,0]/1000,line[:,1]/1000,color='#238b45',ls=':',lw=1.)
            parts=list(islands.geoms) if hasattr(islands,'geoms') else [islands]
            for i,part in enumerate(sorted(parts,key=lambda g:g.centroid.y)):
                c=part.centroid;ax.annotate(f'I{i+1}',(c.x/1000,c.y/1000),xytext=(8,0),textcoords='offset points',color='#12662c',fontsize=8,fontweight='bold')
        for p in profiles:
            ax.plot(p['x']/1000,p['y']/1000,color='#dd4562',lw=.8)
            ax.text(p['x'][0]/1000,p['y'][0]/1000,p['name'],color='#9a1436',fontsize=9)
        ax.set_aspect('equal');ax.set_xlabel('UTM Easting (km)');ax.set_ylabel('UTM Northing (km)')
        ax.ticklabel_format(useOffset=False,style='plain')
    if result['coast'] is not None:
        handles=[Line2D([0],[0],color='#b20b97',ls='--',label='Coastline from file'),Line2D([0],[0],color='#1b242a',label='Surface 0 m contour')]
        if constrained and q.get('inferred_emergent_components',0):handles.append(Line2D([0],[0],color='#238b45',ls=':',label='Emergent features from DTM'))
        axes[0].legend(handles=handles,loc='upper right',fontsize=7.5,framealpha=.95)
    detail=f"coastline constrained at {q['coast_level_m']:g} m · {q.get('inferred_emergent_components',0)} emergent features from DTM" if constrained else f"junction blending {result['config']['coastal_band_m']:g} m"
    fig.suptitle(f"Topobathymetry · {result['crs']} · step {result['config']['resolution_m']:g} m\n{q['valid_cells']:,}/{q['aoi_cells']:,} cells covered · {detail}",fontweight='bold')
    return fig


def coastal_focus(result):
    fig=preview(result,focus_range_m=5.)
    ax=fig.axes[0];mask=result['aoi_mask']&np.isfinite(result['z'])&(np.abs(result['z']-result['quality']['coast_level_m'])<=5)
    if mask.any():
        ax.set_xlim(result['x'][mask].min()/1000-.05,result['x'][mask].max()/1000+.05)
        ax.set_ylim(result['y'][mask].min()/1000-.05,result['y'][mask].max()/1000+.05)
    ax.set_title('Detail of the −5 / +5 m band',fontweight='bold')
    return fig


def overlap_figure(data):
    fig,axes=plt.subplots(1,3,figsize=(16,5.5),layout='constrained')
    extent=[data['x'].min()/1000,data['x'].max()/1000,data['y'].min()/1000,data['y'].max()/1000]
    for ax,key,title,cm in zip(axes,['topography','bathymetry','overlap'],['Onland surface','Bathymetric surface','Overlap to resolve'],['terrain','Blues_r','RdPu']):
        values=data[key];masked=np.ma.masked_invalid(values) if key!='overlap' else np.ma.masked_where(~values,values)
        m=ax.imshow(masked,extent=extent,origin='upper',cmap=cm,interpolation='nearest')
        if key!='overlap':fig.colorbar(m,ax=ax,label='Elevation (m)',shrink=.7)
        ax.set_title(title);ax.set_aspect('equal');ax.set_xlabel('UTM Easting (km)');ax.set_ylabel('UTM Northing (km)');ax.ticklabel_format(useOffset=False,style='plain')
    fig.suptitle(f"{int(data['overlap'].sum()):,} overlapping cells: choose how to merge the two surfaces",fontweight='bold')
    return fig


def profile_figure(result,profiles=None):
    profiles=make_profiles(result) if profiles is None else profiles
    if not profiles:return None
    constrained=result['config'].get('constrain_coast',False)
    fig,axes=plt.subplots(1,len(profiles),figsize=(15,4.7),squeeze=False,layout='constrained')
    for ax,p in zip(axes.ravel(),profiles):
        ax.fill_between(p['distance_m'],0,1,where=p['transition'],transform=ax.get_xaxis_transform(),color='#f2bd66',alpha=.25,label='Constrained coastal zone' if constrained else 'Junction blending')
        ax.plot(p['distance_m'],p['z'],color='#18759b',lw=2,label='Final surface')
        islands=result.get('inferred_emergent_areas')
        if islands is not None and not islands.is_empty:
            parts=list(islands.geoms) if hasattr(islands,'geoms') else [islands]
            for i,part in enumerate(sorted(parts,key=lambda g:g.centroid.y)):
                inside=shapely.intersects(part,shapely.points(p['x'],p['y']))
                if inside.any():ax.annotate(f'Island I{i+1}',(float(np.mean(p['distance_m'][inside])),float(np.nanmax(p['z'][inside]))),xytext=(0,8),textcoords='offset points',ha='center',color='#12662c',fontsize=8)
        ax.axhline(result['quality']['coast_level_m'],color='#273b43',lw=.8);ax.axvline(0,color='#273b43',lw=.8)
        ax.set_title(p['name'],fontweight='bold');ax.set_xlabel('Distance from coastline (m); positive seaward');ax.set_ylabel('Elevation (m)')
        ax.grid(alpha=.2)
    axes[0,0].legend(fontsize=8);fig.suptitle('Topography–bathymetry blending check',fontweight='bold')
    return fig
