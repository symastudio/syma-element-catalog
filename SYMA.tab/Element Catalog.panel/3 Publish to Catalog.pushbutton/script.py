# -*- coding: utf-8 -*-
"""
SYMA Element Catalog - Publish to Catalog  (pyRevit, IronPython 2.7, Revit 2026)

What it does, per family:
  1. 3D families: reads the geometry (fine detail, nested families included),
     triangulates every face and writes a self-contained glTF 2.0 model.
  2. 2D families (detail items, tags, annotations, profiles, and any family
     without solids): reads lines, filled / masking regions, text and nested
     2D components of the family view and writes a vector SVG drawing in mm.
     If nothing vector is found, a PNG image export of the view is used.
  3. Collects metadata: name, category, types with their parameter values.
  4. Works out the version: if the geometry or the type table changed since the
     last publish, the minor version goes up (1.0 -> 1.1); otherwise unchanged.
  5. Writes <FamilyName>.symapkg.json into the Element Catalog outbox folder and updates
     the local registry (_registry.json) with version, hash and date.

Modes:
  - A family is open and active      -> publishes that family.
  - A project or nothing relevant    -> asks for a folder of .rfa files and
                                        publishes them all (batch).
  - Headless (scheduled): set SYMA_CATALOG_FOLDER=<library folder> and run the
                          script with pyRevit's command line; publishes the folder.

The packages are plain JSON (glTF 2.0 or SVG inside), so any web viewer or
database can read them. See docs/package-format.md.
"""
import os
import sys
import json
import hashlib
import datetime

import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import (Options, ViewDetailLevel, Solid, GeometryInstance,
                               Mesh, FilteredElementCollector, ElementId,
                               StorageType, CurveElement, FilledRegion, TextElement,
                               FamilyInstance, Curve, PolyLine, View, ViewType,
                               CategoryType, GraphicsStyleType, BuiltInParameter,
                               ImageExportOptions, ExportRange, ImageFileType,
                               ZoomFitType, ImageResolution)
from Autodesk.Revit.DB import HostObject, GenericForm
from System.Collections.Generic import List

sys.path.append(os.path.dirname(__file__))
_LIB = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "lib"))
if os.path.isdir(_LIB) and _LIB not in sys.path:        # headless / batch runs: extension lib
    sys.path.append(_LIB)
import syma_json  # noqa: E402  ASCII-safe writer (IronPython json breaks on accented text)
import syma_gltf  # noqa: E402
import syma_svg   # noqa: E402
import base64
import tempfile
import glob
import re
try:  # SYMA output styling (skipped silently outside pyRevit, e.g. in batch runs)
    from pyrevit import script as _script
    import syma_brand
    syma_brand.style(_script.get_output(), "Publish to Catalog")
except Exception:
    pass

# ---- settings ----------------------------------------------------------------
try:
    import syma_wh_common as wh                     # extension lib/ (Element Catalog panel)
except Exception:
    wh = None
OUTBOX = None                                      # set in main() from Settings (see 7 Settings)
FT_TO_M = 0.3048
TRI_LEVEL = 0.5          # Face.Triangulate detail, 0 (coarse) .. 1 (fine)
MAX_KB = 240             # a typical web catalog stores max 256 KB per family
LIBRARY_ROOT = None      # set in main(); package "path" is stored relative to it
DEFAULT_RGBA = (0.78, 0.78, 0.76, 1.0)
SKIP_CATEGORIES = ("Reference Planes", "Dimensions", "Reference Lines")
TWO_D_CATEGORIES = ("Detail Items", "Generic Annotations", "Profiles")  # plus every annotation category
WRITE_NEXT_TO_RFA = True   # batch: write <Family>.symapkg.json beside each .rfa (Drive sync picks it up)
SKIP_DIRS = ("zbackup", "backup", "backups", "_archive", "archive", "old")
BACKUP_RE = re.compile(r"\.\d{4}\.rfa$", re.I)
# ------------------------------------------------------------------------------


