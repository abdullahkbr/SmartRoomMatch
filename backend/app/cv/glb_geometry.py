"""Minimal glTF/GLB reader — enough to measure a mesh, with no 3D dependency."""

from __future__ import annotations

import json
import logging
import struct
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

_JSON_CHUNK = 0x4E4F534A


def read_gltf_json(path: Path) -> dict | None:
    """The JSON chunk of a GLB, or None when the file is not readable."""
    try:
        data = path.read_bytes()
        magic, _version, _length = struct.unpack_from("<4sII", data, 0)
        if magic != b"glTF":
            return None
        offset = 12
        while offset < len(data):
            chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
            offset += 8
            if chunk_type == _JSON_CHUNK:
                return json.loads(data[offset:offset + chunk_len])
            offset += chunk_len
    except Exception as exc:
        logger.warning("Could not read GLB %s: %s", path.name, exc)
    return None


def node_matrix(node: dict) -> np.ndarray:
    """A node's local transform, as a 4x4 matrix."""
    if "matrix" in node:
        # glTF stores matrices column-major.
        return np.array(node["matrix"], dtype=float).reshape(4, 4).T

    matrix = np.eye(4)
    if "scale" in node:
        matrix = matrix @ np.diag([*node["scale"], 1.0])
    if "rotation" in node:
        x, y, z, w = node["rotation"]
        rotation = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w),     2 * (x * z + y * w),     0],
            [2 * (x * y + z * w),     1 - 2 * (x * x + z * z), 2 * (y * z - x * w),     0],
            [2 * (x * z - y * w),     2 * (y * z + x * w),     1 - 2 * (x * x + y * y), 0],
            [0, 0, 0, 1],
        ])
        matrix = rotation @ matrix
    if "translation" in node:
        translation = np.eye(4)
        translation[:3, 3] = node["translation"]
        matrix = translation @ matrix
    return matrix


def world_bounds(gltf: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """World-space (min, max) corners of everything in the default scene."""
    nodes = gltf.get("nodes", [])
    accessors = gltf.get("accessors", [])
    meshes = gltf.get("meshes", [])
    points: list[np.ndarray] = []

    def corners_of(mesh_index: int) -> list[np.ndarray]:
        found: list[np.ndarray] = []
        if mesh_index >= len(meshes):
            return found
        for prim in meshes[mesh_index].get("primitives", []):
            acc_index = prim.get("attributes", {}).get("POSITION")
            if acc_index is None or acc_index >= len(accessors):
                continue
            acc = accessors[acc_index]
            lo, hi = acc.get("min"), acc.get("max")
            if not lo or not hi or len(lo) < 3 or len(hi) < 3:
                continue
            for i in range(8):
                found.append(np.array([
                    hi[0] if i & 1 else lo[0],
                    hi[1] if i & 2 else lo[1],
                    hi[2] if i & 4 else lo[2],
                    1.0,
                ]))
        return found

    def walk(index: int, parent: np.ndarray, depth: int = 0) -> None:
        if index >= len(nodes) or depth > 64:  # guard against a cyclic graph
            return
        node = nodes[index]
        world = parent @ node_matrix(node)
        if "mesh" in node:
            for corner in corners_of(node["mesh"]):
                points.append((world @ corner)[:3])
        for child in node.get("children", []):
            walk(child, world, depth + 1)

    scenes = gltf.get("scenes", [])
    roots = scenes[gltf.get("scene", 0)].get("nodes", []) if scenes else range(len(nodes))
    for root in roots:
        walk(root, np.eye(4))

    if not points:
        return None
    stacked = np.array(points)
    return stacked.min(axis=0), stacked.max(axis=0)


def mesh_dimensions_cm(path: Path) -> tuple[float, float, float] | None:
    """(width, depth, height) of a GLB in centimetres, or None if unreadable."""
    gltf = read_gltf_json(path)
    if gltf is None:
        return None
    bounds = world_bounds(gltf)
    if bounds is None:
        return None
    size = (bounds[1] - bounds[0]) * 100.0
    if not np.isfinite(size).all() or (size <= 0).any():
        return None
    return (float(size[0]), float(size[2]), float(size[1]))
