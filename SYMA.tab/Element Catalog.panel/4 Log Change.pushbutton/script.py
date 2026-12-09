# -*- coding: utf-8 -*-
"""Logs a change of the Element Catalog file: version +0.1 (or +1.0), date, who, what. Writes
_warehouse_version.json and _warehouse_changelog.md in the library root (shown in the start window
and readable by any catalog viewer)."""
import os, datetime, getpass
from pyrevit import forms
import syma_wh_common as wh

doc = __revit__.ActiveUIDocument.Document if __revit__.ActiveUIDocument else None  # noqa: F821
try:
    _SHIFT = __shiftclick__  # noqa: F821  (pyRevit: Shift+click = choose the library folder again)
except NameError:
    _SHIFT = False
root = wh.library_root(forms, ask=_SHIFT, doc=doc)
if not root:
    forms.alert("Library folder not set.", exitscript=True)
v = wh.load_version(root)
text = forms.ask_for_string(prompt="What changed in the Element Catalog file? (one line)", title="Log change - now v%s" % v["version"])
if not text:
    forms.alert("Nothing logged.", exitscript=True)
kind = forms.CommandSwitchWindow.show(["Minor change (+0.1)", "Major change (+1.0)"], message="Version step")
if not kind:
    forms.alert("Nothing logged.", exitscript=True)
major, minor = [int(x) for x in (v["version"] + ".0").split(".")[:2]]
new = "%d.0" % (major + 1) if kind.startswith("Major") else "%d.%d" % (major, minor + 1)
today = datetime.date.today().isoformat()
who = getpass.getuser()
v.update({"version": new, "date": today, "by": who, "file": wh.WH_FILE})
v["changes"] = [{"version": new, "date": today, "by": who, "text": text.strip()}] + v.get("changes", [])[:99]
wh.save_version(root, v)
master = os.path.join(root, wh.WH_FILE)
same = doc is not None and doc.PathName and os.path.normcase(os.path.abspath(doc.PathName)) == os.path.normcase(os.path.abspath(master))
forms.alert("Logged v%s." % new,
            sub_msg=("Now save the file (Ctrl+S)." if same else
                     "Now save this file and upload it to the library root as %s (replace the master)." % wh.WH_FILE))