RESULTS = []              # one row per family: name, status, kb, detail, note (results window)
_SIMPLE = {}             # family name -> triangle count when the fine model is under SIMPLE_TRIANGLES


def record(name, status, kb=None, detail="", note=""):
    RESULTS.append({"name": u"%s" % name, "status": status, "kb": kb, "detail": detail, "note": note})


_OUT = None
try:
    from pyrevit import script as _s
    _OUT = _s.get_output()
except Exception:
    _OUT = None


def _esc(t):
    return (u"%s" % t).replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")


def log(msg):
    """Writes to this script's own output window with print_html, not print():
    the first plain print() wrote a stray UTF-8 BOM into the log, and stdout can be taken over
    by another window when Revit opens a family."""
    if _OUT is not None:
        try:
            _OUT.print_html(u'<div style="font-family:IBM Plex Mono,Consolas,monospace;'
                            u'white-space:pre-wrap;margin:0">%s</div>' % _esc(msg))
            return
        except Exception:
            pass
    print(msg)


def material_rgba(doc, mat_id):
    if mat_id is None or mat_id == ElementId.InvalidElementId:
        return DEFAULT_RGBA
    mat = doc.GetElement(mat_id)
    if mat is None:
        return DEFAULT_RGBA
    c = mat.Color
    try:
        alpha = 1.0 - (mat.Transparency / 100.0)
    except Exception:
        alpha = 1.0
    if not c.IsValid:
        return DEFAULT_RGBA
    return (c.Red / 255.0, c.Green / 255.0, c.Blue / 255.0, max(alpha, 0.15))


def pt(xyz):
    return (xyz.X * FT_TO_M, xyz.Y * FT_TO_M, xyz.Z * FT_TO_M)


def add_mesh(builder, mesh, rgba, transform=None):
    for i in range(mesh.NumTriangles):
        tri = mesh.get_Triangle(i)
        pts = []
        for k in range(3):
            v = tri.get_Vertex(k)
            if transform is not None:
                v = transform.OfPoint(v)
            pts.append(pt(v))
        builder.add_triangle(pts[0], pts[1], pts[2], rgba)


def add_geometry(doc, builder, geom, transform=None, tri=TRI_LEVEL):
    for g in geom:
        if isinstance(g, Solid):
            if g.Volume <= 0 and g.SurfaceArea <= 0:
                continue
            for face in g.Faces:
                try:
                    m = face.Triangulate(tri)
                except Exception:
                    continue
                add_mesh(builder, m, material_rgba(doc, face.MaterialElementId), transform)
        elif isinstance(g, Mesh):
            add_mesh(builder, g, material_rgba(doc, g.MaterialElementId), transform)
        elif isinstance(g, GeometryInstance):
            # nested family: geometry already in family coordinates
            add_geometry(doc, builder, g.GetInstanceGeometry(), None, tri)


def collect_geometry(doc, detail=ViewDetailLevel.Fine, tri=TRI_LEVEL):
    builder = syma_gltf.MeshBuilder()
    opts = Options()
    opts.DetailLevel = detail
    opts.IncludeNonVisibleObjects = False
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
        cat = el.Category
        if cat is not None and cat.Name in SKIP_CATEGORIES:
            continue
        if isinstance(el, HostObject):     # the template's sample wall / floor / ceiling / roof, not the family
            continue
        if isinstance(el, GenericForm) and not el.IsSolid:   # void forms cut the solids: never export them
            continue
        if el.ViewSpecific:                # filled regions, detail lines, symbols: plan graphics, not 3D
            continue
        try:
            geom = el.get_Geometry(opts)
        except Exception:
            geom = None
        if geom is not None:
            add_geometry(doc, builder, geom, None, tri)
    return builder


SIMPLE_TRIANGLES = 60   # below this a 3D family is reported as "too simple" with an element breakdown


