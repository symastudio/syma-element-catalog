# -*- coding: utf-8 -*-
"""SYMA Element Catalog Build Showroom
Two separate runs with the same grid logic: rows of max 30 m, max 5 rows per block, 3-5 m between rows,
a full block continues beside the first one (5 m); every category starts on a new row:
  3D - model families on the chosen level, shown in a 3D view; the host a family needs is
       created automatically (generic wall for doors and windows, floor, ceiling, flat roof).
  2D - detail items and annotation families on a dedicated floor plan of the chosen level
       ("SYMA_Showroom_2D - <level>").
Unattended after the choices: no dialogs, warnings are dismissed, an error rolls back only
that family. "Remove previous" only clears the showroom of the chosen mode."""
import time
from Autodesk.Revit.DB import FilteredElementCollector, Level, View3D, ViewFamilyType, ViewFamily, Transaction
from pyrevit import forms, script
import syma_showroom as sr

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc = uidoc.Document
out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, 'Build Showroom')
except Exception:
    pass

if doc.IsFamilyDocument:
    forms.alert("Open the Element Catalog project file (SYMA_Element_Catalog.rvt) first.", exitscript=True)

# ---- 0 mode ----
MODE_3D = "3D families (model, on a level, in a 3D view)"
MODE_2D = "2D families (detail items, annotations, on a floor plan)"
pick = forms.CommandSwitchWindow.show([MODE_3D, MODE_2D], message="Build the showroom for:")
if not pick:
    script.exit()
mode = "2D" if pick == MODE_2D else "3D"

# ---- 1 categories (only the chosen mode) ----
fams = sr.loaded_families(doc, mode)
if not fams:
    forms.alert("No loaded %s families in this file. Run 1 Load Library first." % mode, exitscript=True)


class CatItem(forms.TemplateListItem):
    @property
    def name(self):
        f = fams[self.item]
        n_types = sum(len(list(x.GetFamilySymbolIds())) for x in f)
        return "%s   (%d families, %d types)" % (self.item, len(f), n_types)


cats = forms.SelectFromList.show([CatItem(c) for c in sorted(fams)], title="%s showroom: family categories" % mode,
                                 multiselect=True, button_name="Next")
if not cats:
    script.exit()

# ---- 2 level ----
levels = sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.Elevation)
if not levels:
    forms.alert("The file needs at least one level.", exitscript=True)
lvl_name = forms.SelectFromList.show([l.Name for l in levels], title="%s showroom: level" % mode,
                                     multiselect=False, button_name="Next")
if not lvl_name:
    script.exit()
level = next(l for l in levels if l.Name == lvl_name)

# ---- 3 options ----
REMOVE = "Remove the previous %s showroom first" % mode
opts = forms.SelectFromList.show([REMOVE], title="%s showroom: options (tick to switch on)" % mode,
                                 multiselect=True, button_name="Build")
if opts is None:
    script.exit()
gap = forms.ask_for_string(default="1.0" if mode == "3D" else "0.5",
                           prompt="Gap between elements (m%s):" % (", model size" if mode == "3D" else ", model size; at 1:20 = 2.5 cm on paper"),
                           title="%s showroom" % mode)
try:
    gap = float((gap or "1.0").replace(",", "."))
except ValueError:
    gap = 1.0
row_gap = forms.ask_for_string(default="4.0", prompt="Distance between rows (3 to 5 m). Rows are max 30 m long, max 5 rows per block; a full block continues beside the first one:",
                               title="%s showroom" % mode)
try:
    row_gap = min(5.0, max(3.0, float((row_gap or "4.0").replace(",", "."))))
except ValueError:
    row_gap = 4.0

# ---- 4 view ----
t = Transaction(doc, "SYMA showroom view")
t.Start()
if mode == "3D":
    view = doc.ActiveView if isinstance(doc.ActiveView, View3D) and not doc.ActiveView.IsTemplate else None
    if view is None:
        vft = next(x for x in FilteredElementCollector(doc).OfClass(ViewFamilyType) if x.ViewFamily == ViewFamily.ThreeDimensional)
        view = View3D.CreateIsometric(doc, vft.Id)
        try:
            view.Name = "SYMA_Showroom_3D"
        except Exception:
            pass
    view2d = None
else:
    view = view2d = sr.plan_view(doc, level)
t.Commit()
if view is None:
    forms.alert("No floor plan view type in the file - cannot make the 2D showroom view.", exitscript=True)

# ---- 5 run ----
t0 = time.time()
removed = sr.remove_previous(doc, mode, view2d) if REMOVE in (opts or []) else 0
show = sr.Showroom(doc, level, gap_m=gap, row_max_m=30.0, max_rows=5, row_gap_m=row_gap, block_gap_m=5.0, view2d=view2d)
todo = [(c, f) for c in sorted(cats) for f in fams[c]]
with forms.ProgressBar(title="%s showroom {value}/{max_value}" % mode, cancellable=True) as pb:
    last = None
    for i, (cat, fam) in enumerate(todo):
        if pb.cancelled:
            break
        pb.update_progress(i + 1, len(todo))
        if cat != last:
            show.start_category(mode == "2D")
            last = cat
        show.place_family(fam)

uidoc.ActiveView = view
out.print_md("## %s showroom on level **%s** – view **%s** (%.0f s)" % (mode, level.Name, view.Name, time.time() - t0))
out.print_md("%d types placed, %d skipped, %d previous %s elements removed. Layout: rows max 30 m, max 5 rows per block, %.1f m between rows; %d block(s)." % (
    len(show.placed), len(show.skipped), removed, mode, row_gap, int(round(show.grid.block_x / (35.0 / 0.3048))) + 1))
big = [r for r in show.placed if r[3].endswith("large host")]
if big:
    out.print_md("%d type(s) needed a second try with a large host (tall or wide doors / windows, pitched roof): %s" % (
        len(big), ", ".join("%s : %s" % (r[1], r[2]) for r in big[:20])))
if mode == "3D":
    out.print_md("Each instance carries *Family : Type* in **Mark** and `%s` in **Comments** (generic hosts: `%s`)." % (sr.MARK, sr.MARK_HOST))
else:
    out.print_md("All 2D elements live only in the view **%s**; Mark = *Family : Type* where the category has a Mark." % view.Name)
by_design = [r for r in show.skipped if "needs a host or a sheet" in r[3]]
errors = [r for r in show.skipped if r not in by_design]
if by_design:
    cats = sorted(set(r[0] for r in by_design))
    out.print_md("**%d** tag / title block types not placed by design (a tag needs an element to tag, a title block a sheet): %s." % (
        len(by_design), ", ".join(cats)))
if errors:
    out.print_md("### Not placed")
    out.print_table(errors[:500], columns=["Category", "Family", "Type", "Reason"])
