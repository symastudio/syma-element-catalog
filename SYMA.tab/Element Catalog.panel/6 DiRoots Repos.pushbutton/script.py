# -*- coding: utf-8 -*-
"""Exports the families of the open file into their category folders of the repo (optional) and
registers every category folder as a DiRoots FamilyReviser repository.

Writes %LOCALAPPDATA%\\DiRootsOne\\FamilyReviser\\Profiles\\RepositorySettings.xml (the file FamilyReviser
reads its repository list from). A copy of the old file is kept as RepositorySettings.xml.bak.
Close FamilyReviser before running - it writes the same file when it saves or closes.
The repo folder is asked every time; every first-level folder becomes one repository
(skipped: outbox, backup / archive / old, names starting with _ or .).
"""
import os
import shutil
import datetime
import clr
clr.AddReference("System.Xml")
from System import Guid
from System.Xml import XmlDocument, XmlWriter, XmlWriterSettings
from System.Text import UTF8Encoding
from pyrevit import forms, script
from Autodesk.Revit.DB import FilteredElementCollector, Family, SaveAsOptions
import syma_wh_common as wh

doc = __revit__.ActiveUIDocument.Document if __revit__.ActiveUIDocument else None  # noqa: F821

out = script.get_output()
try:
    import syma_brand
    syma_brand.style(out, "DiRoots Repos")
except Exception:
    pass

SETTINGS = wh.diroots_settings()          # 7 Settings can point elsewhere
SKIP = set(wh.SKIP_DIRS) | {"outbox"}
# Standard category folders of the Element Catalog repo (created when missing)
STANDARD_FOLDERS = (
    "AIR TERMINALS",
    "AUDIO VISUAL DEVICES",
    "CABLE TRAY FITTINGS",
    "CASEWORK",
    "COLUMNS",
    "COMMUNICATION DEVICES",
    "CONDUIT FITTINGS",
    "CURTAIN PANELS",
    "CURTAIN WALL MULLIONS",
    "DATA DEVICES",
    "DETAIL ITEMS",
    "DOORS",
    "DUCT ACCESSORIES",
    "DUCT FITTINGS",
    "ELECTRICAL EQUIPMENT",
    "ELECTRICAL FIXTURES",
    "ENTOURAGE",
    "FIRE ALARM DEVICES",
    "FIRE PROTECTION",
    "FOOD SERVICE EQUIPMENT",
    "FURNITURE",
    "FURNITURE SYSTEMS",
    "GENERIC ANNOTATIONS",
    "GENERIC MODELS",
    "HARDSCAPE",
    "LIGHTING DEVICES",
    "LIGHTING FIXTURES",
    "MASS",
    "MECHANICAL CONTROL DEVICES",
    "MECHANICAL EQUIPMENT",
    "MEDICAL EQUIPMENT",
    "NURSE CALL DEVICES",
    "PARKING",
    "PIPE ACCESSORIES",
    "PIPE FITTINGS",
    "PLANTING",
    "PLUMBING EQUIPMENT",
    "PLUMBING FIXTURES",
    "PROFILES",
    "RAILINGS",
    "SECURITY DEVICES",
    "SIGNAGE",
    "SITE",
    "SPECIALTY EQUIPMENT",
    "SPRINKLERS",
    "STRUCTURAL COLUMNS",
    "STRUCTURAL CONNECTIONS",
    "STRUCTURAL FOUNDATIONS",
    "STRUCTURAL FRAMING",
    "STRUCTURAL STIFFENERS",
    "STRUCTURAL TRUSSES",
    "TAGS",
    "TELEPHONE DEVICES",
    "TEMPORARY STRUCTURES",
    "TITLE BLOCKS",
    "VERTICAL CIRCULATION",
    "WINDOWS",
    "ZONE EQUIPMENT",
)


# ---- 1 repo folder: the library folder from Settings, or another one ------------------------------
lib = wh.load_config().get("library_root") or ""
root = None
if lib and os.path.isdir(lib):
    pick = forms.CommandSwitchWindow.show(["Library folder: " + lib, "Choose another folder"],
                                          message="Repo folder for the category folders:")
    if not pick:
        script.exit()
    root = lib if pick.startswith("Library") else None
if not root:
    root = forms.pick_folder(title="Repo folder - its category folders become DiRoots repositories")
if not root:
    script.exit()


# ---- 1a create the missing standard category folders --------------------------------------------
created = []
for c in STANDARD_FOLDERS:
    d = os.path.join(root, c)
    if not os.path.isdir(d):
        try:
            os.makedirs(d)
            created.append(c)
        except Exception:
            pass


def folder_for(cat_name):
    """Category -> repo folder: every '... Tags' category goes to TAGS, the rest UPPER CASE."""
    return "TAGS" if cat_name.endswith(" Tags") else cat_name.upper()


