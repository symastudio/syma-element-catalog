# -*- coding: utf-8 -*-
"""Element Catalog start window: current version of the Element Catalog file, status of your copy, last changes.
The automatic window when the file opens (startup.py, Revit DocumentOpened event) stays a small alert; this button shows
the full styled report."""
from pyrevit import forms, script
import syma_wh_common as wh

doc = __revit__.ActiveUIDocument.Document if __revit__.ActiveUIDocument else None  # noqa: F821
out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, "Start")
except Exception:
    out = None
if out is None or doc is None:
    wh.show_start_window(doc, forms)
    script.exit()

root = wh.library_root(None, doc=doc)
v = wh.load_version(root)
level, status = wh.file_status(doc, root) if root else ("warn", "Library folder not set: run any Element Catalog button once.")
out.print_md("## SYMA Element Catalog file  v%s" % v.get("version", "0.0"))
out.print_md(("**%s**" if level != "ok" else "%s") % status)
out.print_md("Last change: %s by %s  \nLibrary folder: `%s` (Shift+click QA Check, Load Library, Publish or Log Change to choose another)" % (
    v.get("date") or "-", v.get("by") or "-", root or "-"))
changes = v.get("changes", [])[:12]
out.print_md("### Last changes")
if changes:
    out.print_table([[c.get("version", ""), c.get("date", ""), c.get("by", ""), c.get("text", "")] for c in changes],
                    columns=["Version", "Date", "By", "Change"])
else:
    out.print_md("No changes logged yet.")
