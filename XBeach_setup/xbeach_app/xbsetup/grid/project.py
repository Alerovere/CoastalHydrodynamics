"""Read the portable spatial project emitted by the topobathymetry step."""
from pathlib import Path
import json
from .sampling import require


def read_topobathy_project(path):
    p=Path(path).expanduser().resolve()
    if p.is_dir():p=p/'grid_input.json'
    require(p.is_file(),f'Topobathymetry project not found: {p}')
    data=json.loads(p.read_text(encoding='utf-8'))
    require(data.get('schema')=='xbsetup_grid_input/v1','This file is not a topobathymetry project.')
    require(data.get('ready_for_grid') is True,'The topobathymetry surface has cells without data inside the AOI: resolve them before generating the grid.')
    files={}
    for key in ['topobathy','aoi']:
        require(isinstance(data.get(key),str),f'Path {key} missing in the project.')
        value=Path(data[key]);resolved=(p.parent/value).resolve() if not value.is_absolute() else value
        require(resolved.is_file(),f'Project file missing: {resolved}')
        files[key]=str(resolved)
    coast=p.parent/'coastline.geojson'
    files['coastline']=str(coast.resolve()) if coast.is_file() else None
    return {**data,**files,'project_file':str(p)}