def geometry_report(doc, detail):
    """One line per element that has geometry: shows what the exporter skipped and why."""
    opts = Options()
    opts.DetailLevel = detail
    opts.IncludeNonVisibleObjects = True
    rows = []
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
        try:
            geom = el.get_Geometry(opts)
        except Exception:
            geom = None
        if geom is None:
            continue
        s = m = c = gi = 0
        for g in geom:
            if isinstance(g, Solid):
                s += 1 if (g.Volume > 0 or g.SurfaceArea > 0) else 0
            elif isinstance(g, Mesh):
                m += 1
            elif isinstance(g, Curve):
                c += 1
            elif isinstance(g, GeometryInstance):
                gi += 1
        if not (s or m or c or gi):
            continue
        why = []
        if isinstance(el, HostObject):
            why.append("host - skipped")
        if isinstance(el, GenericForm) and not el.IsSolid:
            why.append("void - skipped")
        if el.Category is not None and el.Category.Name in SKIP_CATEGORIES:
            why.append("category skipped")
        if el.ViewSpecific:
            why.append("view-specific - skipped")
        try:
            vp = el.get_Parameter(BuiltInParameter.IS_VISIBLE_PARAM)
            if vp is not None and vp.AsInteger() == 0:
                why.append("Visible = off")
        except Exception:
            pass
        if c and not (s or m or gi):
            why.append("lines only - not exported")
        cat = el.Category.Name if el.Category is not None else "-"
        rows.append(u"    %-26s %-16s solids %d  meshes %d  lines %d  nested %d  %s"
                    % (cat[:26], el.GetType().Name[:16], s, m, c, gi, u", ".join(why)))
    return rows[:40]


def model_payload(doc, name):
    """glTF of the family; when it is too big for the page, export again coarser
    (Medium, then Coarse detail level and coarser triangles)."""
    tries = ((ViewDetailLevel.Fine, TRI_LEVEL, ""), (ViewDetailLevel.Medium, 0.2, "medium"),
             (ViewDetailLevel.Coarse, 0.0, "coarse"))
    model, level = None, ""
    for detail, tri, label in tries:
        builder = collect_geometry(doc, detail, tri)
        if builder.is_empty():
            return None, ""
        if not label:
            try:
                n = builder.triangles()
            except Exception:
                n = SIMPLE_TRIANGLES
            if n < SIMPLE_TRIANGLES:
                _SIMPLE[name] = n
                log(u"  geometry looks too simple (%d triangles) - element breakdown:" % n)
                for row in geometry_report(doc, detail):
                    log(row)
        model, level = syma_gltf.to_gltf(builder, name), label
        kb = len(syma_json.dumps(model)) // 1024
        if kb <= MAX_KB:
            break
        log("  %d KB at %s detail - trying coarser" % (kb, label or "fine"))
    return model, level


# ---- 2D families: detail items, tags, annotations, profiles -------------------
def is_2d_family(doc):
    cat = doc.OwnerFamily.FamilyCategory
    if cat is None:
        return False
    return cat.Name in TWO_D_CATEGORIES or cat.CategoryType == CategoryType.Annotation


def pt2(xyz):
    return (xyz.X * FT_TO_M * 1000.0, xyz.Y * FT_TO_M * 1000.0)


def style_of(doc, style_id):
    """(pen, rgb) of a line style / graphics style; defaults to thin black."""
    try:
        gs = doc.GetElement(style_id)
        cat = gs.GraphicsStyleCategory
        pen = cat.GetLineWeight(GraphicsStyleType.Projection) or 1
        c = cat.LineColor
        rgb = (c.Red, c.Green, c.Blue) if c.IsValid else (0, 0, 0)
        return pen, rgb
    except Exception:
        return 1, (0, 0, 0)


def curve_pts(c):
    return [pt2(p) for p in c.Tessellate()]


