# Package format — `syma-element-package/1`

*Publish to Catalog* writes one `<FamilyName>.symapkg.json` per family. It is UTF-8 JSON written with ASCII escapes, so it is safe in any tool.

## Top level

| Key | Type | Notes |
|---|---|---|
| `schema` | string | Always `syma-element-package/1`. |
| `family` | object | Metadata, see below. |
| `model` | object | 3D families: a complete glTF 2.0 document (buffers embedded as data URIs). |
| `drawing` | object | 2D families: `{ "svg": "<svg…>", "size": [width_mm, height_mm] }`, or `{ "png": "data:image/png;base64,…", "size": null }` when no vector content was found. |

Exactly one of `model` or `drawing` is present.

## `family`

| Key | Type | Notes |
|---|---|---|
| `name` | string | Family name (file name without `.rfa`). |
| `category` | string | Revit family category, e.g. `Doors`. |
| `kind` | string | `3d` or `2d`. |
| `space` | string | 2D only: `paper` for annotation families, `model` for detail items. |
| `version` | string | `major.minor`. The minor number goes up when geometry or the type table changed since the last publish. |
| `updated` | string | Date of the last publish, `YYYY-MM-DD`. |
| `revitVersion` | string | Revit version that exported the package. |
| `path` | string | Path relative to the library folder. |
| `types` | array | One entry per family type with its parameter values. |
| `history` | array | Latest first, max 20: `{ "version", "date", "note" }`. |
| `preview` | string | Present when a coarser detail level was used to stay under the size limit. |

## Versioning

A hash of the type table and the preview geometry is kept in `_registry.json` in the outbox. Same hash → the package is left untouched (*unchanged*). Different hash → version +0.1 and a new history entry.

## Size

Packages are kept under about 240 KB so they fit typical web databases. Imported meshes (cars, people, furniture from other tools) can stay above that limit at every detail level; those are reported as *refused* in the results window.

## QA report

*QA Check* also writes `_warehouse_qa.json` (`schema: syma-catalog-qa/1`) in the library root: one entry per family with its issues, for use in a catalog or a CI check.
