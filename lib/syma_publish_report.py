# -*- coding: utf-8 -*-
"""Publish results: a SYMA-styled HTML page plus a popup window that shows it after a run.

write(results, out_dir, library) -> path of Publish_results_<date_time>.html
show(path, out_dir)               -> modal WPF window (Revit's built-in browser engine), buttons:
                                     Open in browser / Open outbox / Close
No JavaScript on the page: the embedded browser blocks scripts in local files.
"""
import io
import os
import datetime

INK, PANEL, PAPER, SIGNAL, MUTED, GREY, RULE = ("#141414", "#1B1B1A", "#F3F3F1", "#FF4A1C",
                                                "#B9B6AE", "#6E6C67", "#3A3936")
# status -> (label, colour, css background, meaning)
STATUS = [
    ("failed", "Failed", SIGNAL,
     "repeating-linear-gradient(45deg,#FF4A1C 0,#FF4A1C 4px,#141414 4px,#141414 7px)",
     "Revit could not open or export the family."),
    ("refused", "Refused by the page", SIGNAL, SIGNAL,
     "Package over 256 KB even at Coarse detail - the catalog page will not accept it."),
    ("check", "Published - check", "#FFB199", "#FFB199",
     "Under 60 triangles - may show as a plain box. The log has the element breakdown."),
    ("published", "Published", PAPER, PAPER, "New or changed - package written."),
    ("unchanged", "Unchanged", MUTED, MUTED, "Same content as last time - nothing written."),
    ("skipped", "Skipped", GREY, GREY, "No 3D or 2D geometry: tags, title blocks, symbols."),
]
LIMIT_KB = 256
SIZE_BUCKETS = [(2, "0-2 KB"), (10, "3-10 KB"), (50, "11-50 KB"), (100, "51-100 KB"),
                (LIMIT_KB, "101-256 KB"), (10 ** 9, "over 256 KB")]


def _e(t):
    return (u"%s" % t).replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")


def _logo():
    sq = u'<rect x="%d" y="%d" width="23" height="23" fill="none" stroke="#F3F3F1" stroke-width="2"/>'
    return (u'<svg width="52" height="52" viewBox="0 0 52 52">' + sq % (1, 1) + sq % (28, 1) + sq % (1, 28) +
            u'<rect x="28" y="28" width="23" height="23" fill="#FF4A1C"/>'
            u'<text x="39.5" y="38" font-size="7" font-weight="700" text-anchor="middle" fill="#141414">SY</text>'
            u'<text x="39.5" y="46" font-size="7" font-weight="700" text-anchor="middle" fill="#141414">MA</text>'
            u'</svg>')


def _table(rows, with_bar):
    out = [u'<table class="t"><tr><th>Family</th><th class="r">Size</th><th>Detail</th><th>Reason</th></tr>']
    for r in sorted(rows, key=lambda x: (-(x["kb"] or 0), x["name"].lower())):
        kb = r["kb"]
        size = u"" if kb is None else u"%d KB" % kb
        if with_bar and kb:
            w = min(100, int(100.0 * kb / max(kb, LIMIT_KB)))
            lim = int(100.0 * LIMIT_KB / max(kb, LIMIT_KB))
            size += (u'<div class="kb"><div class="kbf" style="width:%d%%"></div>'
                     u'<div class="lim" style="left:%d%%"></div></div>' % (w, lim))
        out.append(u'<tr><td class="n">%s</td><td class="r">%s</td><td>%s</td><td class="m">%s</td></tr>'
                   % (_e(r["name"]), size, _e(r["detail"] or ("fine" if kb is not None else "")), _e(r["note"])))
    out.append(u"</table>")
    return u"".join(out)


def _chips(rows):
    return u"".join(u'<span class="chip">%s</span>' % _e(r["name"])
                    for r in sorted(rows, key=lambda x: x["name"].lower()))