def drawing_view(doc):
    av = doc.ActiveView
    if av is not None and not av.IsTemplate and av.ViewType not in (ViewType.ThreeD, ViewType.Schedule):
        return av
    for v in FilteredElementCollector(doc).OfClass(View):
        if not v.IsTemplate and v.ViewType in (ViewType.FloorPlan, ViewType.DraftingView,
                                               ViewType.Legend, ViewType.Elevation, ViewType.Section):
            return v
    return None


def add_geom_2d(doc, d, geom):
    for g in geom:
        if isinstance(g, GeometryInstance):
            add_geom_2d(doc, d, g.GetInstanceGeometry())
        elif isinstance(g, PolyLine):
            pen, rgb = style_of(doc, g.GraphicsStyleId)
            d.line([pt2(p) for p in g.GetCoordinates()], pen, rgb)
        elif isinstance(g, Curve):
            pen, rgb = style_of(doc, g.GraphicsStyleId)
            d.line(curve_pts(g), pen, rgb)


def collect_2d(doc):
    d = syma_svg.Drawing()
    view = drawing_view(doc)
    if view is None:
        return d, None
    opts = Options()
    opts.View = view
    for el in FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType():
        cat = el.Category
        if cat is not None and cat.Name in SKIP_CATEGORIES:
            continue
        try:
            if isinstance(el, FilledRegion):
                loops = [[pt2(p) for c in loop for p in list(c.Tessellate())[:-1]]
                         for loop in el.GetBoundaries()]
                ftype = doc.GetElement(el.GetTypeId())
                rgb, hatch = (0, 0, 0), True
                try:
                    col = ftype.ForegroundPatternColor
                    rgb = (col.Red, col.Green, col.Blue)
                    fp = doc.GetElement(ftype.ForegroundPatternId)
                    hatch = not fp.GetFillPattern().IsSolidFill
                except Exception:
                    pass
                if el.IsMasking:
                    d.region(loops, (255, 255, 255), 1.0, False)
                else:
                    d.region(loops, rgb, 0.85 if not hatch else 1.0, hatch)
            elif isinstance(el, TextElement):
                ttype = doc.GetElement(el.GetTypeId())
                size = 2.5
                try:
                    size = ttype.get_Parameter(BuiltInParameter.TEXT_SIZE).AsDouble() * FT_TO_M * 1000.0
                except Exception:
                    pass
                x, y = pt2(el.Coord)
                d.text(x, y - size, el.Text.strip(), size)
            elif isinstance(el, CurveElement):
                pen, rgb = style_of(doc, el.LineStyle.Id)
                d.line(curve_pts(el.GeometryCurve), pen, rgb)
            elif isinstance(el, FamilyInstance):
                geom = el.get_Geometry(opts)
                if geom is not None:
                    add_geom_2d(doc, d, geom)
        except Exception as ex:
            log("    2D element skipped (%s): %s" % (el.Id, ex))
    return d, view


def export_png(doc, view):
    """Fallback raster preview: Revit image export of the family view."""
    try:
        prefix = os.path.join(tempfile.gettempdir(), "syma_preview")
        for old in glob.glob(prefix + "*.png"):
            os.remove(old)
        o = ImageExportOptions()
        o.ExportRange = ExportRange.SetOfViews
        o.SetViewsAndSheets(List[ElementId]([view.Id]))
        o.FilePath = prefix
        o.HLRandWFViewsFileType = ImageFileType.PNG
        o.ShadowViewsFileType = ImageFileType.PNG
        o.ZoomType = ZoomFitType.FitToPage
        o.PixelSize = 900
        o.ImageResolution = ImageResolution.DPI_150
        doc.ExportImage(o)
        files = sorted(glob.glob(prefix + "*.png"), key=os.path.getmtime)
        if not files:
            return None
        with open(files[-1], "rb") as f:
            data = base64.b64encode(f.read())
        if not isinstance(data, str):
            data = data.decode("ascii")
        return "data:image/png;base64," + data
    except Exception as ex:
        log("    image export failed: %s" % ex)
        return None


