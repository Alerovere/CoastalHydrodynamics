"""Small class-to-value form shared by Manning and erodible-thickness layers."""
import html,hashlib
from pathlib import Path
import numpy as np
import ipywidgets as w
from .vector_classes import read_polygons,polygon_classes
from .sampling import require

ERODIBILITY_STATES=[("Erodibile · 200 m",200.),("Non erodibile · 0 m",0.)]


class ClassValueEditor(w.VBox):
    def __init__(self,path_provider,on_change):
        self.path_provider=path_provider;self.on_change=on_change
        self.gdf=None;self.loaded_path=None;self.fingerprint=None;self.entries=[];self._busy=False;self.role="manning"
        self.load_button=w.Button(description="Leggi GeoJSON e classi",layout=w.Layout(width="auto"))
        self.field=w.Dropdown(description="Attributo classi",options=[("Scegli un attributo",None)],disabled=True,
                              style={"description_width":"140px"},layout=w.Layout(width="95%"))
        self.note=w.HTML("Carica il GeoJSON, scegli l'attributo che identifica le classi e assegna tutti i valori.")
        self.heading=w.HTML();self.rows=w.VBox([],layout=w.Layout(width="100%",max_height="360px",overflow="auto"))
        super().__init__([self.load_button,self.field,self.note,self.heading,self.rows],layout=w.Layout(width="100%"))
        self.load_button.on_click(self.load);self.field.observe(self._field_changed,names="value")

    def invalidate(self):
        self._busy=True
        self.gdf=None;self.loaded_path=None;self.fingerprint=None;self.entries=[]
        self.field.options=[("Scegli un attributo",None)];self.field.value=None;self.field.disabled=True
        self.rows.children=();self.heading.value=""
        self.note.value="Carica il GeoJSON e scegli l'attributo che identifica le classi."
        self._busy=False

    def load(self,_=None):
        self.invalidate();self.on_change()
        try:
            path=Path(self.path_provider()).resolve()
            self.gdf=read_polygons(path);self.loaded_path=path
            self.fingerprint=hashlib.sha256(path.read_bytes()).hexdigest()
            columns=[str(c) for c in self.gdf.columns if c!=self.gdf.geometry.name]
            self.field.options=[("Scegli un attributo",None)]+[(c,c) for c in columns]
            self.field.disabled=not columns
            self.note.value=(f"Letti {len(self.gdf)} elementi. Scegli l'attributo delle classi." if columns else
                             "Il file non contiene attributi: scegli <b>Valore uniforme dentro</b> oppure aggiungi un attributo delle classi al GeoJSON.")
        except Exception as exc:
            self.invalidate();self.note.value=f'<span style="color:#a52233">{html.escape(str(exc))}</span>'

    def _field_changed(self,change):
        if self._busy:return
        self.entries=[];self.rows.children=();self.heading.value="";self.on_change()
        if self.gdf is None or not self.field.value:return
        try:
            classes=polygon_classes(self.gdf,self.field.value)
            binary=self.role=="non_erodible";grain=self.role=="granulometry"
            self.heading.value=("<b>Classe del GeoJSON → erodibile (200 m) oppure non erodibile (0 m)</b>" if binary else
                                "<b>Classe del GeoJSON → D50 e D90 nelle unità input indicate sopra</b>" if grain else
                                "<b>Classe · numero di elementi → valore nelle unità input indicate sopra</b>")
            rows=[]
            for entry in classes:
                if binary:
                    value=w.Dropdown(description="Stato",options=[("Scegli lo stato",None)]+ERODIBILITY_STATES,
                                     style={"description_width":"55px"},layout=w.Layout(width="300px",max_width="100%"))
                else:
                    value=w.Text(value="",placeholder="Valore richiesto",description="D50" if grain else "Valore",
                                 style={"description_width":"55px"},layout=w.Layout(width="220px",max_width="100%"))
                count=entry['feature_count'];noun="elemento" if count==1 else "elementi"
                label=w.HTML(html.escape(f"{entry['label']} · {count} {noun}"),
                             layout=w.Layout(width="300px",max_width="100%"))
                value.observe(lambda change:self.on_change(),names="value")
                record=dict(entry,input=value);widgets=[label,value]
                if grain:
                    d90=w.Text(value="",placeholder="Valore richiesto",description="D90",style={"description_width":"55px"},layout=w.Layout(width="220px",max_width="100%"))
                    d90.observe(lambda change:self.on_change(),names="value")
                    record["d90_input"]=d90;widgets.append(d90)
                self.entries.append(record)
                rows.append(w.HBox(widgets,layout=w.Layout(flex_flow="row wrap",width="100%",padding="5px 0",border_bottom="1px solid #e6edf2")))
            self.rows.children=tuple(rows)
            self.note.value=(f"{len(classes)} classi lette dal GeoJSON. Associa ogni classe a uno dei due stati fisici." if binary else
                             f"{len(classes)} classi lette dal GeoJSON. Completa D50 e D90 per ogni classe." if grain else
                             f"{len(classes)} classi rilevate. Inserisci un valore per ogni classe, anche per eventuali valori mancanti.")
        except Exception as exc:
            self.note.value=f'<span style="color:#a52233">{html.escape(str(exc))}</span>'

    def clear_values(self):
        for entry in self.entries:
            entry["input"].value=None if isinstance(entry["input"],w.Dropdown) else ""
            if "d90_input" in entry:entry["d90_input"].value=""

    def set_role(self,role):
        if self.role==role:return
        self.role=role
        self._field_changed(None)

    def specification(self):
        path=Path(self.path_provider()).resolve()
        require(self.loaded_path==path and self.gdf is not None,"Premi Leggi GeoJSON e classi per caricare il layer.")
        require(hashlib.sha256(path.read_bytes()).hexdigest()==self.fingerprint,
                "Il GeoJSON è cambiato sul disco: premi Leggi GeoJSON e classi e riassegna i valori.")
        require(self.field.value is not None and len(self.entries)>0,"Scegli l'attributo delle classi del GeoJSON.")
        records=[];d90_records=[]
        for entry in self.entries:
            if self.role=="non_erodible":
                value=entry["input"].value
                require(value is not None,f"Assegna lo stato erodibile o non erodibile alla classe {entry['label']}.")
            else:
                raw=entry["input"].value.strip()
                require(bool(raw),f"Assegna un valore alla classe {entry['label']}.")
                try:value=float(raw.replace(",","."))
                except ValueError:raise ValueError(f"Valore non numerico per la classe {entry['label']}.") from None
            require(np.isfinite(value),f"Valore non finito per la classe {entry['label']}.")
            if self.role=="granulometry":
                raw=entry["d90_input"].value.strip()
                require(bool(raw),f"Assegna D90 alla classe {entry['label']}.")
                try:d90=float(raw.replace(",","."))
                except ValueError:raise ValueError(f"D90 non numerico per la classe {entry['label']}.") from None
                require(np.isfinite(d90) and value>0 and d90>=value,
                        f"Classe {entry['label']}: richiesto D90 ≥ D50 > 0.")
                d90_records.append({"class":entry["class"],"value":d90})
            records.append({"class":entry["class"],"value":value})
        spec={"class_field":self.field.value,"class_values":records,"source_sha256":self.fingerprint}
        if self.role=="granulometry":spec["class_values_d90"]=d90_records
        return spec
