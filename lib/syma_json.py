# -*- coding: utf-8 -*-
"""ASCII-safe JSON writer for IronPython 2.7.

IronPython's json module crashes on accented text (a, e, o with accents: UnicodeDecodeError inside
encode_basestring_ascii) and json.dump then leaves a half-written file behind. This writer escapes
every non-ASCII character as \\uXXXX itself, so the output is plain ASCII that any JSON reader
(browser, Python, Excel Power Query) reads back as the original text. Reading stays json.load.
"""
import os
import re

_SAFE = re.compile(r'^[ !#-\[\]-~]*$')        # printable ASCII without " and \  (fast path: base64, ids)


def _str(s):
    if _SAFE.match(s):
        return '"' + s + '"'
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == '\\':
            out.append('\\\\')
        elif ch == '\n':
            out.append('\\n')
        elif ch == '\r':
            out.append('\\r')
        elif ch == '\t':
            out.append('\\t')
        elif 0x20 <= o <= 0x7e:
            out.append(ch)
        elif o > 0xffff:
            o -= 0x10000
            out.append('\\u%04x\\u%04x' % (0xd800 + (o >> 10), 0xdc00 + (o & 0x3ff)))
        else:
            out.append('\\u%04x' % o)
    out.append('"')
    return ''.join(out)


def _num(x):
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, float):
        if x != x or x in (float('inf'), float('-inf')):
            return 'null'
        r = repr(x)
        return r[:-1] if r.endswith('L') else r
    return str(int(x))


def _enc(o, indent, level, sort_keys, parts):
    nl = ('\n' + ' ' * (indent * (level + 1))) if indent else ''
    end = ('\n' + ' ' * (indent * level)) if indent else ''
    sep = ': ' if indent else ':'
    if o is None:
        parts.append('null')
    elif isinstance(o, bool) or isinstance(o, (int, float)) or type(o).__name__ == 'long':
        parts.append(_num(o))
    elif isinstance(o, dict):
        if not o:
            parts.append('{}')
            return
        keys = sorted(o.keys()) if sort_keys else list(o.keys())
        parts.append('{')
        for i, k in enumerate(keys):
            if i:
                parts.append(',')
            parts.append(nl)
            parts.append(_str(k if isinstance(k, basestring_) else str(k)))
            parts.append(sep)
            _enc(o[k], indent, level + 1, sort_keys, parts)
        parts.append(end + '}')
    elif isinstance(o, (list, tuple)):
        if not o:
            parts.append('[]')
            return
        parts.append('[')
        for i, v in enumerate(o):
            if i:
                parts.append(',')
            parts.append(nl)
            _enc(v, indent, level + 1, sort_keys, parts)
        parts.append(end + ']')
    elif isinstance(o, basestring_):
        parts.append(_str(o))
    else:
        parts.append(_str(str(o)))


try:
    basestring_ = basestring  # noqa: F821  (IronPython / Python 2)
except NameError:
    basestring_ = str


def dumps(obj, indent=None, sort_keys=False):
    parts = []
    _enc(obj, indent, 0, sort_keys, parts)
    return ''.join(parts)


def write(path, obj, indent=None, sort_keys=False):
    """Write atomically: build the whole text first, write a .tmp file, then swap it in.
    A failure never leaves a half-written file behind."""
    text = dumps(obj, indent, sort_keys)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    if os.path.exists(path):
        os.remove(path)
    os.rename(tmp, path)