def build_drawing(doc):
    d, view = collect_2d(doc)
    if not d.is_empty():
        svg, size = d.to_svg()
        return {"svg": svg, "size": size}
    if view is not None:
        png = export_png(doc, view)
        if png:
            return {"png": png, "size": None}
    return None


def param_value(fm, ftype, p):
    try:
        if p.StorageType == StorageType.Double:
            v = ftype.AsDouble(p)
            if v is None:
                return None
            s = ftype.AsValueString(p)
            return s if s else round(v * FT_TO_M * 1000, 1)
        if p.StorageType == StorageType.Integer:
            return ftype.AsInteger(p)
        if p.StorageType == StorageType.String:
            return ftype.AsString(p)
        if p.StorageType == StorageType.ElementId:
            eid = ftype.AsElementId(p)
            el = fm.Document.GetElement(eid) if eid else None
            return _ename(el) if el is not None else None
    except Exception:
        return None


def _ename(e):
    """Name of any Revit element. IronPython cannot read .Name on ElementType subclasses
    (WallType, FloorType, FamilySymbol ...): 'AttributeError: Name'. Falls back to
    Element.Name.GetValue and finally to the type-name parameter."""
    if e is None:
        return ""
    try:
        return e.Name
    except Exception:
        pass
    try:
        from Autodesk.Revit.DB import Element as _El
        return _El.Name.GetValue(e)
    except Exception:
        pass
    try:
        from Autodesk.Revit.DB import BuiltInParameter as _B
        for bip in (_B.SYMBOL_NAME_PARAM, _B.ALL_MODEL_TYPE_NAME):
            p = e.get_Parameter(bip)
            if p is not None and p.AsString():
                return p.AsString()
    except Exception:
        pass
    return ""


def collect_meta(doc):
    fm = doc.FamilyManager
    fam = doc.OwnerFamily
    types = []
    for ftype in fm.Types:
        params = {}
        for p in fm.Parameters:
            if p.IsInstance:
                continue
            val = param_value(fm, ftype, p)
            if val not in (None, ""):
                params[p.Definition.Name] = val
        types.append({"name": ftype.Name, "params": params})
    name = doc.Title
    if name.lower().endswith(".rfa"):
        name = name[:-4]
    return {
        "name": name,
        "category": fam.FamilyCategory.Name if fam.FamilyCategory else "Generic Models",
        "revitVersion": doc.Application.VersionNumber,
        "path": rel_path(doc.PathName),
        "types": types,
    }


def rel_path(path):
    """Path of the .rfa relative to the library root, with / (no user folders in the catalog)."""
    if not path:
        return ""
    try:
        if LIBRARY_ROOT and os.path.normcase(path).startswith(os.path.normcase(LIBRARY_ROOT)):
            path = os.path.relpath(path, LIBRARY_ROOT)
        else:
            path = os.path.basename(path)
    except Exception:
        path = os.path.basename(path)
    return path.replace("\\", "/")


def content_hash(meta, payload):
    h = hashlib.sha1()
    h.update(syma_json.dumps(meta["types"], sort_keys=True).encode("utf-8"))
    h.update(syma_json.dumps(payload, sort_keys=True).encode("utf-8"))
    return h.hexdigest()


