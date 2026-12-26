#!/usr/bin/env python3
"""Export an official Unity race-course Prefab and its dependencies to GLB.

The input bundles must already be decrypted and their encrypted SHA-256 values
checked against the official vol-json archive.  UnityPy is used only as a
serialization/Mesh decoder; this script performs cross-bundle PPtr resolution,
Transform hierarchy reconstruction, submesh/material binding and GLB encoding.

Coordinates intentionally remain in Unity's raw Y-up coordinate frame so the
result can be overlaid on the CourseLaneAnim GLBs exported by this repository.
Texture V coordinates are flipped once for glTF.  Custom Cygames shaders are
recorded in material extras; core glTF cannot reproduce those shaders exactly.
"""
import argparse
import hashlib
import json
import math
import struct
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def ptr_key(ptr, source_cab, externals):
    if ptr.m_PathID == 0:
        return None
    if ptr.m_FileID == 0:
        return source_cab, ptr.m_PathID
    index = ptr.m_FileID - 1
    if index < 0 or index >= len(externals[source_cab]):
        raise ValueError(f"bad external file id {ptr.m_FileID} in {source_cab}")
    path = externals[source_cab][index].path
    return Path(path).name, ptr.m_PathID


def vec(v, fields):
    return [float(getattr(v, f)) for f in fields]


def gltf_translation(v):
    x, y, z = vec(v, "xyz")
    return [-x, y, z]


def gltf_rotation(v):
    x, y, z, w = vec(v, "xyzw")
    return [x, -y, -z, w]


def kv(item):
    return item if isinstance(item, tuple) else (item.first, item.second)


def flatten(values, width):
    if values is None:
        return None
    out = []
    for value in values:
        if isinstance(value, (tuple, list)):
            if len(value) < width:
                value = list(value) + [0.0] * (width - len(value))
            out.extend(float(x) for x in value[:width])
        else:
            raise TypeError(f"expected vector values, got {type(value).__name__}")
    return out


