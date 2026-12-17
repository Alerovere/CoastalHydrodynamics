"""Grid generation separated from UI and from the downstream run assembler."""
import numpy as np
from .sampling import require, sample_raster
from .geometry import domain_from_side
from .curvilinear import make_grid as make_curvilinear, grid_quality
from .spacing import cross_axis


def generate_grid(info, side_id, *, grid_kind="rectilinear", fine_step_m=30., deep_step_m=30.,
                  along_step_m=30., fine_level_m=-5., nodata_policy="block", max_fill_distance_m=0.,
                  max_nodes=400000, alfa_override=None):
    domain = domain_from_side(info,side_id,alfa_override)
    origin,es,en,L,W = [domain[k] for k in ["origin","es","en","L","W"]]
    fine,deep,along = map(float,[fine_step_m,deep_step_m,along_step_m])
    require(0 < fine <= deep and along > 0, "Richiesto: 0 < passo fine <= passo al largo; passo lungo costa positivo.")
    require(grid_kind in ["rectilinear","curvilinear"], "Tipo di griglia non riconosciuto.")
    cfg = dict(crs=info["crs"], sea_origin_xy_m=origin.tolist(), offshore_angle_deg=(270-domain["alfa_deg"]) % 360,
               cross_shore_length_m=L, alongshore_length_m=W, z_sign=info["z_sign"], z_offset_m=info["z_offset"],
               fine_step_m=fine, deep_step_m=deep, along_step_m=along, fine_bed_level_m=fine_level_m,
               max_nodes=max_nodes, nodata_policy=nodata_policy, max_fill_distance_m=max_fill_distance_m,
               shore_profiles=121, shore_sampling_m=max(1.,L/1200), max_angle_deviation_deg=3.)
    if grid_kind == "curvilinear":
        grid = make_curvilinear(info["path"],cfg)
    else:
        def world(S,N):
            return origin[0]+S*es[0]+N*en[0],origin[1]+S*es[1]+N*en[1]
        def sample(x,y):
            return sample_raster(info["path"],x,y,info["crs"],scale=1 if info["z_sign"]=="positive_up" else -1,
                                 offset=info["z_offset"],nodata_policy=nodata_policy,
                                 max_fill_distance_m=max_fill_distance_m,allow_nodata=True)
        if np.isclose(fine,deep):
            s = cross_axis(L,fine,deep,max_nodes=max_nodes)
        else:
            ps,pn = np.meshgrid(np.linspace(0,L,min(1501,int(np.ceil(L/5))+1)),np.linspace(0,W,121))
            px,py = world(ps,pn);z,_ = sample(px,py)
            selected = ps[z >= fine_level_m]
            require(selected.size > 0, "Nessuna quota nella fascia fine. Cambia la soglia oppure usa un passo uniforme.")
            start = max(0.,float(selected.min())-3*deep)
            s=cross_axis(L,fine,deep,start,max_nodes)
        require(int(np.ceil(W/along))+1<=max_nodes,"Troppi nodi lungo il bordo: aumenta il passo.")
        n=np.linspace(0,W,int(np.ceil(W/along))+1)
        require(len(s)*len(n) <= max_nodes,f"Griglia da {len(s)*len(n):,} nodi, oltre il limite {max_nodes:,}.")
        S,N=np.meshgrid(s,n);x,y=world(S,N);z,meta=sample(x,y)
        x,y,z=np.round(x,4),np.round(y,4),np.round(z,5)
        quality,_,_=grid_quality(x,y)
        quality["source_topobathy"]=meta
        grid=dict(x=x,y=y,z=z,s=s,n=n,quality=quality,crs=info["crs"],config=cfg)
    grid["domain"]=domain
    grid["grid_kind"]=grid_kind
    grid["source"]=info["path"]
    grid["aoi_path"]=info.get("aoi_path")
    grid["aoi_geometry"]=info.get("aoi_geometry")
    if grid["aoi_geometry"] is not None:
        import shapely
        inside=shapely.intersects(grid["aoi_geometry"].buffer(.001),shapely.points(grid["x"],grid["y"]))
        grid["quality"]["nodes_outside_aoi_envelope_rectangle"]=int((~inside).sum())
    grid["quality"]["remaining_missing_nodes"]=int((~np.isfinite(grid["z"])).sum())
    grid["quality"]["footprint_fully_enclosed"]=True
    grid["quality"]["alfa_generated_deg"]=domain["alfa_deg"]
    return grid


def preview_figure(grid,layers=()):
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    shown=list(layers)[:3]
    fig,axes=plt.subplots(1,1+len(shown),figsize=(8+4*len(shown),7),squeeze=False)
    x,y,z=grid["x"],grid["y"],grid["z"]
    ax=axes[0,0]
    m=ax.pcolormesh(x,y,np.ma.masked_invalid(z),shading="nearest",cmap="terrain",rasterized=True)
    lines=[np.c_[x[j],y[j]] for j in range(0,len(x),max(1,len(x)//35))]
    lines += [np.c_[x[:,i],y[:,i]] for i in range(0,x.shape[1],max(1,x.shape[1]//50))]
    ax.add_collection(LineCollection(lines,linewidths=.35,colors="#173f52"))
    missing=~np.isfinite(z)
    if missing.any():ax.scatter(x[missing],y[missing],s=5,color="red",label="NoData: export bloccato")
    p=np.asarray(grid["domain"]["origin"]);L=grid["domain"]["L"];es=grid["domain"]["es"]
    ax.scatter(*p,c="red",s=30)
    ax.annotate("verso terra",xy=p+.25*L*es,xytext=p,
                arrowprops={"arrowstyle":"->","color":"#b52837","lw":2},color="#b52837")
    ax.set_title(f"{grid['grid_kind']} · alfa={grid['domain']['alfa_deg']:.2f}°")
    fig.colorbar(m,ax=ax,label="Quota (m)",shrink=.75)
    for axis,layer in zip(axes[0,1:],shown):
        m=axis.pcolormesh(x,y,layer["values"],shading="nearest",rasterized=True)
        axis.set_title(layer["name"]);fig.colorbar(m,ax=axis,label=layer["units"],shrink=.75)
    for axis in axes.ravel():
        axis.set_aspect("equal");axis.set_xlabel("X (m)");axis.set_ylabel("Y (m)")
        axis.ticklabel_format(style="plain",useOffset=False);axis.tick_params(axis="x",rotation=25)
    fig.suptitle(f"Copertura dell'impronta · {grid['crs']} · coordinate gia orientate")
    fig.tight_layout()
    return fig
