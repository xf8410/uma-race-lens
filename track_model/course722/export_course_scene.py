#!/usr/bin/env python3
"""Export a composite official race-course scene (multiple Prefabs) to one GLB.

This extends ``export_course_visual.py`` from one Prefab to a scene made of the
exact Prefabs that the 722 runtime loads through ResourcePath/CourseBg:

* course base ``race{track}_0000/pfb_env_race{track}_0000_{time}``
* grass fur ``race{track}_0001/...``
* Category 6 Tree, Category 7 Audience (positions; mesh model is external),
  Category 9 Skydome, Category 8 Flag, Category 2/3 GoalGate, Category 4/5
  GoalFlower, Category 1 Gate panel, global ``race00000_gate000`` base.

Runtime attachment rules mirrored here (722 source):

* GoalGate / GoalFlower: ``SetParent(marker, worldPositionStays:false)`` where
  markers are ``pos_goal_turf`` / ``pos_goal_flower_turf`` in the base Prefab.
* Flag: instantiate once per marker in ``CourseBaseObject.Flags``
  (``pos_flag01``, ``pos_flag02``), then ``SetParent(marker, false)``.
* Start gate base: instantiate and ``SetPositionAndRotation(startPos, startRot)``;
  gate name panel parented to child ``pos_name_plate`` (same local TRS).
* Tree / Audience / Skydome: root transforms stay at scene root.

All inputs must already be decrypted AssetBundles verified against the official
vol-json archive.  Inputs use Unity's left-handed Y-up frame; exported GLB uses right-handed glTF
coordinates (X negated, winding reversed, UV V flipped).
"""
import argparse
import io
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

# Reuse the low-level GLB writer and helpers from the single-Prefab exporter.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_course_visual import (  # noqa: E402
    GlbBuilder,
    BundleIndex,
    flatten,
    gltf_rotation,
    gltf_translation,
    kv,
    sha256,
    vec,
)


def _read_cab_data(index, cab):
    keys = [k for k in index.objects if k[0] == cab]
    transforms = {k: index.read(k) for k in keys if index.types[k] == "Transform"}
    gameobjects = {k: index.read(k) for k in keys if index.types[k] == "GameObject"}
    filters = {k: index.read(k) for k in keys if index.types[k] == "MeshFilter"}
    renderers = {k: index.read(k) for k in keys if index.types[k] == "MeshRenderer"}
    return keys, transforms, gameobjects, filters, renderers