# ---- 1b export the loaded families into their category folders (optional) ----------------------
exported = []
if doc is not None and not doc.IsFamilyDocument:
    fams = sorted([f for f in FilteredElementCollector(doc).OfClass(Family)
                   if f.IsEditable and not f.IsInPlace and f.FamilyCategory is not None],
                  key=lambda f: (f.FamilyCategory.Name, f.Name))
    how = forms.CommandSwitchWindow.show(
        ["Export - keep files already in the repo", "Export - overwrite files in the repo", "No export"],
        message="Export the %d loaded families of '%s' into their category folders of\n%s ?" % (
            len(fams), doc.Title, root)) if fams else "No export"
    if how and how.startswith("Export"):
        overwrite = "overwrite" in how
        with forms.ProgressBar(title="Exporting {value}/{max_value}", cancellable=True) as pb:
            for i, f in enumerate(fams):
                if pb.cancelled:
                    break
                pb.update_progress(i + 1, len(fams))
                cat = f.FamilyCategory.Name
                folder = os.path.join(root, folder_for(cat))
                target = os.path.join(folder, f.Name + ".rfa")
                if os.path.isfile(target) and not overwrite:
                    exported.append((cat, f.Name, folder_for(cat), "already in the repo, kept"))
                    continue
                fdoc = None
                try:
                    if not os.path.isdir(folder):
                        os.makedirs(folder)
                    fdoc = doc.EditFamily(f)
                    so = SaveAsOptions()
                    so.OverwriteExistingFile = True
                    so.MaximumBackups = 1
                    fdoc.SaveAs(target, so)
                    exported.append((cat, f.Name, folder_for(cat), "exported"))
                except Exception as ex:
                    exported.append((cat, f.Name, folder_for(cat), "FAILED: %s" % str(ex)[:120]))
                finally:
                    if fdoc is not None:
                        try:
                            fdoc.Close(False)
                        except Exception:
                            pass
                    bak = os.path.join(folder, f.Name + ".0001.rfa")      # Revit's save backup
                    if os.path.isfile(bak):
                        try:
                            os.remove(bak)
                        except Exception:
                            pass

cats = sorted(d for d in os.listdir(root)
              if os.path.isdir(os.path.join(root, d))
              and d.strip().lower() not in SKIP and not d.startswith((".", "_")))
if not cats:
    forms.alert("No category folders in\n%s" % root, exitscript=True)

# ---- 2 mode -----------------------------------------------------------------------------------
mode = forms.CommandSwitchWindow.show(
    ["Replace the repository list", "Add to the existing list"],
    message="%d category folders in %s.\nClose DiRoots FamilyReviser first." % (len(cats), root))
if not mode:
    script.exit()
replace = mode.startswith("Replace")

# ---- 3 read / create the settings file ---------------------------------------------------------
xml = XmlDocument()
if os.path.isfile(SETTINGS):
    xml.Load(SETTINGS)
    shutil.copy2(SETTINGS, SETTINGS + ".bak")
else:
    if not os.path.isdir(os.path.dirname(SETTINGS)):
        os.makedirs(os.path.dirname(SETTINGS))
    xml.LoadXml('<?xml version="1.0" encoding="utf-8"?><RepositorySettings>'
                '<IsDeleteBackup>false</IsDeleteBackup><MaximumBackups>10</MaximumBackups>'
                '<SubFolderDepth>1</SubFolderDepth><ExportByCategory>false</ExportByCategory>'
                '<RepoList /></RepositorySettings>')
top = xml.DocumentElement
repo_list = top.SelectSingleNode("RepoList")
if repo_list is None:
    repo_list = top.AppendChild(xml.CreateElement("RepoList"))

existing = {}
for n in list(repo_list.SelectNodes("RepositoryInfo")):
    loc = n.SelectSingleNode("Location")
    key = os.path.normcase(os.path.normpath(loc.InnerText)) if loc is not None else ""
    if replace:
        repo_list.RemoveChild(n)
    else:
        existing[key] = n


def add(parent, tag, text=None):
    e = xml.CreateElement(tag)
    if text is not None:
        e.InnerText = text
    parent.AppendChild(e)
    return e


added, kept = [], []
for c in cats:
    loc = os.path.join(root, c)
    if os.path.normcase(os.path.normpath(loc)) in existing:
        kept.append(c)
        continue
    r = add(repo_list, "RepositoryInfo")
    add(r, "UniqueId", str(Guid.NewGuid()))
    add(r, "IsSelected", "false")
    add(r, "IsSelectedImport", "false")
    add(r, "Location", loc)
    add(r, "RepositoryName", c)
    add(r, "EnableBrowse", "false")
    add(r, "Visibility", "Visible")
    add(r, "IsExpanded", "false")
    add(r, "Children")
    add(r, "AssignedFamiliesIds")
    added.append(c)

# ---- 4 write (UTF-8 without BOM, indented, CRLF - same as FamilyReviser) -----------------------
ws = XmlWriterSettings()
ws.Indent = True
ws.IndentChars = "  "
ws.NewLineChars = "\r\n"
ws.Encoding = UTF8Encoding(False)
w = XmlWriter.Create(SETTINGS, ws)
try:
    xml.Save(w)
finally:
    w.Close()

out.print_md("## Repo + DiRoots")
out.print_md("Category folders: %d standard folders checked, **%d created**%s." % (
    len(STANDARD_FOLDERS), len(created), (": " + ", ".join(created)) if created else " (all existed)"))
out.print_md("Repo folder `%s` - **%d added**, %d already registered%s.  \nSettings: `%s` (old copy: `.bak`)" % (
    root, len(added), len(kept), ", previous list replaced" if replace else "", SETTINGS))
out.print_table([[c, os.path.join(root, c), "added" if c in added else "already registered"] for c in cats],
                columns=["Repository", "Location", "Status"])
if exported:
    n_ok = sum(1 for r in exported if r[3] == "exported")
    n_fail = sum(1 for r in exported if r[3].startswith("FAILED"))
    out.print_md("### Families exported to the repo")
    out.print_md("**%d exported**, %d already in the repo (kept), %d failed." % (
        n_ok, sum(1 for r in exported if r[3].startswith("already")), n_fail))
    out.print_table([r for r in exported if r[3] != "exported"][:300] or [["-", "-", "-", "all exported"]],
                    columns=["Category", "Family", "Folder", "Status"])
out.print_md("Open FamilyReviser › Export › Preferences: the repositories are listed. "
             "If it was open while this ran, close it and run this button again.")
