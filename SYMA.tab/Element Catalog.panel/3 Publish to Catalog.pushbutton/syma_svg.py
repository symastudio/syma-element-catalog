# -*- coding: utf-8 -*-
"""
syma_svg.py  -  2D drawing writer for the SYMA Element Catalog.

Pure Python (IronPython 2.7 and CPython 3). Collects lines, filled regions and
text in millimetres (Revit X right, Y up) and writes one self-contained SVG.
Used by "Publish to Catalog" for detail items, tags, generic
annotations and profiles, and by the sample generator.
"""

# Revit pen number -> on-screen stroke width in px (lines keep their weight at any zoom)
PEN_PX = {1: 0.6, 2: 0.8, 3: 1.0, 4: 1.3, 5: 1.6, 6: 2.0, 7: 2.5, 8: 3.0,
          9: 3.6, 10: 4.2, 11: 5.0, 12: 6.0, 13: 7.0, 14: 8.0, 15: 9.0, 16: 10.0}


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, c))) for c in rgb)


def _esc(s):
    return (u"%s" % s).replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")


class Drawing(object):
    def __init__(self):
        self.items = []          # (kind, data)
        self.xs, self.ys = [], []

    def _pts(self, pts):
        for x, y in pts:
            self.xs.append(x)
            self.ys.append(y)

    def line(self, pts, pen=1, rgb=(0, 0, 0), dash=None):
        """pts: [(x, y), ...] in mm. dash: e.g. '6 3' (px) or None."""
        if len(pts) < 2:
            return
        self._pts(pts)
        self.items.append(("line", (pts, pen, rgb, dash)))

    def region(self, loops, rgb=(0, 0, 0), opacity=1.0, hatch=False, pen=0, edge_rgb=(0, 0, 0)):
        """loops: list of closed point lists (outer + holes), evenodd fill."""
        loops = [l for l in loops if len(l) >= 3]
        if not loops:
            return
        for l in loops:
            self._pts(l)
        self.items.append(("region", (loops, rgb, opacity, hatch, pen, edge_rgb)))

    def circle(self, cx, cy, r, pen=1, rgb=(0, 0, 0), fill=None):
        self._pts([(cx - r, cy - r), (cx + r, cy + r)])
        self.items.append(("circle", (cx, cy, r, pen, rgb, fill)))

    def text(self, x, y, s, size=2.5, rgb=(0, 0, 0), anchor="start", bold=False):
        """x, y = baseline start in mm; size = text height in mm."""
        if not s:
            return
        w = size * 0.6 * len(s)
        x0 = x - (w / 2 if anchor == "middle" else w if anchor == "end" else 0)
        self._pts([(x0, y), (x0 + w, y + size)])
        self.items.append(("text", (x, y, s, size, rgb, anchor, bold)))

    def is_empty(self):
        return not self.items

    def bbox(self):
        if not self.xs:
            return (0, 0, 1, 1)
        return (min(self.xs), min(self.ys), max(self.xs), max(self.ys))

    def to_svg(self, pad_ratio=0.08):
        x0, y0, x1, y1 = self.bbox()
        w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
        pad = max(w, h) * pad_ratio
        vb = (x0 - pad, -(y1 + pad), w + 2 * pad, h + 2 * pad)
        out = [u'<svg xmlns="http://www.w3.org/2000/svg" viewBox="%.3f %.3f %.3f %.3f" '
               u'width="%.3fmm" height="%.3fmm" font-family="Arial, Helvetica, sans-serif">'
               % (vb + (vb[2], vb[3]))]
        out.append(u'<defs><pattern id="h" width="4" height="4" patternUnits="userSpaceOnUse" '
                   u'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="4" '
                   u'stroke="#555" stroke-width="0.5" vector-effect="non-scaling-stroke"/></pattern></defs>')
        f = lambda p: u"%.3f,%.3f" % (p[0], -p[1])
        for kind, d in self.items:
            if kind == "region":
                loops, rgb, op, hatch, pen, erg = d
                path = u" ".join(u"M" + u" L".join(f(p) for p in l) + u" Z" for l in loops)
                fill = u"url(#h)" if hatch else _hex(rgb)
                stroke = (u' stroke="%s" stroke-width="%.2f" vector-effect="non-scaling-stroke"'
                          % (_hex(erg), PEN_PX.get(pen, 1.0))) if pen else u""
                out.append(u'<path d="%s" fill="%s" fill-opacity="%.2f" fill-rule="evenodd"%s/>'
                           % (path, fill, op, stroke))
        for kind, d in self.items:
            if kind == "line":
                pts, pen, rgb, dash = d
                da = u' stroke-dasharray="%s"' % dash if dash else u""
                out.append(u'<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f" '
                           u'stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"%s/>'
                           % (u" ".join(f(p) for p in pts), _hex(rgb), PEN_PX.get(pen, 1.0), da))
            elif kind == "circle":
                cx, cy, r, pen, rgb, fill = d
                out.append(u'<circle cx="%.3f" cy="%.3f" r="%.3f" fill="%s" stroke="%s" stroke-width="%.2f" '
                           u'vector-effect="non-scaling-stroke"/>'
                           % (cx, -cy, r, _hex(fill) if fill else u"none", _hex(rgb), PEN_PX.get(pen, 1.0)))
            elif kind == "text":
                x, y, s, size, rgb, anchor, bold = d
                out.append(u'<text x="%.3f" y="%.3f" font-size="%.3f" fill="%s" text-anchor="%s"%s>%s</text>'
                           % (x, -y, size, _hex(rgb), anchor,
                              u' font-weight="bold"' if bold else u"", _esc(s)))
        out.append(u"</svg>")
        return u"".join(out), (round(w, 1), round(h, 1))