def build(results, library):
    by = dict((s[0], [r for r in results if r["status"] == s[0]]) for s in STATUS)
    total = len(results) or 1
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    ok = len(by["published"]) + len(by["unchanged"]) + len(by["check"])
    bad = len(by["refused"]) + len(by["failed"])

    h = [u'<!DOCTYPE html><html><head><meta charset="utf-8">'
         u'<meta http-equiv="X-UA-Compatible" content="IE=edge"><title>SYMA - Publish results</title><style>'
         u'body{background:%s;color:%s;font-family:"IBM Plex Sans","Segoe UI",Arial,sans-serif;margin:0;padding:28px 34px;font-size:13px}'
         u'.mono,.m,.chip,th{font-family:"IBM Plex Mono",Consolas,monospace}'
         u'.hd td{vertical-align:middle;padding-right:14px}.wm b{font-size:22px;letter-spacing:3px}'
         u'.wm small{display:block;color:%s;letter-spacing:2px;font-size:11px}'
         u'.verdict{font-size:20px;margin:22px 0 6px}.sub{color:%s}'
         u'.tiles{margin:18px 0;border-collapse:separate;border-spacing:8px 0;margin-left:-8px}'
         u'.tile{background:%s;border-top:4px solid;padding:10px 16px;min-width:110px}'
         u'.tile .v{font-size:30px;font-weight:600}.tile .l{color:%s;font-size:11px;letter-spacing:1px;text-transform:uppercase}'
         u'.bar{height:22px;border:1px solid %s;margin:6px 0 4px;overflow:hidden}.bar div{float:left;height:22px}'
         u'.legend span{margin-right:16px;color:%s}.sw{display:inline-block;width:10px;height:10px;margin-right:5px;vertical-align:middle}'
         u'h2{font-size:12px;letter-spacing:2px;text-transform:uppercase;border-bottom:1px solid %s;padding-bottom:6px;margin:30px 0 8px;font-weight:600}'
         u'h2 em{font-style:normal;color:%s;margin-left:8px}.why{color:%s;margin:0 0 8px}'
         u'.t{border-collapse:collapse;width:100%%}.t th{text-align:left;color:%s;font-weight:400;font-size:11px;padding:4px 8px;border-bottom:1px solid %s}'
         u'.t td{padding:5px 8px;border-bottom:1px solid #242423;vertical-align:top}.r{text-align:right;white-space:nowrap}'
         u'.n{font-weight:600}.m{color:%s;font-size:12px}'
         u'.kb{position:relative;width:120px;height:5px;background:%s;margin-top:4px;margin-left:auto}'
         u'.kbf{height:5px;background:%s}.lim{position:absolute;top:-3px;width:2px;height:11px;background:%s}'
         u'.hist td{padding:3px 8px 3px 0}.hb{height:12px;background:%s}'
         u'.chip{display:inline-block;border:1px solid %s;padding:2px 7px;margin:0 5px 5px 0;font-size:11px;color:%s}'
         u'.foot{margin-top:34px;color:%s;font-size:11px}</style></head><body>'
         % (INK, PAPER, MUTED, MUTED, PANEL, MUTED, RULE, MUTED, RULE, MUTED, MUTED, MUTED, RULE, MUTED,
            "#2E2D2B", SIGNAL, PAPER, PAPER, RULE, MUTED, GREY)]

    h.append(u'<table class="hd"><tr><td>%s</td><td class="wm"><b>SYMA</b><small>ELEMENT CATALOG &middot; '
             u'PUBLISH RESULTS</small></td></tr></table>' % _logo())
    if bad:
        verdict = u'<span style="color:%s">%d of %d families need action</span>' % (SIGNAL, bad, len(results))
    else:
        verdict = u"All %d families went through" % len(results)
    h.append(u'<div class="verdict">%s</div><div class="sub mono">%s &nbsp;&middot;&nbsp; %s</div>'
             % (verdict, now, _e(library or "")))

    h.append(u'<table class="tiles"><tr>')
    for key, label, col, bg, _ in STATUS:
        h.append(u'<td class="tile" style="border-color:%s"><div class="v">%d</div><div class="l">%s</div></td>'
                 % (col, len(by[key]), _e(label)))
    h.append(u'</tr></table>')

    h.append(u'<div class="bar">')
    for key, label, col, bg, _ in STATUS:
        if by[key]:
            h.append(u'<div style="width:%.3f%%;background:%s" title="%s: %d"></div>'
                     % (100.0 * len(by[key]) / total, bg, _e(label), len(by[key])))
    h.append(u'</div><div class="legend">')
    for key, label, col, bg, _ in STATUS:
        h.append(u'<span><i class="sw" style="background:%s"></i>%s %d%%</span>'
                 % (bg, _e(label), int(round(100.0 * len(by[key]) / total))))
    h.append(u'</div><div class="sub" style="margin-top:6px">In the catalog after upload: <b style="color:%s">%d</b>'
             u' &nbsp;&middot;&nbsp; not in the catalog: <b style="color:%s">%d</b> refused or failed, %d skipped</div>'
             % (PAPER, ok, SIGNAL, bad, len(by["skipped"])))

    sized = [r["kb"] for r in results if r["kb"] is not None]
    if sized:
        counts, lo = [], -1
        for hi, label in SIZE_BUCKETS:
            counts.append((label, len([k for k in sized if lo < k <= hi]), hi > LIMIT_KB))
            lo = hi
        top = max(c for _, c, _ in counts) or 1
        h.append(u'<h2>Package sizes<em>%d packages</em></h2><table class="hist">' % len(sized))
        for label, c, over in counts:
            h.append(u'<tr><td class="mono" style="color:%s;width:90px">%s</td><td style="width:420px">'
                     u'<div class="hb" style="width:%d%%;background:%s"></div></td><td class="mono">%d</td></tr>'
                     % (MUTED, label, max(1 if c else 0, int(100.0 * c / top)), SIGNAL if over else PAPER, c))
        h.append(u'</table>')

    for key, label, col, bg, why in STATUS:
        rows = by[key]
        if not rows:
            continue
        h.append(u'<h2 style="border-color:%s">%s<em>%d</em></h2><p class="why">%s</p>'
                 % (col if key in ("failed", "refused", "check") else RULE, _e(label), len(rows), _e(why)))
        if key in ("failed", "refused", "check"):
            h.append(_table(rows, key == "refused"))
        else:
            h.append(_chips(rows))

    h.append(u'<div class="foot mono">Packages are written next to each .rfa (and the outbox). '
             u'Refused packages stay on disk but the catalog page will not store them.</div></body></html>')
    return u"".join(h)


