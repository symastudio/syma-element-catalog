# -*- coding: utf-8 -*-
"""SYMA Element Catalog showroom engine (IronPython 2.7, Revit 2022+; written for Revit 2026).

Places one instance of every type of the chosen loaded families on one level, in a grid:
one row (or several, when long) per category, one column per type, nothing overlapping.
Creates the host a family needs (generic wall / floor / ceiling / flat roof).
Two separate runs: 3D families on the level (shown in a 3D view), 2D families (detail items,
generic annotations) on a dedicated floor plan of the same level. Same grid logic in both.
3D elements are marked in Comments; 2D elements live only in their own plan view, so a re-run
can remove the previous showroom of that mode without touching the other.
"""
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import (
    BuiltInCategory, BuiltInParameter, CeilingType, CurveArray, CurveLoop, ElementId,
    ElementTransformUtils, Family, FamilyInstance, FamilyPlacementType, FilteredElementCollector,
    FloorType, IFailuresPreprocessor, FailureProcessingResult, FailureSeverity, HostObjectUtils,
    Line, ModelCurveArray, RoofType, ShellLayerType, Transaction, ViewFamily, ViewPlan,
    ViewFamilyType, Wall, WallKind, WallType, XYZ, AdaptiveComponentInstanceUtils,
    TransactionGroup, Face, UV)
import math, sys, traceback
from Autodesk.Revit.DB import Floor, Ceiling
from Autodesk.Revit.DB.Structure import StructuralType
from System.Collections.Generic import List

FT = 1 / 0.3048            # metres -> feet
MARK = "SYMA_SHOWROOM"
MARK_HOST = "SYMA_SHOWROOM_HOST"
LEGACY_MARKS = ()   # no older showroom names in the public release
VIEW_2D = "SYMA_Showroom_2D"
LEGACY_VIEW_2D = VIEW_2D   # no older view names in the public release
HOST_NONE, HOST_WALL, HOST_FLOOR, HOST_CEILING, HOST_ROOF, HOST_FACE = 0, 1, 2, 3, 4, 5
SKIP_CATS = ("Tags", "Title Blocks", "Feliratok", "Szövegmezők")   # need a host to tag / a sheet


def ename(e):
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


class QuietFailures(IFailuresPreprocessor):
    """Deletes warnings; on a real error rolls back and keeps the Revit error text for the report."""
    def __init__(self):
        self.error = ""

    def PreprocessFailures(self, fa):
        for f in list(fa.GetFailureMessages()):
            if f.GetSeverity() == FailureSeverity.Warning:
                fa.DeleteWarning(f)
            else:
                try:
                    self.error = f.GetDescriptionText()
                except Exception:
                    self.error = "Revit error"
                return FailureProcessingResult.ProceedWithRollBack
        return FailureProcessingResult.Continue


def _tx(doc, name, qf=None):
    t = Transaction(doc, name)
    o = t.GetFailureHandlingOptions()
    o.SetFailuresPreprocessor(qf or QuietFailures())
    o.SetClearAfterRollback(True)
    t.SetFailureHandlingOptions(o)
    return t


def _diag(ex):
    """Short, useful reason: .NET exception type, message, parameter name, script line."""
    clsx = getattr(ex, "clsException", None)
    kind = clsx.GetType().Name if clsx is not None else type(ex).__name__
    msg = (clsx.Message if clsx is not None else str(ex)) or ""
    par = getattr(clsx, "ParamName", None) if clsx is not None else None
    line = ""
    try:
        tb = traceback.extract_tb(sys.exc_info()[2])
        if tb:
            line = " @line %s" % tb[-1][1]
    except Exception:
        pass
    return ("%s: %s%s%s" % (kind, msg.splitlines()[0] if msg else "", " [%s]" % par if par else "", line))[:200]


def _mark(el, value):
    p = el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if p is not None and not p.IsReadOnly:
        p.Set(value)


def _set_str(el, bip, value):
    p = el.get_Parameter(bip)
    if p is not None and not p.IsReadOnly:
        try:
            p.Set(value)
        except Exception:
            pass


