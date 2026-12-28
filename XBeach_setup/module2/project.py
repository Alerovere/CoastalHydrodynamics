"""Read the portable spatial project emitted by notebook 01."""
from pathlib import Path
import json
from .sampling import require


def read_module1_project(path):
    p=Path(path).expanduser().resolve()
    if p.is_dir():p=p/'module2_input.json'
    require(p.is_file(),f'Progetto modulo 1 non trovato: {p}')
    data=json.loads(p.read_text(encoding='utf-8'))
    require(data.get('schema')=='xbeach_module2/input/v1','Questo file non è un progetto spaziale del modulo 1.')
    require(data.get('ready_for_module2') is True,'La superficie del modulo 1 ha celle senza dati dentro AOI: risolvile prima di generare la griglia.')
    files={}
    for key in ['topobathy','aoi']:
        require(isinstance(data.get(key),str),f'Percorso {key} assente nel progetto.')
        value=Path(data[key]);resolved=(p.parent/value).resolve() if not value.is_absolute() else value
        require(resolved.is_file(),f'File di progetto mancante: {resolved}')
        files[key]=str(resolved)
    return {**data,**files,'project_file':str(p)}
