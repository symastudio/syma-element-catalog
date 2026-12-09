# -*- coding: utf-8 -*-
"""SYMA Element Catalog output styling - the SYMA identity, same as SYMA PlantoBIM
(dark ground, IBM Plex, signal orange) for the pyRevit output window and HTML reports. (pyRevit output window, HTML reports).
IronPython 2.7 + CPython 3."""
INK = "#141414"        # ground
PAPER = "#F3F3F1"      # text on dark
SIGNAL = "#FF4A1C"     # signal orange - accents, "needs attention"
MUTED = "#B9B6AE"      # secondary text
GREY = "#6E6C67"
RULE = "#3A3936"
TRACK = "#2E2D2B"
FONTS = ("<link href='https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600"
         "&family=IBM+Plex+Sans:wght@400;500;600&display=swap' rel='stylesheet'>")

LOGO_SVG = (
    '<svg width="34" height="34" viewBox="0 0 52 52" aria-hidden="true">'
    '<rect x="1" y="1" width="23" height="23" fill="none" stroke="%(p)s" stroke-width="2.5"/>'
    '<rect x="28" y="1" width="23" height="23" fill="none" stroke="%(p)s" stroke-width="2.5"/>'
    '<rect x="1" y="28" width="23" height="23" fill="none" stroke="%(p)s" stroke-width="2.5"/>'
    '<rect x="28" y="28" width="24" height="24" fill="%(s)s"/>'
    '<text x="40" y="38.5" font-family="IBM Plex Mono,monospace" font-size="7.5" font-weight="600" '
    'text-anchor="middle" fill="%(i)s">SY</text>'
    '<text x="40" y="47" font-family="IBM Plex Mono,monospace" font-size="7.5" font-weight="600" '
    'text-anchor="middle" fill="%(i)s">MA</text></svg>') % {"p": PAPER, "s": SIGNAL, "i": INK}

CSS = """
body{background:%(i)s !important;color:%(p)s !important;font-family:'IBM Plex Sans',Segoe UI,sans-serif !important}
h1,h2,h3,h4{color:%(p)s !important;font-weight:600;letter-spacing:-0.01em;border:0 !important}
h2{font-size:20px} h3{font-size:15px;font-family:'IBM Plex Mono',Consolas,monospace;letter-spacing:.08em;text-transform:uppercase;color:%(m)s !important}
strong,b{color:%(s)s}
code{font-family:'IBM Plex Mono',Consolas,monospace;color:%(m)s;background:transparent}
table{border-collapse:collapse !important;background:transparent !important}
th{background:%(t)s !important;color:%(m)s !important;font-family:'IBM Plex Mono',Consolas,monospace;font-weight:600;
   font-size:11px;letter-spacing:.08em;text-transform:uppercase;border:0 !important;border-bottom:1px solid %(r)s !important}
td{color:%(p)s !important;border:0 !important;border-bottom:1px solid %(r)s !important;padding:4px 10px !important}
tr,tr:nth-child(odd),tr:nth-child(even),td{background:transparent !important}
tr:nth-child(even) td{background:#1B1B1A !important}
a{color:%(s)s !important}
.syma-head{display:flex;align-items:center;justify-content:space-between;border-bottom:2px solid %(r)s;padding:4px 0 12px;margin-bottom:12px}
.syma-brand{display:flex;align-items:center;gap:12px;font-weight:600;letter-spacing:.22em}
.syma-tag{font-family:'IBM Plex Mono',Consolas,monospace;font-size:12px;letter-spacing:.08em;color:%(m)s}
""" % {"i": INK, "p": PAPER, "s": SIGNAL, "m": MUTED, "t": TRACK, "r": RULE}


def header_html(tool, step):
    return ('<div class="syma-head"><div class="syma-brand">%s<span>SYMA</span></div>'
            '<span class="syma-tag">%s &#183; %s</span></div>') % (LOGO_SVG, tool.upper(), step.upper())


def style(out, step, tool="Element Catalog"):
    """Apply the styling to a pyRevit output window. Never fails the tool."""
    try:
        out.set_title("SYMA %s - %s" % (tool, step))
    except Exception:
        pass
    try:
        out.add_style(CSS)
    except Exception:
        pass
    try:
        out.print_html(FONTS + header_html(tool, step))
    except Exception:
        pass
