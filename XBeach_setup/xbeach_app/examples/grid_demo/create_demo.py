"""Recreate the small, entirely synthetic demo (no survey data)."""
from pathlib import Path
import numpy as np
import rasterio
from affine import Affine
import geopandas as gpd
from shapely.geometry import Polygon


def create_demo(folder=None):
    folder=Path(folder or Path(__file__).parent);folder.mkdir(parents=True,exist_ok=True)
    transform=Affine.translation(300000,5032000)*Affine.rotation(28)*Affine.scale(5,-5)
    row,col=np.mgrid[:120,:200]
    s=(col+.5)*5;n=(row+.5)*5
    coast=630+45*np.cos(np.pi*n/600)
    z=(s-coast)*.025
    for name,data in [("topobathy_demo.tif",z),("manning_demo.tif",.025+.015*(s>coast))]:
        with rasterio.open(folder/name,"w",driver="GTiff",height=120,width=200,count=1,
                           dtype="float32",crs="EPSG:32633",transform=transform,nodata=-9999,compress="deflate") as dst:
            dst.write(data.astype("float32"),1)
    corners=[transform*p for p in [(145,35),(175,35),(175,85),(145,85),(145,35)]]
    gpd.GeoDataFrame({"erodible_m":[0.]},geometry=[Polygon(corners)],crs=32633).to_file(folder/"non_erodible_demo.geojson",driver="GeoJSON")
    classes=[]
    for left,right in [(0,60),(65,130),(135,200)]:
        classes.append(Polygon([transform*p for p in [(left,0),(right,0),(right,120),(left,120),(left,0)]]))
    gpd.GeoDataFrame({"class_name":["sand","vegetation","dune"],"code":[1,2,3]},
                     geometry=classes,crs=32633).to_file(folder/"classes_demo.geojson",driver="GeoJSON")
    return folder


if __name__=="__main__":
    create_demo()
