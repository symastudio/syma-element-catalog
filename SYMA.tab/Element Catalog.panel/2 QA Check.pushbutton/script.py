# -*- coding: utf-8 -*-
"""SYMA Element Catalog QA Check
Checks every .rfa in the family library without opening it:
naming rule, Revit version, file size, 3D/2D package up to date, backups left behind.
Writes _warehouse_qa.json (machine-readable QA report for your catalog or CI) and _warehouse_qa.csv (Excel)
into the library root."""
import os, re, io, json, datetime, getpass
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import BasicFileInfo
from pyrevit import forms, script
import syma_wh_common as wh

out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, 'QA Check')
except Exception:
    pass
cfg = wh.load_config()
try:
    _SHIFT = __shiftclick__  # noqa: F821  (pyRevit: Shift+click = choose the library folder again)
except NameError:
    _SHIFT = False
root = wh.library_root(forms, ask=_SHIFT, doc=__revit__.ActiveUIDocument.Document if __revit__.ActiveUIDocument else None)  # noqa: F821
if not root:
    script.exit()
name_re = re.compile(cfg["name_regex"])
limit = float(cfg.get("size_limit_mb", 5)) * 1024 * 1024
target = str(cfg.get("revit_version", "2026"))

paths = wh.iter_rfa(root)
results, rows = {}, []
seen = {}
with forms.ProgressBar(title="QA check {value}/{max_value}", cancellable=True) as pb:
    for i, p in enumerate(paths):
        if pb.cancelled:
            break
        pb.update_progress(i + 1, len(paths))
        name = os.path.splitext(os.path.basename(p))[0]
        rel = os.path.relpath(p, root)
        issues = []
        def add(level, code, text):
            issues.append({"level": level, "code": code, "text": text})
            rows.append((rel, level, code, text))
        if not name_re.match(name):
            add("fail", "NAME", "Name does not follow the family naming rule (name_regex)" + (" (contains spaces)" if " " in name else ""))
        if name in seen:
            add("fail", "DUP", "Same family name also in " + seen[name])
        seen.setdefault(name, os.path.dirname(rel))
        try:
            ver = str(BasicFileInfo.Extract(p).Format)
            if ver != target:
                add("fail" if ver < target else "warn", "VER", "Saved in Revit %s, standard is %s" % (ver, target))
        except Exception as ex:
            add("fail", "READ", "Revit cannot read the file info: %s" % ex)
        size = os.path.getsize(p)
        if size > limit:
            add("warn", "SIZE", "File is %.1f MB (limit %.0f MB)" % (size / 1048576.0, limit / 1048576.0))
        pkg = os.path.join(os.path.dirname(p), name + ".symapkg.json")
        if not os.path.isfile(pkg):
            add("info", "PKG", "No 3D/2D package yet: run Publish to Catalog")
        elif os.path.getmtime(pkg) < os.path.getmtime(p):
            add("warn", "PKG", "3D/2D package is older than the .rfa: publish again")
        if any(wh.BACKUP_RE.search(n) and n.startswith(name + ".") for n in os.listdir(os.path.dirname(p))):
            add("info", "BAK", "Backup copies (.0001.rfa) next to the family")
        results[name] = {"path": rel, "issues": issues}

now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
report = {"schema": "syma-catalog-qa/1", "generated": now, "by": getpass.getuser(),
          "revit_version": target, "families": len(results), "results": results}
wh.syma_json.write(os.path.join(root, wh.QA_FILE), report)      # ASCII-safe, atomic
csv = [u"Family;Level;Check;Issue"] + [u";".join(unicode(x).replace(";", ",") for x in r) for r in rows]  # noqa: F821
with io.open(os.path.join(root, "_warehouse_qa.csv"), "w", encoding="utf-8") as f:
    f.write(u"\ufeff" + u"\n".join(csv) + u"\n")     # one BOM at the start (Excel), one write

fails = sum(1 for r in rows if r[1] == "fail")
warns = sum(1 for r in rows if r[1] == "warn")
clean = sum(1 for v in results.values() if not [x for x in v["issues"] if x["level"] != "info"])
out.print_md("## Element Catalog QA: %d families" % len(results))
out.print_md("**%d clean** · %d failures · %d warnings · report written to `%s`" % (clean, fails, warns, os.path.join(root, wh.QA_FILE)))
out.print_md("Library folder: `%s` - %d .rfa checked. Wrong folder? **Shift+click** QA Check to choose another." % (root, len(results)))
out.print_table([r for r in rows if r[1] != "info"][:300], columns=["Family", "Level", "Check", "Issue"])
out.print_md("Next: open the QA report next to the library, or feed it to your catalog.")