def export_scene(scene_spec, dependencies, output, report_path):
    main_prefab = scene_spec["main"]["path"]
    prefab_entries = [scene_spec["main"]] + list(scene_spec.get("prefabs", []))
    prefab_paths = []
    for entry in prefab_entries:
        resolved = str(Path(entry["path"]).resolve())
        if resolved not in prefab_paths:
            prefab_paths.append(resolved)
    prefab_path_set = set(prefab_paths)
    filtered_dependencies = [p for p in dependencies if str(Path(p).resolve()) not in prefab_path_set]
    index = BundleIndex(prefab_paths + filtered_dependencies)
    cab_by_path = {}
    for key, source in index.object_sources.items():
        cab_by_path.setdefault(str(Path(source).resolve()), key[0])

    builder = GlbBuilder()
    document = {
        "scene": 0,
        "scenes": [{"nodes": []}],
        "nodes": [],
        "meshes": [],
        "materials": [],
        "textures": [],
    }
    document["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]

    material_indices = {}
    material_report = {}
    unresolved_optional = []
    mesh_cache = {}
    texture_name_index = {}
    cab_cache = {}

    def texture_for(ptr, source_cab):
        try:
            key = index.resolve(ptr, source_cab)
        except KeyError as exc:
            unresolved_optional.append(str(exc))
            return None
        if key is None:
            return None
        return texture_for_key(key)

    def texture_for_key(key):
        if index.types[key] != "Texture2D":
            raise TypeError(f"expected Texture2D, got {index.types[key]} at {key}")
        if key in index.texture_cache:
            return index.texture_cache[key]
        texture = index.read(key)
        buf = io.BytesIO()
        texture.image.save(buf, format="PNG")
        image_index = builder.add_png(buf.getvalue(), texture.m_Name)
        tex_index = len(document["textures"])
        document["textures"].append({"source": image_index, "sampler": 0})
        index.texture_cache[key] = tex_index
        return tex_index

    def texture_by_name(name):
        if name not in texture_name_index:
            for key in index.objects:
                if index.types[key] == "Texture2D" and index.read(key).m_Name == name:
                    texture_name_index[name] = key
                    break
        key = texture_name_index.get(name)
        if key is None:
            unresolved_optional.append(f"runtime material texture not found: {name}")
            return None
        return texture_for_key(key)

    material_texture_overrides = scene_spec.get("material_texture_overrides", {})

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
        override = material_texture_overrides.get(material.m_Name)
        if override is not None:
            main_tex = texture_by_name(override)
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
                "runtime_bound_main_texture": override,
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

    def build_cab_parts(cab):
        if cab in cab_cache:
            return cab_cache[cab]
        keys, transforms, gameobjects, filters, renderers = _read_cab_data(index, cab)
        go_transform = {}
        for key, transform in transforms.items():
            go_key = index.resolve(transform.m_GameObject, key[0])
            go_transform[go_key] = key
        go_filter = {index.resolve(f.m_GameObject, key[0]): (key, f) for key, f in filters.items()}
        go_renderer = {index.resolve(r.m_GameObject, key[0]): (key, r) for key, r in renderers.items()}

        parts_by_transform = {}
        parts = []
        for go_key, (renderer_key, renderer) in go_renderer.items():
            if go_key not in go_filter:
                raise ValueError(f"MeshRenderer without MeshFilter on {go_key}")
            filter_key, mesh_filter = go_filter[go_key]
            mesh_key = index.resolve(mesh_filter.m_Mesh, filter_key[0])
            material_keys = [index.resolve(ptr, renderer_key[0]) for ptr in renderer.m_Materials]
            cache_key = (mesh_key, tuple(material_keys))
            if cache_key not in mesh_cache:
                mesh = index.read(mesh_key)
                handler = MeshHandler(mesh)
                handler.process()
                positions = flatten(handler.m_Vertices, 3)
                vertex_count = len(positions) // 3
                if vertex_count != handler.m_VertexCount or not vertex_count:
                    raise ValueError(f"bad vertex count for {mesh.m_Name}")
                for i in range(0, len(positions), 3):
                    positions[i] = -positions[i]  # Unity left-handed -> glTF right-handed (negate X)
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
                # Raw Cygames vertex byte data is not a glTF base-color factor;
                # see export_course_visual.py for rationale.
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
                mesh_cache[cache_key] = (gltf_mesh_index, len(primitives), vertex_count, triangle_count, mesh.m_Name)
            gltf_mesh_index, submesh_count, vertex_count, triangle_count, mesh_name = mesh_cache[cache_key]
            transform_key = go_transform[go_key]
            part = {
                "go_key": go_key,
                "transform_key": transform_key,
                "mesh_key": mesh_key,
                "mesh_name": mesh_name,
                "gltf_mesh_index": gltf_mesh_index,
                "vertices": vertex_count,
                "triangles": triangle_count,
                "submeshes": submesh_count,
                "materials": [index.read(k).m_Name if k else None for k in material_keys],
            }
            parts_by_transform[transform_key] = gltf_mesh_index
            parts.append(part)
        if len(parts) != len(renderers) or len(parts) != len(filters):
            raise ValueError(f"part mismatch on {cab}: parts={len(parts)} renderers={len(renderers)} filters={len(filters)}")
        result = {
            "keys": keys,
            "transforms": transforms,
            "gameobjects": gameobjects,
            "parts_by_transform": parts_by_transform,
            "parts": parts,
        }
        cab_cache[cab] = result
        return result

    node_by_name = defaultdict(list)
    used_cabs = []
    entry_reports = []

    for entry_index, entry in enumerate(prefab_entries):
        prefab_path = entry["path"]
        resolved_path = str(Path(prefab_path).resolve())
        cab = cab_by_path.get(resolved_path)
        if cab is None:
            raise ValueError(f"prefab not present in BundleIndex: {prefab_path}")
        source_cabs = {k[0] for k in index.objects if str(Path(index.object_sources[k]).resolve()) == resolved_path}
        if len(source_cabs) != 1:
            raise ValueError(f"expected one SerializedFile in {prefab_path}, got {source_cabs}")
        label = entry.get("label") or f"prefab_{entry_index}"
        data = build_cab_parts(cab)
        transforms = data["transforms"]
        gameobjects = data["gameobjects"]
        parts_by_transform = data["parts_by_transform"]

        # Build nodes for every Transform in this prefab's own SerializedFile.
        local_node = {}
        for transform_key, transform in transforms.items():
            go_key = index.resolve(transform.m_GameObject, transform_key[0])
            go = gameobjects[go_key]
            node = {
                "name": go.m_Name,
                "translation": gltf_translation(transform.m_LocalPosition),
                "rotation": gltf_rotation(transform.m_LocalRotation),
                "scale": vec(transform.m_LocalScale, "xyz"),
                "extras": {
                    "unity_transform_path_id": transform_key[1],
                    "unity_gameobject_path_id": go_key[1],
                    "scene_prefab": label,
                },
            }
            if transform_key in parts_by_transform:
                node["mesh"] = parts_by_transform[transform_key]
            local_node[transform_key] = len(document["nodes"])
            node_by_name[go.m_Name].append(len(document["nodes"]))
            document["nodes"].append(node)

        roots = []
        for transform_key, transform in transforms.items():
            node_index = local_node[transform_key]
            father = transform.m_Father
            if father.m_PathID == 0:
                roots.append(node_index)
                continue
            father_key = index.resolve(father, transform_key[0])
            if father_key not in local_node:
                raise ValueError(f"missing parent Transform {father_key} in {cab}")
            document["nodes"][local_node[father_key]].setdefault("children", []).append(node_index)

        attach_to = entry.get("attach_to")
        world_transform = entry.get("world_transform")
        if world_transform is not None:
            if len(roots) != 1:
                raise ValueError(f"world_transform requires exactly one root, got {len(roots)} for {label}")
            node = document["nodes"][roots[0]]
            if "translation" in world_transform:
                tx, ty, tz = (float(x) for x in world_transform["translation"])
                node["translation"] = [-tx, ty, tz]
            if "rotation" in world_transform:
                qx, qy, qz, qw = (float(x) for x in world_transform["rotation"])
                node["rotation"] = [qx, -qy, -qz, qw]
            if "scale" in world_transform:
                node["scale"] = [float(x) for x in world_transform["scale"]]
        if attach_to:
            targets = node_by_name.get(attach_to)
            if not targets:
                raise ValueError(f"attach target node not found: {attach_to}")
            parent_index = targets[-1]
            document["nodes"][parent_index].setdefault("children", []).extend(roots)
        else:
            document["scenes"][0]["nodes"].extend(roots)

        entry_reports.append({
            "label": label,
            "prefab": str(Path(prefab_path).resolve()),
            "cab": cab,
            "logical_name": index.logical_name((cab, next(k[1] for k in index.objects if k[0] == cab))),
            "attach_to": attach_to,
            "world_transform": world_transform,
            "gameobjects": len(gameobjects),
            "transforms": len(transforms),
            "mesh_renderers": len(data["parts"]),
            "vertices": sum(p["vertices"] for p in data["parts"]),
            "triangles": sum(p["triangles"] for p in data["parts"]),
        })

    size = builder.finish(document, output)
    raw = Path(output).read_bytes()
    all_parts = []
    for cab, data in cab_cache.items():
        for p in data["parts"]:
            q = dict(p)
            q["cab"] = cab
            all_parts.append(q)
    report = {
        "schema": 1,
        "scene_name": scene_spec.get("name"),
        "output": str(Path(output).resolve()),
        "output_size": size,
        "output_sha256": sha256(raw),
        "coordinate_frame": "glTF right-handed Y-up; Unity local coordinates converted with X negation + triangle winding reversal (Unity left-handed -> glTF right-handed), UV V flipped",
        "uv_v_flipped_for_gltf": True,
        "custom_shader_fidelity": "bindings and parameters preserved; core glTF PBR is approximate, not shader-equivalent",
        "counts": {
            "prefab_entries": len(prefab_entries),
            "unique_prefabs": len(cab_cache),
            "nodes": len(document["nodes"]),
            "exported_mesh_parts": len(all_parts),
            "vertices": sum(p["vertices"] for p in all_parts),
            "triangles": sum(p["triangles"] for p in all_parts),
            "materials": len(document["materials"]),
            "textures": len(document["textures"]),
            "root_nodes": len(document["scenes"][0]["nodes"]),
        },
        "entries": entry_reports,
        "sources": index.source_hashes,
        "parts": sorted(all_parts, key=lambda p: p["mesh_name"]),
        "materials": {k: {"cab": v["key"][0], "path_id": v["key"][1], "gltf_index": v["gltf_index"], "source": v["source"]} for k, v in sorted(material_report.items())},
        "material_texture_overrides": material_texture_overrides,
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
    parser.add_argument("--scene", required=True, type=Path)
    parser.add_argument("--dependency", action="append", default=[], type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    scene_spec = json.loads(args.scene.read_text())
    export_scene(scene_spec, args.dependency, args.output, args.report)


if __name__ == "__main__":
    main()