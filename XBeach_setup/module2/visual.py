"""Small Web-Mercator raster overlay for the interactive map only."""
import base64,io
import numpy as np
import rasterio
from rasterio.warp import transform_bounds,reproject,Resampling
from rasterio.transform import from_bounds
from PIL import Image
from matplotlib import colormaps,colors


def raster_overlay(path,z_sign="positive_up",z_offset=0,max_size=900):
    with rasterio.open(path) as src:
        left,bottom,right,top=transform_bounds(src.crs,3857,*src.bounds,densify_pts=21)
        aspect=(right-left)/(top-bottom)
        width=min(max_size,max(2,int(max_size*aspect)))
        height=min(max_size,max(2,int(max_size/aspect)))
        dst=np.full((height,width),np.nan,dtype="float32")
        reproject(rasterio.band(src,1),dst,src_transform=src.transform,src_crs=src.crs,
                  src_nodata=src.nodata,dst_transform=from_bounds(left,bottom,right,top,width,height),
                  dst_crs=3857,dst_nodata=np.nan,resampling=Resampling.bilinear)
        dst=dst*src.scales[0]+src.offsets[0]
        dst=dst*(1 if z_sign=="positive_up" else -1)+z_offset
        valid=np.isfinite(dst)
        lo,hi=float(dst[valid].min()),float(dst[valid].max())
        rgba=colormaps["terrain"](colors.Normalize(lo,hi if hi>lo else lo+1)(np.nan_to_num(dst,nan=lo)),bytes=True)
        rgba[~valid,3]=0
        buf=io.BytesIO();Image.fromarray(rgba).save(buf,format="PNG")
        west,south,east,north=transform_bounds(3857,4326,left,bottom,right,top)
    return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode(),((south,west),(north,east)),(lo,hi)