def load_registry():
    path = os.path.join(OUTBOX, "_registry.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def save_registry(reg):
    syma_json.write(os.path.join(OUTBOX, "_registry.json"), reg, indent=1, sort_keys=True)


def bump(version):
    major, minor = [int(x) for x in version.split(".")]
    return "%d.%d" % (major, minor + 1)


def publish(doc, registry, note="Published from the Element Catalog", out_dir=None, src_path=None):
    meta = collect_meta(doc)
    if src_path:                              # family edited from the Element Catalog file has no PathName
        meta["path"] = rel_path(src_path)
    payload_key, payload = None, None
    simplified = ""
    if not is_2d_family(doc):
        model, simplified = model_payload(doc, meta["name"])
        if model is not None:
            payload_key, payload = "model", model
    if payload is None:                      # 2D family, or a 3D family with no solids
        drawing = build_drawing(doc)
        if drawing is not None:
            payload_key, payload = "drawing", drawing
    if payload is None:
        log("  nothing to show, skipped: %s" % meta["name"])
        record(meta["name"], "skipped", note="no 3D or 2D geometry (tag, title block, symbol)")
        return None
    meta["kind"] = "3d" if payload_key == "model" else "2d"
    if meta["kind"] == "2d":
        meta["space"] = "paper" if doc.OwnerFamily.FamilyCategory.CategoryType == CategoryType.Annotation else "model"
    digest = content_hash(meta, payload)
    prev = registry.get(meta["name"])
    today = datetime.date.today().isoformat()
    out = os.path.join(out_dir or OUTBOX, meta["name"] + ".symapkg.json")
    if prev is None:
        version, history = "1.0", []
    elif prev["hash"] == digest and os.path.isfile(out):
        log("  unchanged, still v%s: %s" % (prev["version"], meta["name"]))
        record(meta["name"], "unchanged", os.path.getsize(out) // 1024, note="v" + prev["version"])
        return None
    elif prev["hash"] == digest:              # same content, package missing here: rewrite, keep version
        version, history = prev["version"], prev.get("history", [])
    else:
        version, history = bump(prev["version"]), prev.get("history", [])
    if not (prev and prev["hash"] == digest):
        history = [{"version": version, "date": today, "note": note}] + history
    meta.update({"version": version, "updated": today, "history": history[:20],
                 "status": "In QA"})
    if simplified:
        meta["preview"] = simplified + " detail (fine model too big for the page)"
    pkg = {"schema": "syma-element-package/1", "family": meta, payload_key: payload}
    syma_json.write(out, pkg)                 # atomic: never a half-written package
    kb = os.path.getsize(out) // 1024
    if kb > MAX_KB + 16:
        log("  WARNING %d KB - over the page limit (256 KB), the page will refuse it: %s" % (kb, meta["name"]))
    registry[meta["name"]] = {"version": version, "hash": digest, "updated": today,
                              "history": history[:20]}
    log("  published v%s: %s (%d KB%s)" % (version, meta["name"], kb, ", " + simplified + " detail" if simplified else ""))
    if kb > MAX_KB + 16:
        record(meta["name"], "refused", kb, simplified,
               "%d KB, page limit 256 KB - still too big at the coarsest detail" % kb)
    elif meta["name"] in _SIMPLE:
        record(meta["name"], "check", kb, simplified,
               "only %d triangles - may be a plain box, see the element breakdown in the log"
               % _SIMPLE[meta["name"]])
    else:
        record(meta["name"], "published", kb, simplified, "v" + version)
    return out


def batch(app, folder, registry):
    """Walks the folder and all subfolders (skips backup folders and .0001.rfa backups)."""
    files = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.strip().lower() not in SKIP_DIRS)
        for n in sorted(names):
            if n.lower().endswith(".rfa") and not BACKUP_RE.search(n):
                files.append(os.path.join(root, n))
    files = [f for f in files if not os.path.basename(f).lower().startswith("syma_element_catalog")]
    log("Batch: %d families in %s (and subfolders)" % (len(files), folder))
    done = 0
    for path in files:
        fdoc = None
        done += 1
        log("[%d/%d] %s" % (done, len(files), os.path.relpath(path, folder)))
        try:
            fdoc = app.OpenDocumentFile(path)
            publish(fdoc, registry, "Batch publish", os.path.dirname(path) if WRITE_NEXT_TO_RFA else None,
                    src_path=path)
        except Exception as ex:
            log("  FAILED %s: %s" % (os.path.basename(path), ex))
            record(os.path.splitext(os.path.basename(path))[0], "failed", note=u"%s" % ex)
        finally:
            if fdoc is not None:
                fdoc.Close(False)


def main():
    global LIBRARY_ROOT
    try:
        shift = __shiftclick__  # noqa: F821  (pyRevit: Shift+click = choose the library folder again)
    except NameError:
        shift = False
    uiapp = __revit__  # noqa: F821  (provided by pyRevit)
    app = uiapp.Application
    doc = uiapp.ActiveUIDocument.Document if uiapp.ActiveUIDocument else None

    headless_folder = os.environ.get("SYMA_CATALOG_FOLDER")
    if not headless_folder and len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        headless_folder = sys.argv[1]
    if headless_folder and not os.path.isdir(headless_folder):
        headless_folder = None
    global OUTBOX
    if headless_folder:
        root0 = headless_folder
    elif doc is not None and doc.IsFamilyDocument:
        root0 = wh.library_root(None) if wh else None
    else:
        from pyrevit import forms
        root0 = wh.library_root(forms, ask=shift, doc=doc) if wh else None
    OUTBOX = wh.outbox_dir(root0) if wh else os.path.join(os.path.expanduser("~"), "Documents",
                                                          "SYMA_ElementCatalog_outbox")
    if not os.path.isdir(OUTBOX):
        os.makedirs(OUTBOX)
    registry = load_registry()
    if headless_folder:
        LIBRARY_ROOT = headless_folder
        batch(app, headless_folder, registry)
    elif doc is not None and doc.IsFamilyDocument:
        LIBRARY_ROOT = wh.library_root(None) if wh else None
        publish(doc, registry, src_path=doc.PathName)
    else:
        from pyrevit import forms
        root = root0
        LIBRARY_ROOT = root
        log("Library folder: %s   (Shift+click to choose another)" % root)
        loaded = []
        if doc is not None and not doc.IsFamilyDocument:
            from Autodesk.Revit.DB import Family
            loaded = sorted([f for f in FilteredElementCollector(doc).OfClass(Family)
                             if f.IsEditable and not f.IsInPlace], key=lambda f: f.Name)
        choice = "library"
        if loaded:
            choice = forms.CommandSwitchWindow.show(
                ["Whole library folder", "Pick families loaded in this file"],
                message="Publish 3D/2D previews for:")
            if not choice:
                return
            choice = "library" if choice.startswith("Whole") else "loaded"
        if choice == "loaded":
            picked = forms.SelectFromList.show([f.Name for f in loaded], title="Families to publish",
                                               multiselect=True, button_name="Publish")
            if not picked:
                return
            index = wh.rfa_index(root) if (wh and root) else {}
            for f in [x for x in loaded if x.Name in picked]:
                fdoc = None
                try:
                    fdoc = doc.EditFamily(f)
                    src = index.get(f.Name)
                    publish(fdoc, registry, "Published from the Element Catalog file",
                            os.path.dirname(src) if (src and WRITE_NEXT_TO_RFA) else None, src_path=src)
                except Exception as ex:
                    log("  FAILED %s: %s" % (f.Name, ex))
                    record(f.Name, "failed", note=u"%s" % ex)
                finally:
                    if fdoc is not None:
                        fdoc.Close(False)
        else:
            folder = root or forms.pick_folder(title="Folder of .rfa families to publish")
            if folder:
                LIBRARY_ROOT = folder
                batch(app, folder, registry)
    save_registry(registry)
    log("Outbox: %s" % OUTBOX)
    if RESULTS:
        try:
            import syma_publish_report
            html_path = syma_publish_report.write(RESULTS, OUTBOX, LIBRARY_ROOT)
            log("Results page: %s" % html_path)
            if not headless_folder:
                syma_publish_report.show(html_path, OUTBOX)
        except Exception as ex:
            log("  results window failed: %s" % ex)


main()
