# -*- coding: utf-8 -*-
"""Shared helpers for the SYMA Element Catalog panel (IronPython 2.7, Revit 2026)."""
import os, re, json, io, datetime
import syma_json   # ASCII-safe writer: IronPython json breaks on accented text

EXT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(EXT_ROOT, "warehouse_config.json")
SKIP_DIRS = ("zbackup", "backup", "backups", "_archive", "archive", "old")
BACKUP_RE = re.compile(r"\.\d{4}\.rfa$", re.I)
QA_FILE = "_warehouse_qa.json"
DEFAULTS = {"library_root": "", "outbox": "", "diroots_settings": "", "revit_version": "2026",
            "name_regex": r"^[A-Za-z0-9][A-Za-z0-9_\-]*$", "size_limit_mb": 5, "showroom_spacing_m": 3.0}


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.isfile(CONFIG_PATH):
        try:
            with io.open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def save_config(cfg):
    syma_json.write(CONFIG_PATH, cfg, indent=2)


def library_root(forms=None, ask=False, doc=None):
    """Library root: config value; else the folder of the open Element Catalog .rvt; else ask once and remember."""
    cfg = load_config()
    root = cfg.get("library_root") or ""
    if not os.path.isdir(root) and doc is not None and doc.PathName and not doc.IsFamilyDocument:
        here = os.path.dirname(doc.PathName)
        if os.path.isdir(here):
            root = here
    if (ask or not os.path.isdir(root)) and forms is not None:
        picked = forms.pick_folder(title="Family library folder (Drive)")
        if picked:
            root = picked
    if os.path.isdir(root) and root != cfg.get("library_root"):
        cfg["library_root"] = root
        save_config(cfg)
    return root if os.path.isdir(root) else None


def outbox_dir(root=None):
    """Publish's outbox (_registry.json): settings value; else <library folder>/outbox;
    else Documents/SYMA_ElementCatalog_outbox. Never a fixed drive letter."""
    o = load_config().get("outbox") or ""
    if o and os.path.isdir(os.path.splitdrive(o)[0] + os.sep if os.path.splitdrive(o)[0] else o):
        return o
    root = root or load_config().get("library_root") or ""
    if root and os.path.isdir(root):
        return os.path.join(root, "outbox")
    return os.path.join(os.path.expanduser("~"), "Documents", "SYMA_ElementCatalog_outbox")


def diroots_settings():
    """DiRoots FamilyReviser repository file: settings value; else the standard per-user location."""
    p = load_config().get("diroots_settings") or ""
    if p:
        return p
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "DiRootsOne", "FamilyReviser",
                        "Profiles", "RepositorySettings.xml")


def iter_rfa(root):
    """All .rfa families under root, skipping backup folders and .0001.rfa backups."""
    out = []
    for cur, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.strip().lower() not in SKIP_DIRS)
        for n in sorted(names):
            if n.lower().endswith(".rfa") and not BACKUP_RE.search(n):
                out.append(os.path.join(cur, n))
    return out


def rfa_index(root):
    """Family name -> .rfa path."""
    return dict((os.path.splitext(os.path.basename(p))[0], p) for p in iter_rfa(root))


# ---- Element Catalog Revit file: version + changelog -------------------------------------------
WH_FILE = "SYMA_Element_Catalog.rvt"
VERSION_FILE = "_warehouse_version.json"


def is_warehouse_doc(doc):
    try:
        return (not doc.IsFamilyDocument) and doc.Title.lower().startswith("syma_element_catalog")
    except Exception:
        return False


def load_version(root):
    path = os.path.join(root, VERSION_FILE) if root else ""
    if path and os.path.isfile(path):
        try:
            with io.open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"version": "0.0", "date": "", "by": "", "file": WH_FILE, "changes": []}


def save_version(root, data):
    syma_json.write(os.path.join(root, VERSION_FILE), data, indent=2)
    lines = [u"# SYMA Element Catalog file - changelog", u"",
             u"Current version: **v%s** (%s, %s)" % (data["version"], data["date"], data["by"]), u""]
    for c in data["changes"]:
        lines.append(u"- **v%s** %s %s: %s" % (c["version"], c["date"], c["by"], c["text"]))
    with io.open(os.path.join(root, "_warehouse_changelog.md"), "w", encoding="utf-8") as f:
        f.write(u"\n".join(lines) + u"\n")


def file_status(doc, root):
    """Compares the opened file with the master copy in the library root."""
    master = os.path.join(root, WH_FILE) if root else ""
    opened = doc.PathName or ""
    if not master or not os.path.isfile(master):
        return "warn", "No %s found in the library root yet. Save this file there as the master." % WH_FILE
    if opened and os.path.normcase(os.path.abspath(opened)) == os.path.normcase(os.path.abspath(master)):
        return "ok", "You opened the master copy from the library."
    try:
        if opened and os.path.getmtime(master) > os.path.getmtime(opened) + 60:
            return "old", "OUTDATED: the library has a newer master (saved %s). Close this copy and download the master." % \
                datetime.datetime.fromtimestamp(os.path.getmtime(master)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    return "ok", "Your copy is up to date with the library master."


def show_start_window(doc, forms):
    root = library_root(None, doc=doc)
    v = load_version(root)
    level, status = file_status(doc, root) if root else ("warn", "Library folder not set: run any Element Catalog button once.")
    changes = v.get("changes", [])[:12]
    log_txt = u"\n".join(u"v%s  %s  %s\n    %s" % (c["version"], c["date"], c["by"], c["text"]) for c in changes) or u"No changes logged yet."
    forms.alert(u"SYMA Element Catalog file  -  v%s" % v.get("version", "0.0"),
                title="SYMA Element Catalog",
                sub_msg=u"%s\nLast change: %s by %s\nLibrary: %s" % (status, v.get("date") or "-", v.get("by") or "-", root or "-"),
                expanded=u"LAST CHANGES\n\n" + log_txt,
                warn_icon=(level != "ok"))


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
