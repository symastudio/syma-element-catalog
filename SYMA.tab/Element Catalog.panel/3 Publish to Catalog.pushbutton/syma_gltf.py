# -*- coding: utf-8 -*-
"""
syma_gltf.py  -  minimal glTF 2.0 writer for the SYMA Element Catalog.

Pure Python, no dependencies. Runs in IronPython 2.7 (pyRevit) and CPython 3.
Produces a single self-contained .gltf (JSON with the binary buffer embedded
as a base64 data URI), which three.js and every common viewer can open.

Coordinates in: metres, Z-up (Revit convention after feet->metre conversion).
Coordinates out: metres, Y-up (glTF convention).
"""
import base64
import json
import struct


class MeshBuilder(object):
    """Collects triangles grouped by material colour."""

    def __init__(self):
        # key: (r, g, b, a) floats 0..1  ->  {"pos": [...], "idx": [...]}
        self.groups = {}

    def _group(self, rgba):
        key = tuple(round(c, 4) for c in rgba)
        if key not in self.groups:
            self.groups[key] = {"pos": [], "idx": [], "seen": {}}
        return self.groups[key]

    def add_triangle(self, a, b, c, rgba=(0.8, 0.8, 0.8, 1.0)):
        """a, b, c: (x, y, z) in metres, Z-up. Vertices are shared (0.1 mm grid), so each corner
        is stored once; degenerate triangles are dropped."""
        g = self._group(rgba)
        tri = []
        for p in (a, b, c):
            # Z-up -> Y-up:  (x, y, z) -> (x, z, -y)
            q = (round(p[0], 4), round(p[2], 4), round(-p[1], 4))
            i = g["seen"].get(q)
            if i is None:
                i = len(g["pos"]) // 3
                g["seen"][q] = i
                g["pos"].extend(q)
            tri.append(i)
        if tri[0] != tri[1] and tri[1] != tri[2] and tri[0] != tri[2]:
            g["idx"].extend(tri)

    def triangles(self):
        return sum(len(g["idx"]) for g in self.groups.values()) // 3

    def add_box(self, x0, y0, z0, x1, y1, z1, rgba=(0.8, 0.8, 0.8, 1.0)):
        """Axis-aligned box from min corner to max corner (metres, Z-up)."""
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                 (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        for q in quads:
            self.add_triangle(v[q[0]], v[q[1]], v[q[2]], rgba)
            self.add_triangle(v[q[0]], v[q[2]], v[q[3]], rgba)

    def add_cylinder(self, cx, cy, z0, z1, r, rgba=(0.8, 0.8, 0.8, 1.0), seg=24):
        import math
        ring0, ring1 = [], []
        for i in range(seg):
            t = 2 * math.pi * i / seg
            ring0.append((cx + r * math.cos(t), cy + r * math.sin(t), z0))
            ring1.append((cx + r * math.cos(t), cy + r * math.sin(t), z1))
        for i in range(seg):
            j = (i + 1) % seg
            self.add_triangle(ring0[i], ring0[j], ring1[j], rgba)
            self.add_triangle(ring0[i], ring1[j], ring1[i], rgba)
            self.add_triangle((cx, cy, z0), ring0[j], ring0[i], rgba)
            self.add_triangle((cx, cy, z1), ring1[i], ring1[j], rgba)

    def is_empty(self):
        return not any(g["idx"] for g in self.groups.values())


def to_gltf(builder, name="family"):
    """Return the glTF document as a Python dict (embed with json.dumps)."""
    buf = bytearray()
    buffer_views, accessors, meshes_prims, materials = [], [], [], []

    for i, (rgba, g) in enumerate(sorted(builder.groups.items())):
        if not g["idx"]:
            continue
        pos, idx = g["pos"], g["idx"]
        xs, ys, zs = pos[0::3], pos[1::3], pos[2::3]

        # positions
        while len(buf) % 4:
            buf.append(0)
        p_off = len(buf)
        buf.extend(struct.pack("<%df" % len(pos), *pos))
        buffer_views.append({"buffer": 0, "byteOffset": p_off,
                             "byteLength": len(pos) * 4, "target": 34962})
        accessors.append({"bufferView": len(buffer_views) - 1, "componentType": 5126,
                          "count": len(pos) // 3, "type": "VEC3",
                          "min": [min(xs), min(ys), min(zs)],
                          "max": [max(xs), max(ys), max(zs)]})
        p_acc = len(accessors) - 1

        # indices
        while len(buf) % 4:
            buf.append(0)
        i_off = len(buf)
        small = len(pos) // 3 < 65536                  # 16-bit indices when they fit: half the size
        buf.extend(struct.pack(("<%dH" if small else "<%dI") % len(idx), *idx))
        buffer_views.append({"buffer": 0, "byteOffset": i_off,
                             "byteLength": len(idx) * (2 if small else 4), "target": 34963})
        accessors.append({"bufferView": len(buffer_views) - 1, "componentType": 5123 if small else 5125,
                          "count": len(idx), "type": "SCALAR"})
        i_acc = len(accessors) - 1

        materials.append({"name": "m%d" % i,
                          "pbrMetallicRoughness": {"baseColorFactor": list(rgba),
                                                   "metallicFactor": 0.0,
                                                   "roughnessFactor": 0.85},
                          "doubleSided": True})
        if rgba[3] < 1.0:
            materials[-1]["alphaMode"] = "BLEND"
        meshes_prims.append({"attributes": {"POSITION": p_acc}, "indices": i_acc,
                             "material": len(materials) - 1})

    data = base64.b64encode(bytes(buf))
    if not isinstance(data, str):
        data = data.decode("ascii")
    return {
        "asset": {"version": "2.0", "generator": "SYMA Element Catalog exporter 0.2"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"name": name, "primitives": meshes_prims}],
        "materials": materials,
        "buffers": [{"byteLength": len(buf),
                     "uri": "data:application/octet-stream;base64," + data}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }


def package(family_meta, builder):
    """Family package = metadata + embedded glTF. This is what the Element Catalog imports."""
    return {"schema": "syma-element-package/1",
            "family": family_meta,
            "model": to_gltf(builder, family_meta.get("name", "family"))}


def write_package(path, family_meta, builder):
    import syma_json                                    # ASCII-safe: IronPython json breaks on accents
    syma_json.write(path, package(family_meta, builder))
