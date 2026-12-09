# -*- coding: utf-8 -*-
"""Element Catalog settings - every path and rule in one place, so the panel runs on any PC
without code changes. Saved in warehouse_config.json next to the extension (one per PC / install).
Empty outbox / DiRoots path = automatic:
  outbox  -> <library folder>\\outbox
  DiRoots -> %LOCALAPPDATA%\\DiRootsOne\\FamilyReviser\\Profiles\\RepositorySettings.xml
"""
import os
from pyrevit import forms, script
import syma_wh_common as wh

out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, "Settings")
except Exception:
    pass


def show(v, auto=None):
    if v:
        return v + ("" if os.path.exists(v) else "   (NOT FOUND)")
    return "automatic -> " + auto if auto else "not set"


while True:
    cfg = wh.load_config()
    root = cfg.get("library_root") or ""
    items = [
        "1  Library folder (repo):  " + show(root),
        "2  Outbox (_registry.json):  " + show(cfg.get("outbox"), wh.outbox_dir(root or None)),
        "3  DiRoots FamilyReviser file:  " + show(cfg.get("diroots_settings"), wh.diroots_settings()),
        "4  Revit version standard:  " + str(cfg.get("revit_version")),
        "5  Family naming rule (regex):  " + str(cfg.get("name_regex")),
        "6  Max family size (MB):  " + str(cfg.get("size_limit_mb")),
        "7  Outbox and DiRoots back to automatic",
        "Done",
    ]
    pick = forms.CommandSwitchWindow.show(items, message="SYMA Element Catalog - settings of this PC")
    if not pick or pick == "Done":
        break
    k = pick[0]
    if k == "1":
        f = forms.pick_folder(title="Library folder (repo): the folder with the category folders")
        if f:
            cfg["library_root"] = f
    elif k == "2":
        f = forms.pick_folder(title="Outbox folder for _registry.json")
        if f:
            cfg["outbox"] = f
    elif k == "3":
        f = forms.pick_file(file_ext="xml", title="DiRoots FamilyReviser RepositorySettings.xml")
        if f:
            cfg["diroots_settings"] = f
    elif k == "4":
        v = forms.ask_for_string(default=str(cfg.get("revit_version")), prompt="Revit version standard (QA Check):")
        if v:
            cfg["revit_version"] = v.strip()
    elif k == "5":
        v = forms.ask_for_string(default=str(cfg.get("name_regex")),
                                 prompt="Family naming rule as regular expression (QA Check). '.*' = no rule:")
        if v:
            cfg["name_regex"] = v.strip()
    elif k == "6":
        v = forms.ask_for_string(default=str(cfg.get("size_limit_mb")), prompt="Max .rfa size in MB (QA Check):")
        try:
            cfg["size_limit_mb"] = float(v)
        except (TypeError, ValueError):
            pass
    elif k == "7":
        cfg["outbox"], cfg["diroots_settings"] = "", ""
    wh.save_config(cfg)

cfg = wh.load_config()
root = cfg.get("library_root") or ""
out.print_md("## Element Catalog settings of this PC")
out.print_table([
    ["Library folder (repo)", show(root)],
    ["Outbox", show(cfg.get("outbox"), wh.outbox_dir(root or None))],
    ["DiRoots FamilyReviser file", show(cfg.get("diroots_settings"), wh.diroots_settings())],
    ["Revit version standard", cfg.get("revit_version")],
    ["Family naming rule", cfg.get("name_regex")],
    ["Max family size (MB)", cfg.get("size_limit_mb")],
], columns=["Setting", "Value"])
out.print_md("Saved in `%s`." % wh.CONFIG_PATH)