def _first_type(doc, cls, prefer="generic", extra=None):
    types = [t for t in FilteredElementCollector(doc).OfClass(cls) if (extra is None or extra(t))]
    if not types:
        return None
    for t in types:
        if prefer in (ename(t) or "").lower():
            return t
    return types[0]


def host_types(doc):
    return {
        "wall": _first_type(doc, WallType, extra=lambda t: t.Kind == WallKind.Basic),
        "floor": _first_type(doc, FloorType, extra=lambda t: not t.IsFoundationSlab),
        "ceiling": _first_type(doc, CeilingType),
        "roof": _first_type(doc, RoofType),
    }


def is_2d(fam):
    return fam.FamilyPlacementType in (FamilyPlacementType.ViewBased, FamilyPlacementType.CurveBasedDetail)


def loaded_families(doc, mode="3D"):
    """{category name: [Family, ...]} of loadable, non in-place families of the mode (3D or 2D)."""
    out = {}
    for f in FilteredElementCollector(doc).OfClass(Family):
        if f.IsInPlace or f.FamilyCategory is None:
            continue
        if is_2d(f) != (mode == "2D"):
            continue
        if not list(f.GetFamilySymbolIds()):
            continue
        out.setdefault(f.FamilyCategory.Name, []).append(f)
    for k in out:
        out[k].sort(key=lambda x: x.Name)
    return out


def remove_previous(doc, mode="3D", view2d=None):
    ids = []
    if mode == "2D":
        if view2d is None:
            return 0
        ids = [e.Id for e in FilteredElementCollector(doc, view2d.Id).OfClass(FamilyInstance)
               if e.OwnerViewId == view2d.Id]          # the plan is dedicated to the showroom
    else:
        for e in FilteredElementCollector(doc).WhereElementIsNotElementType():
            if e.ViewSpecific:
                continue
            p = e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if p is not None and p.AsString() in (MARK, MARK_HOST) + LEGACY_MARKS:
                ids.append(e.Id)
    if ids:
        t = _tx(doc, "SYMA showroom - remove previous")
        t.Start()
        for i in ids:                      # one by one: a host may already have taken its insert with it
            try:
                if doc.GetElement(i) is not None:
                    doc.Delete(i)
            except Exception:
                pass
        t.Commit()
    return len(ids)


def plan_view(doc, level, scale=20):
    """The dedicated 2D showroom floor plan of the level; created when missing (needs a transaction)."""
    name = "%s - %s" % (VIEW_2D, level.Name)
    old = "%s - %s" % (LEGACY_VIEW_2D, level.Name)
    for v in FilteredElementCollector(doc).OfClass(ViewPlan):
        if not v.IsTemplate and v.Name == name:
            return v
    for v in FilteredElementCollector(doc).OfClass(ViewPlan):
        if not v.IsTemplate and v.Name == old:     # plan from before v0.15: take it over under the new name
            v.Name = name
            return v
    vft = next((t for t in FilteredElementCollector(doc).OfClass(ViewFamilyType)
                if t.ViewFamily == ViewFamily.FloorPlan), None)
    if vft is None:
        return None
    v = ViewPlan.Create(doc, vft.Id, level.Id)
    v.Name = name
    v.Scale = scale
    return v


def _width(sym, default_m=1.0):
    for bip in (BuiltInParameter.DOOR_WIDTH, BuiltInParameter.WINDOW_WIDTH, BuiltInParameter.FAMILY_WIDTH_PARAM,
                BuiltInParameter.CASEWORK_WIDTH, BuiltInParameter.FURNITURE_WIDTH):
        p = sym.get_Parameter(bip)
        if p is not None and p.HasValue and p.AsDouble() > 0:
            return p.AsDouble()
    for name in ("Width", "Szélesség", "Rough Width"):
        p = sym.LookupParameter(name)
        if p is not None and p.HasValue:
            try:
                if p.AsDouble() > 0:
                    return p.AsDouble()
            except Exception:
                pass
    return default_m * FT


