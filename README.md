<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/syma-primary-logo-on-dark.svg">
    <img src="assets/syma-primary-logo-on-light.svg" alt="SYMA" width="280">
  </picture>
</p>

<h1 align="center">SYMA Element Catalog</h1>

<p align="center">
  <b>A versioned, checked and findable Revit family library — as a pyRevit extension.</b><br>
  Publish every family as a lightweight 3D/2D preview, run QA on the whole library and keep a changelog that writes itself.
</p>

<p align="center">
  <img alt="Revit 2026" src="https://img.shields.io/badge/Revit-2026-141414?style=flat-square">
  <img alt="pyRevit" src="https://img.shields.io/badge/pyRevit-IronPython%202.7-141414?style=flat-square">
  <img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-FF4A1C?style=flat-square">
  <img alt="Status: beta" src="https://img.shields.io/badge/status-beta-B9B6AE?style=flat-square">
</p>

---

## Why

Ask your team where the newest door family is. Count the different answers.

Families get searched for, rebuilt and edited on every project, and rarely saved back. When one breaks, nobody knows what changed or which version is live. The SYMA Element Catalog turns a folder of `.rfa` files into a library you can trust:

- **Publish** — every family becomes a small, self-contained 3D (glTF 2.0) or 2D (SVG) preview package with a version number.
- **Check** — naming, size, category and suspiciously simple geometry are flagged before a family reaches the team.
- **Find** — the packages are plain JSON, so any web catalog, database or script can show them.
- **Track** — changed content bumps the version and writes the history automatically.

## The panel

The extension adds an **Element Catalog** panel to a **SYMA** tab in Revit.

| Button | What it does |
|---|---|
| **Start** | Version and status of your copy of the catalog file, last changes. |
| **Load Library** | Loads (or reloads) every library family into the catalog project file, optionally on a showroom grid. |
| **QA Check** | Checks every `.rfa` (naming rule, Revit version, file size, preview package) and writes a CSV and a JSON QA report. |
| **Publish to Catalog** | Exports a 3D or 2D preview package next to each `.rfa`, bumps the version when content changed, and shows a graphical results window (published, unchanged, check, refused, failed, skipped). |
| **Log Change** | Bumps the catalog file version and appends to the changelog. |
| **Build Showroom** | Places one instance of every type on a level (3D, with generic hosts for doors, windows and face-based families) or on a dedicated plan (2D detail and annotation families). |
| **Repo + DiRoots** | Exports loaded families into category folders and registers each folder as a [DiRoots FamilyReviser](https://diroots.com/) repository. Optional. |
| **Settings** | Library folder, outbox, naming rule, size limit, Revit version — saved per PC. |

## Install

**Requirements:** Revit 2026, [pyRevit](https://github.com/pyrevitlabs/pyRevit) (current release).

**With the pyRevit CLI**

```bash
pyrevit extend ui SYMA_ElementCatalog https://github.com/symastudio/syma-element-catalog.git --branch=main
```

**Manually**

1. Download this repository as a ZIP (**Code → Download ZIP**) and unzip it.
2. Rename the folder to `SYMA_ElementCatalog.extension`.
3. Put it in a folder of your choice and add that folder in **pyRevit → Settings → Custom Extension Directories**.
4. Click **pyRevit → Reload**. A **SYMA** tab appears.

## Quick start

1. **Settings** → choose your library folder (the folder that holds your `.rfa` files, one subfolder per category works best) and, if you like, a naming rule (regular expression).
2. **QA Check** → see which families break the rules.
3. **Publish to Catalog** → in a project, pick the library folder to publish all families; with a family open, it publishes just that one. A `<Family>.symapkg.json` is written next to each `.rfa`.
4. Show the packages in the viewer of your choice — see [docs/package-format.md](docs/package-format.md).

**Unattended runs:** set the environment variable `SYMA_CATALOG_FOLDER=<library folder>` and run *Publish to Catalog* through the pyRevit command line.

## Package format

Each package is one JSON file:

```json
{
  "schema": "syma-element-package/1",
  "family": { "name": "...", "category": "Doors", "version": "1.2", "types": [ ... ], "history": [ ... ] },
  "model":   { "asset": { "version": "2.0" }, "...": "self-contained glTF 2.0" }
}
```

2D families carry `"drawing": { "svg": "<svg ...>", "size": [w, h] }` instead of `"model"`. Details: [docs/package-format.md](docs/package-format.md).

## Good to know

- Preview packages are kept under about 240 KB: if the fine-detail model is too large, Publish falls back to medium, then coarse detail.
- Void forms and view-specific elements (filled regions, symbolic lines) are not exported as 3D geometry.
- Families with under 60 triangles get a *check* status and an element breakdown in the log, so plain-box exports are easy to spot.
- Built and tested on Revit 2026. Other versions may work but are not tested yet.

## Contributing

Issues and pull requests are welcome. Please describe your Revit and pyRevit versions, and attach the Publish log for export problems.

## License

[GPL-3.0](LICENSE) © 2026 Gábor Bazsali / SYMA Studio. You may use, study, change and share this software; changed versions you distribute must stay under GPL-3.0.

<p align="center"><sub><b>SYMA</b> · System · Model · Architecture · <a href="https://symastudio.com">symastudio.com</a></sub></p>