def write(results, out_dir, library=None):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    path = os.path.join(out_dir, "Publish_results_%s.html" % stamp)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(build(results, library))
    return path


def show(path, out_dir=None):
    import clr
    clr.AddReference("PresentationFramework")
    clr.AddReference("PresentationCore")
    clr.AddReference("WindowsBase")
    from System import Uri
    from System.Windows import Window, WindowStartupLocation, Thickness, HorizontalAlignment
    from System.Windows.Controls import WebBrowser, DockPanel, StackPanel, Button, Dock, Orientation
    from System.Windows.Media import SolidColorBrush, ColorConverter

    def brush(hex_):
        return SolidColorBrush(ColorConverter.ConvertFromString(hex_))

    win = Window()
    win.Title = "SYMA Element Catalog - Publish results"
    win.Width, win.Height = 1000, 760
    win.WindowStartupLocation = WindowStartupLocation.CenterScreen
    win.Background = brush(INK)

    dock = DockPanel()
    bar = StackPanel()
    bar.Orientation = Orientation.Horizontal
    bar.HorizontalAlignment = HorizontalAlignment.Right
    bar.Margin = Thickness(10)
    DockPanel.SetDock(bar, Dock.Bottom)

    def button(text, handler, accent=False):
        b = Button()
        b.Content = text
        b.Padding = Thickness(16, 6, 16, 6)
        b.Margin = Thickness(8, 0, 0, 0)
        b.Background = brush(SIGNAL if accent else PANEL)
        b.Foreground = brush(INK if accent else PAPER)
        b.BorderBrush = brush(RULE)
        b.Click += handler
        bar.Children.Add(b)

    def _open(_s, _a):
        os.startfile(path)

    def _outbox(_s, _a):
        if out_dir and os.path.isdir(out_dir):
            os.startfile(out_dir)

    def _close(_s, _a):
        win.Close()

    button("Open in browser", _open)
    button("Open outbox", _outbox)
    button("Close", _close, accent=True)
    dock.Children.Add(bar)

    web = WebBrowser()
    dock.Children.Add(web)
    win.Content = dock
    web.Navigate(Uri(path))
    win.ShowDialog()