def _height(sym, default_m=2.5):
    for bip in (BuiltInParameter.DOOR_HEIGHT, BuiltInParameter.WINDOW_HEIGHT, BuiltInParameter.FAMILY_HEIGHT_PARAM,
                BuiltInParameter.GENERIC_HEIGHT):
        p = sym.get_Parameter(bip)
        if p is not None and p.HasValue and p.AsDouble() > 0:
            return p.AsDouble()
    for name in ("Height", "Magasság", "Rough Height", "Höhe"):
        p = sym.LookupParameter(name)
        if p is not None and p.HasValue:
            try:
                if p.AsDouble() > 0:
                    return p.AsDouble()
            except Exception:
                pass
    return default_m * FT


def _rect_loop(x0, y0, x1, y1, z):
    pts = [XYZ(x0, y0, z), XYZ(x1, y0, z), XYZ(x1, y1, z), XYZ(x0, y1, z)]
    loop = CurveLoop()
    for i in range(4):
        loop.Append(Line.CreateBound(pts[i], pts[(i + 1) % 4]))
    return loop


def _hosting(fam):
    p = fam.get_Parameter(BuiltInParameter.FAMILY_HOSTING_BEHAVIOR)
    v = p.AsInteger() if p is not None else HOST_NONE
    if v == HOST_NONE and fam.FamilyCategory.Id in (ElementId(BuiltInCategory.OST_Doors), ElementId(BuiltInCategory.OST_Windows)):
        v = HOST_WALL                      # doors and windows are always wall-hosted
    return v


def _structural(fam):
    cid = fam.FamilyCategory.Id
    if cid == ElementId(BuiltInCategory.OST_StructuralFoundation):
        return StructuralType.Footing
    if cid == ElementId(BuiltInCategory.OST_StructuralColumns):
        return StructuralType.Column
    if cid == ElementId(BuiltInCategory.OST_StructuralFraming):
        return StructuralType.Beam
    return StructuralType.NonStructural


class _Grid(object):
    """Rows of max row_max long, max_rows rows per block, row_gap between rows;
    a full block continues in a new block to the right (block_gap)."""
    def __init__(self, row_max, max_rows, row_gap, block_gap):
        self.row_max, self.max_rows, self.row_gap, self.block_gap = row_max, max_rows, row_gap, block_gap
        self.block_x, self.row, self.top, self.bottom, self.x = 0.0, 0, 0.0, 0.0, 0.0

    def new_row(self):
        if self.row + 1 >= self.max_rows:                     # block full -> next block beside the first one
            self.block_x += self.row_max + self.block_gap
            self.row, self.top = 0, 0.0
        else:
            self.row += 1
            self.top = self.bottom - self.row_gap
        self.bottom, self.x = self.top, self.block_x

    def slot(self, w):
        """Top-left corner for an element w wide; wraps when the row would pass row_max."""
        if self.x > self.block_x and (self.x - self.block_x) + w > self.row_max:
            self.new_row()
        return self.x, self.top

    def took(self, x, w, bottom):
        self.x = x + w
        self.bottom = min(self.bottom, bottom)

    def state(self):
        return (self.block_x, self.row, self.top, self.bottom, self.x)

    def restore(self, st):
        self.block_x, self.row, self.top, self.bottom, self.x = st


