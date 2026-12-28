"""Small class-to-value form shared by Manning and erodible-thickness layers."""
import html,hashlib
from pathlib import Path
import numpy as np
import ipywidgets as w
from .vector_classes import read_polygons,polygon_classes
from .sampling import require

ERODIBILITY_STATES=[("Erodible · 200 m",200.),("Non-erodible · 0 m",0.)]


class ClassValueEditor(w.VBox):
    def __init__(self,path_provider,on_change):
        self.path_provider=path_provider;self.on_change=on_change
        self.gdf=None;self.loaded_path=None;self.fingerprint=None;self.entries=[];self._busy=False;self.role="manning"
        self.load_button=w.Button(description="Read GeoJSON and classes",layout=w.Layout(width="auto"))
        self.field=w.Dropdown(description="Class attribute",options=[("Choose an attribute",None)],disabled=True,
                              style={"description_width":"140px"},layout=w.Layout(width="95%"))
        self.note=w.HTML("Load the GeoJSON, choose the attribute that identifies the classes and assign every value.")
        self.heading=w.HTML();self.rows=w.VBox([],layout=w.Layout(width="100%",max_height="360px",overflow="auto"))
        super().__init__([self.load_button,self.field,self.note,self.heading,self.rows],layout=w.Layout(width="100%"))
        self.load_button.on_click(self.load);self.field.observe(self._field_changed,names="value")

    def invalidate(self):
        self._busy=True
        self.gdf=None;self.loaded_path=None;self.fingerprint=None;self.entries=[]
        self.field.options=[("Choose an attribute",None)];self.field.value=None;self.field.disabled=True
        self.rows.children=();self.heading.value=""
        self.note.value="Load the GeoJSON and choose the attribute that identifies the classes."
        self._busy=False

    def load(self,_=None):
        self.invalidate();self.on_change()
        try:
            path=Path(self.path_provider()).resolve()
            self.gdf=read_polygons(path);self.loaded_path=path
            self.fingerprint=hashlib.sha256(path.read_bytes()).hexdigest()
            columns=[str(c) for c in self.gdf.columns if c!=self.gdf.geometry.name]
            self.field.options=[("Choose an attribute",None)]+[(c,c) for c in columns]
            self.field.disabled=not columns
            self.note.value=(f"Read {len(self.gdf)} features. Choose the class attribute." if columns else
                             "The file has no attributes: choose <b>Uniform value inside</b> or add a class attribute to the GeoJSON.")
        except Exception as exc:
            self.invalidate();self.note.value=f'<span style="color:#a52233">{html.escape(str(exc))}</span>'

    def _field_changed(self,change):
        if self._busy:return
        self.entries=[];self.rows.children=();self.heading.value="";self.on_change()
        if self.gdf is None or not self.field.value:return
        try:
            classes=polygon_classes(self.gdf,self.field.value)
            binary=self.role=="non_erodible";grain=self.role=="granulometry"
            self.heading.value=("<b>GeoJSON class → erodible (200 m) or non-erodible (0 m)</b>" if binary else
                                "<b>GeoJSON class → D50 and D90 in the input units set above</b>" if grain else
                                "<b>Class · number of features → value in the input units set above</b>")
            rows=[]
            for entry in classes:
                if binary:
                    value=w.Dropdown(description="State",options=[("Choose the state",None)]+ERODIBILITY_STATES,
                                     style={"description_width":"55px"},layout=w.Layout(width="300px",max_width="100%"))
                else:
                    value=w.Text(value="",placeholder="Value required",description="D50" if grain else "Value",
                                 style={"description_width":"55px"},layout=w.Layout(width="220px",max_width="100%"))
                count=entry['feature_count'];noun="feature" if count==1 else "features"
                label=w.HTML(html.escape(f"{entry['label']} · {count} {noun}"),
                             layout=w.Layout(width="300px",max_width="100%"))
                value.observe(lambda change:self.on_change(),names="value")
                record=dict(entry,input=value);widgets=[label,value]
                if grain:
                    d90=w.Text(value="",placeholder="Value required",description="D90",style={"description_width":"55px"},layout=w.Layout(width="220px",max_width="100%"))
                    d90.observe(lambda change:self.on_change(),names="value")
                    record["d90_input"]=d90;widgets.append(d90)
                self.entries.append(record)
                rows.append(w.HBox(widgets,layout=w.Layout(flex_flow="row wrap",width="100%",padding="5px 0",border_bottom="1px solid #e6edf2")))
            self.rows.children=tuple(rows)
            self.note.value=(f"{len(classes)} classes read from the GeoJSON. Assign each class to one of the two physical states." if binary else
                             f"{len(classes)} classes read from the GeoJSON. Fill in D50 and D90 for every class." if grain else
                             f"{len(classes)} classes found. Enter a value for every class, including any missing values.")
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
        require(self.loaded_path==path and self.gdf is not None,"Press Read GeoJSON and classes to load the layer.")
        require(hashlib.sha256(path.read_bytes()).hexdigest()==self.fingerprint,
                "The GeoJSON has changed on disk: press Read GeoJSON and classes and reassign the values.")
        require(self.field.value is not None and len(self.entries)>0,"Choose the class attribute of the GeoJSON.")
        records=[];d90_records=[]
        for entry in self.entries:
            if self.role=="non_erodible":
                value=entry["input"].value
                require(value is not None,f"Assign the erodible or non-erodible state to class {entry['label']}.")
            else:
                raw=entry["input"].value.strip()
                require(bool(raw),f"Assign a value to class {entry['label']}.")
                try:value=float(raw.replace(",","."))
                except ValueError:raise ValueError(f"Non-numeric value for class {entry['label']}.") from None
            require(np.isfinite(value),f"Non-finite value for class {entry['label']}.")
            if self.role=="granulometry":
                raw=entry["d90_input"].value.strip()
                require(bool(raw),f"Assign D90 to class {entry['label']}.")
                try:d90=float(raw.replace(",","."))
                except ValueError:raise ValueError(f"Non-numeric D90 for class {entry['label']}.") from None
                require(np.isfinite(d90) and value>0 and d90>=value,
                        f"Class {entry['label']}: D90 ≥ D50 > 0 required.")
                d90_records.append({"class":entry["class"],"value":d90})
            records.append({"class":entry["class"],"value":value})
        spec={"class_field":self.field.value,"class_values":records,"source_sha256":self.fingerprint}
        if self.role=="granulometry":spec["class_values_d90"]=d90_records
        return spec
