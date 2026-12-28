"""Save notebook uploads and Shapefile ZIP companions without unsafe paths."""
from pathlib import Path
from datetime import datetime
import io,zipfile,uuid
from .io import require,RASTERS,VECTORS,TABLES


def save_uploads(items,destination,max_bytes=512*1024*1024):
    require(len(items)>0,'Seleziona almeno un file da caricare.')
    require(sum(len(i['content']) for i in items)<=max_bytes,'Caricamento troppo grande: usa percorsi locali o Drive per file oltre 512 MB.')
    out=Path(destination)/f"caricamento_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    allowed=RASTERS|VECTORS|TABLES|{'.shx','.dbf','.prj','.cpg','.qix'}
    pending=[]
    for item in items:
        name=item['name'];require(Path(name).name==name and name not in ['.','..'],'Nome file non valido.')
        content=bytes(item['content'])
        if Path(name).suffix.lower()=='.zip':
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                require(sum(i.file_size for i in archive.infolist())<=max_bytes,'Archivio troppo grande dopo decompressione.')
                for member in archive.infolist():
                    rel=Path(member.filename)
                    require(not rel.is_absolute() and '..' not in rel.parts and '\\' not in member.filename,'Percorso non sicuro nello ZIP.')
                    if not member.is_dir() and rel.suffix.lower() in allowed:
                        pending.append((Path(Path(name).stem)/rel,archive.read(member)))
        else:
            require(Path(name).suffix.lower() in allowed,f'Formato non supportato: {name}')
            pending.append((Path(name),content))
    require(sum(len(data) for _,data in pending)<=max_bytes,'Caricamenti espansi oltre il limite di 512 MB.')
    require(len({str(p) for p,_ in pending})==len(pending),'Nomi duplicati nel caricamento.')
    out.mkdir(parents=True,exist_ok=False)
    for rel,content in pending:
        p=out/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
    return [out/p for p,_ in pending if p.suffix.lower() in RASTERS|VECTORS|TABLES]