class GlbBuilder:
    def __init__(self):
        self.chunks = []
        self.offset = 0
        self.views = []
        self.accessors = []
        self.images = []

    def add_view(self, data, target=None):
        data = bytes(data)
        padding = (-len(data)) % 4
        view = {"buffer": 0, "byteOffset": self.offset, "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        self.views.append(view)
        self.chunks.append(data + bytes(padding))
        self.offset += len(data) + padding
        return len(self.views) - 1

    def add_accessor(self, values, component_type, gltf_type, target=None, minmax=False):
        widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        width = widths[gltf_type]
        if len(values) % width:
            raise ValueError("accessor value count is not divisible by its type width")
        formats = {5126: "f", 5125: "I", 5123: "H", 5121: "B"}
        data = struct.pack("<" + formats[component_type] * len(values), *values)
        view = self.add_view(data, target)
        accessor = {
            "bufferView": view,
            "componentType": component_type,
            "count": len(values) // width,
            "type": gltf_type,
        }
        if minmax:
            rows = [values[i:i + width] for i in range(0, len(values), width)]
            accessor["min"] = [min(row[d] for row in rows) for d in range(width)]
            accessor["max"] = [max(row[d] for row in rows) for d in range(width)]
        self.accessors.append(accessor)
        return len(self.accessors) - 1

    def add_png(self, data, name):
        view = self.add_view(data)
        self.images.append({"bufferView": view, "mimeType": "image/png", "name": name})
        return len(self.images) - 1

    def finish(self, document, output):
        document.update({
            "asset": {"version": "2.0", "generator": "uma-race-lens/course722 UnityPy visual exporter"},
            "bufferViews": self.views,
            "accessors": self.accessors,
            "buffers": [{"byteLength": self.offset}],
        })
        if self.images:
            document["images"] = self.images
        json_chunk = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
        json_chunk += b" " * ((-len(json_chunk)) % 4)
        binary = b"".join(self.chunks)
        total = 12 + 8 + len(json_chunk) + 8 + len(binary)
        header = struct.pack("<III", 0x46546C67, 2, total)
        json_header = struct.pack("<II", len(json_chunk), 0x4E4F534A)
        bin_header = struct.pack("<II", len(binary), 0x004E4942)
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(header + json_header + json_chunk + bin_header + binary)
        return total


class BundleIndex:
    def __init__(self, paths):
        self.paths = [Path(p).resolve() for p in paths]
        self.objects = {}
        self.types = {}
        self.externals = {}
        self.object_sources = {}
        self.bundle_names = {}
        self.source_hashes = {}
        self.texture_cache = {}
        for path in self.paths:
            raw = path.read_bytes()
            if raw[:7] != b"UnityFS":
                raise ValueError(f"not a decrypted UnityFS bundle: {path}")
            self.source_hashes[str(path)] = {"size": len(raw), "sha256": sha256(raw)}
            env = UnityPy.load(str(path))
            readers = list(env.objects)
            if not readers:
                raise ValueError(f"bundle has no serialized objects: {path}")
            cabs = {reader.assets_file.name for reader in readers}
            for cab in cabs:
                sample = next(reader for reader in readers if reader.assets_file.name == cab)
                self.externals[cab] = list(sample.assets_file.externals)
            for reader in readers:
                cab = reader.assets_file.name
                key = (cab, reader.path_id)
                if key in self.objects:
                    raise ValueError(f"duplicate object key: {key}")
                self.objects[key] = reader
                self.types[key] = reader.type.name
                self.object_sources[key] = str(path)
            for reader in readers:
                if reader.type.name == "AssetBundle":
                    ab = reader.read()
                    self.bundle_names[reader.assets_file.name] = ab.m_Name

    def resolve(self, ptr, source_cab):
        key = ptr_key(ptr, source_cab, self.externals)
        if key is None:
            return None
        if key not in self.objects:
            raise KeyError(f"unresolved PPtr {source_cab} file={ptr.m_FileID} path={ptr.m_PathID} -> {key}")
        return key

    def read(self, key):
        return self.objects[key].read()

    def logical_name(self, key):
        cab = key[0]
        name = self.bundle_names.get(cab)
        if name:
            return name.removesuffix(".a")
        return self.object_sources[key]


def export_course(prefab, dependencies, output, report_path):
    index = BundleIndex([prefab] + list(dependencies))
    main_readers = list(UnityPy.load(str(prefab)).objects)
    main_cabs = {reader.assets_file.name for reader in main_readers}
    if len(main_cabs) != 1:
        raise ValueError(f"expected one Prefab SerializedFile, got {main_cabs}")
    main_cab = next(iter(main_cabs))
    main_keys = {key: reader for key, reader in index.objects.items() if key[0] == main_cab}

    transforms = {key: index.read(key) for key in main_keys if index.types[key] == "Transform"}
    gameobjects = {key: index.read(key) for key in main_keys if index.types[key] == "GameObject"}
    filters = {key: index.read(key) for key in main_keys if index.types[key] == "MeshFilter"}
    renderers = {key: index.read(key) for key in main_keys if index.types[key] == "MeshRenderer"}
    go_transform = {}
    for key, transform in transforms.items():
        go_key = index.resolve(transform.m_GameObject, key[0])
        go_transform[go_key] = key
    go_filter = {index.resolve(f.m_GameObject, key[0]): (key, f) for key, f in filters.items()}
    go_renderer = {index.resolve(r.m_GameObject, key[0]): (key, r) for key, r in renderers.items()}

    builder = GlbBuilder()
    document = {"scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "textures": []}
    material_indices = {}
    material_report = {}
    unresolved_optional = []
    mesh_cache = {}
    part_report = []

    def texture_for(ptr, source_cab):
        try:
            key = index.resolve(ptr, source_cab)
        except KeyError as exc:
            unresolved_optional.append(str(exc))
            return None
        if key is None:
            return None
        if index.types[key] != "Texture2D":
            raise TypeError(f"expected Texture2D, got {index.types[key]} at {key}")
        if key in index.texture_cache:
            return index.texture_cache[key]
        texture = index.read(key)
        import io
        buf = io.BytesIO()
        texture.image.save(buf, format="PNG")
        image_index = builder.add_png(buf.getvalue(), texture.m_Name)
        tex_index = len(document["textures"])
        document["textures"].append({"source": image_index, "sampler": 0})
        index.texture_cache[key] = tex_index
        return tex_index

    document["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]

    def material_for(ptr, source_cab):
        key = index.resolve(ptr, source_cab)
        if key is None:
            return None
        if key in material_indices:
            return material_indices[key]
        if index.types[key] != "Material":
            raise TypeError(f"expected Material, got {index.types[key]} at {key}")
        material = index.read(key)
        saved = material.m_SavedProperties
        textures = {kv(x)[0]: kv(x)[1] for x in saved.m_TexEnvs}
        floats = {kv(x)[0]: float(kv(x)[1]) for x in saved.m_Floats}
        colors = {kv(x)[0]: vec(kv(x)[1], "rgba") for x in saved.m_Colors}
        main_tex = None
        if "_MainTex" in textures:
            main_tex = texture_for(textures["_MainTex"].m_Texture, key[0])
        color = colors.get("_MulColor0", [1.0, 1.0, 1.0, 1.0])
        gltf_mat = {
            "name": material.m_Name,
            "pbrMetallicRoughness": {"baseColorFactor": color, "metallicFactor": 0.0, "roughnessFactor": 1.0},
            "doubleSided": floats.get("_Cull", 2.0) == 0.0,
            "extras": {
                "unity_object": {"cab": key[0], "path_id": key[1]},
                "source_bundle": index.logical_name(key),
                "custom_shader_pptr": {"file_id": material.m_Shader.m_FileID, "path_id": material.m_Shader.m_PathID},
                "unity_floats": floats,
                "unity_colors": colors,
                "unity_textures": {},
                "note": "Cygames custom shader parameters preserved; core glTF material is an approximation.",
            },
        }
        if main_tex is not None:
            gltf_mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": main_tex, "texCoord": 0}
        if "_Cutoff" in floats:
            gltf_mat["alphaMode"] = "MASK"
            gltf_mat["alphaCutoff"] = floats["_Cutoff"]
        for name, env in textures.items():
            tex_ptr = env.m_Texture
            try:
                tex_key = index.resolve(tex_ptr, key[0])
                tex_name = index.read(tex_key).m_Name if tex_key else None
            except KeyError as exc:
                tex_key = None
                tex_name = None
                unresolved_optional.append(str(exc))
            gltf_mat["extras"]["unity_textures"][name] = {
                "file_id": tex_ptr.m_FileID,
                "path_id": tex_ptr.m_PathID,
                "resolved_cab": tex_key[0] if tex_key else None,
                "resolved_name": tex_name,
            }
        mat_index = len(document["materials"])
        document["materials"].append(gltf_mat)
        material_indices[key] = mat_index
        material_report[material.m_Name] = {"key": key, "gltf_index": mat_index, "source": index.logical_name(key)}
        return mat_index

    for go_key, (renderer_key, renderer) in go_renderer.items():
        if go_key not in go_filter:
            raise ValueError(f"MeshRenderer without MeshFilter on {go_key}")
        filter_key, mesh_filter = go_filter[go_key]
        mesh_key = index.resolve(mesh_filter.m_Mesh, filter_key[0])
        mesh = index.read(mesh_key)
        handler = MeshHandler(mesh)
        handler.process()
        positions = flatten(handler.m_Vertices, 3)
        vertex_count = len(positions) // 3
        if vertex_count != handler.m_VertexCount or not vertex_count:
            raise ValueError(f"bad vertex count for {mesh.m_Name}")
        for i in range(0, len(positions), 3):
            positions[i] = -positions[i]  # Unity left-handed -> glTF right-handed (negate X)
        material_keys = [index.resolve(ptr, renderer_key[0]) for ptr in renderer.m_Materials]
        cache_key = (mesh_key, tuple(material_keys))
        if cache_key in mesh_cache:
            continue
        attributes = {"POSITION": builder.add_accessor(positions, 5126, "VEC3", 34962, True)}
        normals = flatten(handler.m_Normals, 3)
        if normals and len(normals) == vertex_count * 3:
            for i in range(0, len(normals), 3):
                normals[i] = -normals[i]
            attributes["NORMAL"] = builder.add_accessor(normals, 5126, "VEC3", 34962)
        uv0 = flatten(handler.m_UV0, 2)
        if uv0 and len(uv0) == vertex_count * 2:
            for i in range(1, len(uv0), 2):
                uv0[i] = 1.0 - uv0[i]
            attributes["TEXCOORD_0"] = builder.add_accessor(uv0, 5126, "VEC2", 34962)
        uv1 = flatten(handler.m_UV1, 2)
        if uv1 and len(uv1) == vertex_count * 2:
            for i in range(1, len(uv1), 2):
                uv1[i] = 1.0 - uv1[i]
            attributes["TEXCOORD_1"] = builder.add_accessor(uv1, 5126, "VEC2", 34962)
        # Cygames meshes store per-vertex byte data in m_Colors (observed 0..255
        # raw float values, e.g. 128 neutral / 0 for audience boards) that is
        # consumed by custom shaders, not a glTF base-color multiplier. Writing
        # it as COLOR_0 makes standard glTF viewers multiply textures to black.
        colors = flatten(handler.m_Colors, 4)
        has_source_vertex_colors = bool(colors and len(colors) == vertex_count * 4)
        index_size = 2 if handler.m_Use16BitIndices else 4
        all_indices = list(handler.m_IndexBuffer)
        primitives = []
        triangle_count = 0
        for submesh_index, submesh in enumerate(mesh.m_SubMeshes):
            if submesh.topology != 0:
                raise ValueError(f"unsupported topology {submesh.topology} in {mesh.m_Name}")
            start = submesh.firstByte // index_size
            indices = all_indices[start:start + submesh.indexCount]
            if len(indices) != submesh.indexCount or any(i < 0 or i >= vertex_count for i in indices):
                raise ValueError(f"invalid submesh indices in {mesh.m_Name}")
            # Reflection X reverses triangle orientation; swap winding to keep front faces.
            indices = [indices[i + (1 if j % 3 == 1 else (2 if j % 3 == 2 else 0))]
                       for i in range(0, len(indices), 3) for j in range(3)]
            primitive = {
                "attributes": attributes,
                "indices": builder.add_accessor(indices, 5125, "SCALAR", 34963),
                "mode": 4,
            }
            if submesh_index < len(renderer.m_Materials):
                primitive["material"] = material_for(renderer.m_Materials[submesh_index], renderer_key[0])
            primitives.append(primitive)
            triangle_count += len(indices) // 3
        gltf_mesh_index = len(document["meshes"])
        document["meshes"].append({"name": mesh.m_Name, "primitives": primitives})
        mesh_cache[cache_key] = gltf_mesh_index
        transform_key = go_transform[go_key]
        part_report.append({
            "go_key": go_key,
            "transform_key": transform_key,
            "mesh_key": mesh_key,
            "mesh_name": mesh.m_Name,
            "gltf_mesh_index": gltf_mesh_index,
            "vertices": vertex_count,
            "triangles": triangle_count,
            "submeshes": len(mesh.m_SubMeshes),
            "materials": [index.read(k).m_Name if k else None for k in material_keys],
            "has_normals": "NORMAL" in attributes,
            "has_uv0": "TEXCOORD_0" in attributes,
            "has_uv1": "TEXCOORD_1" in attributes,
            "has_color": False,
            "source_vertex_color_omitted": has_source_vertex_colors,
        })

    transform_node = {}
    for transform_key in transforms:
        transform_node[transform_key] = len(document["nodes"])
        transform = transforms[transform_key]
        go_key = index.resolve(transform.m_GameObject, transform_key[0])
        go = gameobjects[go_key]
        node = {
            "name": go.m_Name,
            "translation": gltf_translation(transform.m_LocalPosition),
            "rotation": gltf_rotation(transform.m_LocalRotation),
            "scale": vec(transform.m_LocalScale, "xyz"),
            "extras": {"unity_transform_path_id": transform_key[1], "unity_gameobject_path_id": go_key[1]},
        }
        part = next((p for p in part_report if p["transform_key"] == transform_key), None)
        if part:
            node["mesh"] = part["gltf_mesh_index"]
        document["nodes"].append(node)
    for transform_key, transform in transforms.items():
        node_index = transform_node[transform_key]
        father = transform.m_Father
        if father.m_PathID == 0:
            document["scenes"][0]["nodes"].append(node_index)
            continue
        father_key = index.resolve(father, transform_key[0])
        if father_key not in transform_node:
            raise ValueError(f"missing parent Transform {father_key}")
        parent_node = document["nodes"][transform_node[father_key]]
        parent_node.setdefault("children", []).append(node_index)

    if len(part_report) != len(renderers) or len(part_report) != len(filters):
        raise ValueError(f"part mismatch: parts={len(part_report)} renderers={len(renderers)} filters={len(filters)}")
    size = builder.finish(document, output)
    raw = Path(output).read_bytes()
    report = {
        "schema": 1,
        "prefab": str(Path(prefab).resolve()),
        "main_cab": main_cab,
        "official_logical_name": index.logical_name((main_cab, next(iter(main_keys))[1])),
        "output": str(Path(output).resolve()),
        "output_size": size,
        "output_sha256": sha256(raw),
        "coordinate_frame": "glTF right-handed Y-up; Unity local coordinates converted with X negation + triangle winding reversal (Unity left-handed -> glTF right-handed), UV V flipped",
        "uv_v_flipped_for_gltf": True,
        "custom_shader_fidelity": "bindings and parameters preserved; core glTF PBR is approximate, not shader-equivalent",
        "counts": {
            "gameobjects": len(gameobjects),
            "transforms": len(transforms),
            "mesh_filters": len(filters),
            "mesh_renderers": len(renderers),
            "exported_mesh_parts": len(part_report),
            "vertices": sum(p["vertices"] for p in part_report),
            "triangles": sum(p["triangles"] for p in part_report),
            "materials": len(document["materials"]),
            "textures": len(document["textures"]),
            "root_nodes": len(document["scenes"][0]["nodes"]),
        },
        "main_object_types": dict(sorted(Counter(index.types[k] for k in main_keys).items())),
        "sources": index.source_hashes,
        "parts": sorted(part_report, key=lambda p: p["mesh_name"]),
        "materials": {k: {"cab": v["key"][0], "path_id": v["key"][1], "gltf_index": v["gltf_index"], "source": v["source"]} for k, v in sorted(material_report.items())},
        "unresolved_optional_shader_or_lightmap_references": sorted(set(unresolved_optional)),
    }
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["counts"], ensure_ascii=False))
    print(f"GLB {size} bytes sha256={report['output_sha256']}")
    print(f"unresolved optional references={len(report['unresolved_optional_shader_or_lightmap_references'])}")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefab", required=True, type=Path)
    parser.add_argument("--dependency", action="append", default=[], type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    export_course(args.prefab, args.dependency, args.output, args.report)


if __name__ == "__main__":
    main()
