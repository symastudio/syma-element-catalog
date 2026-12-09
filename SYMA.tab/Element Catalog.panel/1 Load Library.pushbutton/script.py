# -*- coding: utf-8 -*-
"""SYMA Element Catalog Load Library
Run in SYMA_Element_Catalog.rvt. Loads (or reloads) every .rfa of the family library and,
optionally, places one instance of every type in a showroom grid: one row per category.
Hosted, face-based, annotation and detail families are loaded but not placed (listed in the report)."""
import os
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import (Transaction, IFamilyLoadOptions, FamilySource, Family, FilteredElementCollector,
                               Level, FamilyInstance, FamilyPlacementType, XYZ, ElementId)
from Autodesk.Revit.DB.Structure import StructuralType
from System.Collections.Generic import List
from pyrevit import forms, script
import syma_wh_common as wh

doc = __revit__.ActiveUIDocument.Document  # noqa: F821
out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, 'Load Library')
except Exception:
    pass
MARK = "SYMA_SHOWROOM"
LEGACY_MARK = MARK   # no older showroom names in the public release
FT = 1 / 0.3048

if doc.IsFamilyDocument:
    forms.alert("Open SYMA_Element_Catalog.rvt (a project file) first.", exitscript=True)
try:
    _SHIFT = __shiftclick__  # noqa: F821  (pyRevit: Shift+click = choose the library folder again)
except NameError:
    _SHIFT = False
root = wh.library_root(forms, ask=_SHIFT, doc=doc)
if not root:
    script.exit()
cfg = wh.load_config()
paths = wh.iter_rfa(root)
place = forms.alert("Load %d families from\n%s\n\nAlso place one instance of every type in the showroom grid?" % (len(paths), root),
                    yes=True, no=True, cancel=True)
if place is None:
    script.exit()


class LoadOpts(IFamilyLoadOptions):
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True


loaded, failed, fams = 0, [], []
with forms.ProgressBar(title="Loading {value}/{max_value}", cancellable=True) as pb:
    for i, p in enumerate(paths):
        if pb.cancelled:
            break
        pb.update_progress(i + 1, len(paths))
        t = Transaction(doc, "SYMA load " + os.path.basename(p))
        t.Start()
        try:
            ref = clr.Reference[Family]()
            ok = doc.LoadFamily(p, LoadOpts(), ref)
            t.Commit()
            fam = ref.Value
            if fam is None:   # already loaded and unchanged: find it by name
                name = os.path.splitext(os.path.basename(p))[0]
                fam = next((f for f in FilteredElementCollector(doc).OfClass(Family) if f.Name == name), None)
            if fam is not None:
                fams.append((fam, os.path.relpath(p, root)))
            loaded += 1
        except Exception as ex:
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()
            failed.append((os.path.relpath(p, root), str(ex)))

skipped = []
placed = 0
if place:
    levels = sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.Elevation)
    if not levels:
        forms.alert("The Element Catalog file needs at least one level.", exitscript=True)
    lvl = levels[0]
    step = float(cfg.get("showroom_spacing_m", 3.0)) * FT
    t = Transaction(doc, "SYMA showroom")
    t.Start()
    old = [e.Id for e in FilteredElementCollector(doc).OfClass(FamilyInstance)
           if (e.LookupParameter("Comments") and e.LookupParameter("Comments").AsString() in (MARK, LEGACY_MARK))]
    if old:
        doc.Delete(List[ElementId](old))
    row_of, col_of = {}, {}
    for fam, rel in sorted(fams, key=lambda x: (x[0].FamilyCategory.Name if x[0].FamilyCategory else "", x[0].Name)):
        cat = fam.FamilyCategory.Name if fam.FamilyCategory else "?"
        ptype = fam.FamilyPlacementType
        if ptype not in (FamilyPlacementType.OneLevelBased, FamilyPlacementType.TwoLevelsBased):
            skipped.append((rel, str(ptype)))
            continue
        y = -row_of.setdefault(cat, len(row_of)) * step * 2
        for sid in fam.GetFamilySymbolIds():
            sym = doc.GetElement(sid)
            try:
                if not sym.IsActive:
                    sym.Activate()
                col = col_of.get(cat, 0)
                col_of[cat] = col + 1
                st = StructuralType.Column if ptype == FamilyPlacementType.TwoLevelsBased else StructuralType.NonStructural
                inst = doc.Create.NewFamilyInstance(XYZ(col * step, y, 0), sym, lvl, st)
                c = inst.LookupParameter("Comments")
                if c and not c.IsReadOnly:
                    c.Set(MARK)
                placed += 1
            except Exception as ex:
                skipped.append((rel + " : " + wh.ename(sym), str(ex)))
    status = t.Commit()
    if str(status) != "Committed":           # Revit error dialog cancelled -> nothing was placed
        skipped.append(("(all placements)", "transaction %s - nothing placed; use Build Showroom" % status))
        placed = 0

out.print_md("## Element Catalog library: %d loaded, %d failed%s" % (loaded, len(failed), (", %d instances placed" % placed) if place else ""))
if failed:
    out.print_table(failed, columns=["Family", "Load error"])
if skipped:
    out.print_md("Not placed (hosted, face-based, annotation or detail families, or a placement error):")
    out.print_table(skipped[:300], columns=["Family / type", "Reason"])
