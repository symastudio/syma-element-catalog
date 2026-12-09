# -*- coding: utf-8 -*-
"""SYMA Element Catalog - shows the start window when the Element Catalog file is opened.

Uses the Revit DocumentOpened event, not a pyRevit doc-opened hook (removed in panel v0.23):
a hook runs on EVERY document Revit opens, including each family that Publish to Catalog and
DiRoots Repos open in the background, and pyRevit gave every hook run its own output window,
which then captured the running tool's output (one "hooks.doc-opened" window per family).
This handler ignores family documents and never prints."""
try:
    import syma_wh_common as wh

    def _syma_catalog_opened(sender, args):
        try:
            doc = args.Document
            if doc is None or doc.IsFamilyDocument or not wh.is_warehouse_doc(doc):
                return
            from pyrevit import forms
            wh.show_start_window(doc, forms)
        except Exception:
            pass

    __revit__.Application.DocumentOpened += _syma_catalog_opened  # noqa: F821
except Exception:
    pass