class Showroom(object):
    def __init__(self, doc, level, gap_m=1.0, row_max_m=30.0, max_rows=5, row_gap_m=4.0, block_gap_m=5.0,
                 view2d=None, log=None):
        self.doc, self.level = doc, level
        self.z = level.Elevation
        self.gap = gap_m * FT
        self.types = host_types(doc)
        self.log = log or (lambda *a: None)
        self.view2d = view2d
        self.grid = _Grid(row_max_m * FT, int(max_rows), row_gap_m * FT, block_gap_m * FT)
        self.placed, self.skipped = [], []

    # ---------- layout ----------
    def start_category(self, two_d=False):
        """Each category starts on a new row (counts toward the max rows of the block)."""
        g = self.grid
        if g.x > g.block_x:
            g.new_row()

    def _bbox(self, ids, view=None):
        mn, mx = None, None
        for i in ids:
            bb = self.doc.GetElement(i).get_BoundingBox(view)
            if bb is None:
                continue
            mn = bb.Min if mn is None else XYZ(min(mn.X, bb.Min.X), min(mn.Y, bb.Min.Y), min(mn.Z, bb.Min.Z))
            mx = bb.Max if mx is None else XYZ(max(mx.X, bb.Max.X), max(mx.Y, bb.Max.Y), max(mx.Z, bb.Max.Z))
        return mn, mx

    def _arrange(self, ids, two_d=False, move_ids=None):
        """Move the new elements so their box starts at the next free slot of the grid."""
        self.doc.Regenerate()
        mn, mx = self._bbox(ids, self.view2d if two_d else None)
        if mn is None:
            return
        w = mx.X - mn.X
        x, top = self.grid.slot(w)
        move = XYZ(x - mn.X, top - mx.Y, 0)
        if move.GetLength() > 1e-6:
            ElementTransformUtils.MoveElements(self.doc, List[ElementId](move_ids or ids), move)
        self.grid.took(x, w + self.gap, mn.Y + move.Y)

    # ---------- hosts ----------
    def _wall(self, length, height_m=3.5):
        wt = self.types["wall"]
        if wt is None:
            raise Exception("no basic wall type in the file")
        line = Line.CreateBound(XYZ(0, 0, self.z), XYZ(length, 0, self.z))
        w = Wall.Create(self.doc, line, wt.Id, self.level.Id, height_m * FT, 0.0, False, False)
        _mark(w, MARK_HOST)
        return w

    def _floor(self, size):
        ft = self.types["floor"]
        if ft is None:
            raise Exception("no floor type in the file")
        loops = List[CurveLoop]([_rect_loop(0, 0, size, size, self.z)])
        f = Floor.Create(self.doc, loops, ft.Id, self.level.Id)
        _mark(f, MARK_HOST)
        return f

    def _ceiling(self, size, height_m=2.7):
        ct = self.types["ceiling"]
        if ct is None:
            raise Exception("no ceiling type in the file")
        loops = List[CurveLoop]([_rect_loop(0, 0, size, size, self.z)])
        c = Ceiling.Create(self.doc, loops, ct.Id, self.level.Id)
        _set_double(c, BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM, height_m * FT)
        _mark(c, MARK_HOST)
        return c, height_m * FT

    def _roof(self, size, offset_m=3.0, slope_deg=0.0):
        rt = self.types["roof"]
        if rt is None:
            raise Exception("no roof type in the file")
        ca = CurveArray()
        for c in _rect_loop(0, 0, size, size, self.z):
            ca.Append(c)
        mca = clr.Reference[ModelCurveArray](ModelCurveArray())   # out-param must hold an array, not null
        try:
            r = self.doc.Create.NewFootPrintRoof(ca, self.level, rt, mca)
        except Exception:
            r, m = self.doc.Create.NewFootPrintRoof(ca, self.level, rt)   # IronPython: out-param as tuple
            mca = clr.Reference[ModelCurveArray](m)
        if slope_deg > 0:                  # roof windows often need a pitched roof
            for k, mc in enumerate(mca.Value):
                if k % 2 == 0:
                    r.set_DefinesSlope(mc, True)
                    r.set_SlopeAngle(mc, math.tan(math.radians(slope_deg)))
        _set_double(r, BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM, offset_m * FT)
        _mark(r, MARK_HOST)
        return r

    def _on_top_face(self, host, sym):
        """Place on the middle of the host's top face: face-based overload first, then the point overload."""
        self.doc.Regenerate()
        refs = HostObjectUtils.GetTopFaces(host)
        if not refs:
            raise Exception("host has no top face")
        ref = refs[0]
        face = None
        try:
            face = host.GetGeometryObjectFromReference(ref)   # None for some roof faces
        except Exception:
            pass
        if face is not None:
            fb = face.GetBoundingBox()
            pt = face.Evaluate(UV((fb.Min.U + fb.Max.U) / 2.0, (fb.Min.V + fb.Max.V) / 2.0))
        else:                                                 # middle of the host box, on top
            hb = host.get_BoundingBox(None)
            pt = XYZ((hb.Min.X + hb.Max.X) / 2.0, (hb.Min.Y + hb.Max.Y) / 2.0, hb.Max.Z)
        try:
            return self.doc.Create.NewFamilyInstance(ref, pt, XYZ.BasisX, sym)
        except Exception:
            return self.doc.Create.NewFamilyInstance(pt, sym, host, self.level, StructuralType.NonStructural)

    # ---------- one type ----------
    def place(self, fam, sym, big=False):
        """big=True is the retry after a Revit error: much larger host (tall / wide doors and windows),
        pitched roof for roof-hosted families."""
        doc, lvl, z = self.doc, self.level, self.z
        if not sym.IsActive:
            sym.Activate()
            doc.Regenerate()
        pt = fam.FamilyPlacementType
        host = _hosting(fam)
        created, two_d = [], False
        if pt == FamilyPlacementType.OneLevelBased:
            inst = doc.Create.NewFamilyInstance(XYZ(0, 0, z), sym, lvl, _structural(fam))
        elif pt == FamilyPlacementType.OneLevelBasedHosted:
            w = _width(sym)
            if host == HOST_WALL:
                hh = _height(sym)
                if big:
                    length, wh = max(2 * w + 4.0 * FT, 10.0 * FT), max(2 * hh + 3.0 * FT, 10.0 * FT)
                else:
                    length, wh = max(w + 2.0 * FT, 3.0 * FT), max(hh + 1.5 * FT, 3.5 * FT)
                h = self._wall(length, wh / FT)
                created.append(h.Id)
                inst = doc.Create.NewFamilyInstance(XYZ(length / 2.0, 0, z), sym, h, lvl, StructuralType.NonStructural)
            elif host == HOST_FLOOR:
                size = max(2 * w + 4.0 * FT, 8.0 * FT) if big else max(w + 1.0 * FT, 2.0 * FT)
                h = self._floor(size)
                created.append(h.Id)
                inst = doc.Create.NewFamilyInstance(XYZ(size / 2.0, size / 2.0, z), sym, h, lvl, StructuralType.NonStructural)
            elif host == HOST_CEILING:
                size = max(2 * w + 4.0 * FT, 8.0 * FT) if big else max(w + 1.0 * FT, 2.0 * FT)
                h, hz = self._ceiling(size)
                created.append(h.Id)
                inst = doc.Create.NewFamilyInstance(XYZ(size / 2.0, size / 2.0, z + hz), sym, h, lvl, StructuralType.NonStructural)
            elif host == HOST_ROOF:
                size = max(2 * w + 4.0 * FT, 8.0 * FT) if big else max(w + 2.0 * FT, 4.0 * FT)
                h = self._roof(size, slope_deg=30.0 if big else 0.0)
                created.append(h.Id)
                inst = self._on_top_face(h, sym)
            else:
                raise Exception("hosted family with unknown host type %s" % host)
        elif pt == FamilyPlacementType.WorkPlaneBased:
            try:
                inst = doc.Create.NewFamilyInstance(lvl.GetPlaneReference(), XYZ(0, 0, z), XYZ.BasisX, sym)
            except Exception:
                w = _width(sym)
                h = self._wall(max(2 * w + 4.0 * FT, 10.0 * FT) if big else max(w + 2.0 * FT, 3.0 * FT),
                               10.0 if big else 3.5)
                created.append(h.Id)
                doc.Regenerate()
                face = HostObjectUtils.GetSideFaces(h, ShellLayerType.Exterior)[0]
                inst = doc.Create.NewFamilyInstance(face, XYZ(1.0 * FT, 0, z + 1.0 * FT), XYZ.BasisX, sym)
        elif pt == FamilyPlacementType.TwoLevelsBased:
            inst = doc.Create.NewFamilyInstance(XYZ(0, 0, z), sym, lvl, _structural(fam))
        elif pt in (FamilyPlacementType.CurveBased, FamilyPlacementType.CurveDrivenStructural):
            line = Line.CreateBound(XYZ(0, 0, z), XYZ(2.0 * FT, 0, z))
            st = _structural(fam)
            if pt == FamilyPlacementType.CurveDrivenStructural or st == StructuralType.Beam:
                inst = doc.Create.NewFamilyInstance(line, sym, lvl, StructuralType.Beam)
            else:
                inst = doc.Create.NewFamilyInstance(lvl.GetPlaneReference(), line, sym)
        elif pt == FamilyPlacementType.Adaptive:
            inst = AdaptiveComponentInstanceUtils.CreateAdaptiveComponentInstance(doc, sym)
            ids = AdaptiveComponentInstanceUtils.GetInstancePlacementPointElementRefIds(inst)
            for k, rid in enumerate(ids):
                rp = doc.GetElement(rid)
                rp.Position = XYZ((k % 2) * 1.0 * FT, (k // 2) * -1.0 * FT, z)
        elif pt in (FamilyPlacementType.ViewBased, FamilyPlacementType.CurveBasedDetail):
            if fam.FamilyCategory.Name in SKIP_CATS or "Tag" in fam.FamilyCategory.Name:
                raise Exception("tag / title block: needs a host or a sheet")
            if self.view2d is None:
                raise Exception("2D family in a 3D run (choose 2D mode)")
            two_d = True
            if pt == FamilyPlacementType.ViewBased:
                inst = doc.Create.NewFamilyInstance(XYZ(0, 0, 0), sym, self.view2d)
            else:
                inst = doc.Create.NewFamilyInstance(Line.CreateBound(XYZ(0, 0, 0), XYZ(2.0 * FT, 0, 0)), sym, self.view2d)
        else:
            raise Exception("placement type %s not supported" % pt)
        if inst is None:
            raise Exception("Revit returned no instance (%s, host %s)" % (pt, host))
        _mark(inst, MARK)
        _set_str(inst, BuiltInParameter.ALL_MODEL_MARK, "%s : %s" % (fam.Name, ename(sym)))
        hosts = list(created)              # a hosted insert follows its host when the host moves
        created.append(inst.Id)
        self._arrange(created, two_d, move_ids=(hosts if pt == FamilyPlacementType.OneLevelBasedHosted else None))
        return two_d

    # ---------- one family: one transaction per type, retried once with a large host ----------
    def place_family(self, fam):
        cat = fam.FamilyCategory.Name
        tg = TransactionGroup(self.doc, "SYMA showroom - " + fam.Name)
        tg.Start()
        try:
            for sid in fam.GetFamilySymbolIds():
                sym = self.doc.GetElement(sid)
                tname = ename(sym)
                reason = None
                for big in (False, True):
                    saved = self.grid.state()
                    qf = QuietFailures()
                    t = _tx(self.doc, "SYMA showroom - %s : %s" % (fam.Name, tname), qf)
                    t.Start()
                    try:
                        is2d = self.place(fam, sym, big)
                        status = t.Commit()
                        if str(status) == "Committed":
                            self.placed.append((cat, fam.Name, tname,
                                                ("2D view" if is2d else "3D") + (" - large host" if big else "")))
                            reason = None
                            break
                        reason = "Revit error, rolled back: %s" % (qf.error or status)
                    except Exception as ex:
                        reason = _diag(ex)
                        if t.HasStarted() and not t.HasEnded():
                            t.RollBack()
                    self.grid.restore(saved)
                if reason:
                    self.skipped.append((cat, fam.Name, tname, reason))
            tg.Assimilate()
        except Exception as ex:
            if tg.HasStarted() and not tg.HasEnded():
                tg.RollBack()
            self.skipped.append((cat, fam.Name, "(all types)", _diag(ex)))


def _set_double(el, bip, value):
    p = el.get_Parameter(bip)
    if p is not None and not p.IsReadOnly:
        p.Set(value)
