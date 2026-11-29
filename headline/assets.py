"""The BAM five-bar's real meshes for the 3D pane, grouped and decimated once, cached under data/assets/ (gitignored).

    uv run --directory /home/bam/robot_sdk/headline python assets.py      # (re)build the cache; serve.py calls it too

Source: the bam_fb_v2 cad2robot bundle (cad-exporter 09374d7, the bundle like_keras' BamFBArm twin runs), its URDF and
1443 STL parts, posed at the zero configuration (the arm hanging straight down from J1, as on the rack). Three groups:

- `j1_drive`: base_link's JMC 60ASM400 + moteus r4 + planetary parts, the shoulder J1 servo the servo level zooms into;
- `servos`: every other drive (J2's JMC, the three GIM4305 wrist servos, the small wrist servo);
- `body`: everything else.

WHY decimate: the full arm is 0.94 M triangles. One focus arm keeps ~35 % of them; the other ~250 arms of the fleet are
GPU instances of one ~6 k triangle copy (viser batched meshes), so the whole fleet stays a few million triangles.
"""

from __future__ import annotations

import pathlib
import re

import numpy as np
import trimesh

BUNDLE = pathlib.Path.home() / ".cache/cad2robot-build/bundles/09374d7/fixtures/cad2robot/bam_fb_v2"
URDF = BUNDLE / "urdf" / "bam_fb_v2.urdf"
CACHE = pathlib.Path(__file__).resolve().parent / "data" / "assets"
GROUPS = ("body", "servos", "j1_drive")
# WHY "JMC_60ASM400" with the underscore: "Shoulder-JMC60ASM400" is the whole shoulder assembly's name, plates included.
SERVO = re.compile(r"GIM\d+_Servo|JMC_60ASM400|Wrist_Servo_Small")


def group_of(link: str, filename: str) -> str:
    if not SERVO.search(filename):
        return "body"
    return "j1_drive" if link == "base_link" else "servos"


def load_parts() -> dict[str, list[trimesh.Trimesh]]:
    import yourdfpy

    urdf = yourdfpy.URDF.load(str(URDF), load_meshes=False, build_scene_graph=True)
    parts: dict[str, list[trimesh.Trimesh]] = {group: [] for group in GROUPS}
    for link_name, link in urdf.link_map.items():
        link_pose = urdf.get_transform(link_name)  # base_link <- link at the zero configuration
        for visual in link.visuals:
            mesh_spec = visual.geometry.mesh
            if mesh_spec is None:
                continue
            path = (URDF.parent / mesh_spec.filename.replace("package://", "").removeprefix("file://")).resolve()
            if not path.is_file():
                path = URDF.parent / "meshes" / pathlib.Path(mesh_spec.filename).name
            mesh = trimesh.load(str(path), force="mesh")
            if mesh_spec.scale is not None:
                mesh.apply_scale(mesh_spec.scale)
            origin = visual.origin if visual.origin is not None else np.eye(4)
            mesh.apply_transform(link_pose @ origin)
            parts[group_of(link_name, path.name)].append(mesh)
    return parts


def decimate(mesh: trimesh.Trimesh, keep: float) -> trimesh.Trimesh:
    target = max(int(len(mesh.faces) * keep), 24)
    if keep >= 1.0 or len(mesh.faces) <= target:
        return mesh
    return mesh.simplify_quadric_decimation(face_count=target)


def build(force: bool = False) -> dict[str, pathlib.Path]:
    """The cached meshes: arm_<group>.ply (the focus arm) and arm_lod.ply (one whole arm for instancing)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    out = {f"arm_{group}": CACHE / f"arm_{group}.ply" for group in GROUPS} | {"arm_lod": CACHE / "arm_lod.ply"}
    if not force and all(path.is_file() for path in out.values()):
        return out
    parts = load_parts()
    # WHY per part: quadric decimation of one merged mesh of 1443 disjoint parts stalls far above its target.
    # Parts under 4 mm across (resistors, connector pins) are dropped: invisible even at the servo level.
    for group, meshes in parts.items():
        kept = [decimate(m, 0.35) for m in meshes if np.linalg.norm(m.extents) > 0.004]
        trimesh.util.concatenate(kept).export(out[f"arm_{group}"])
    # The instanced copy: only the parts big enough to see from a rack away, each decimated hard.
    big = [decimate(m, 0.01) for meshes in parts.values() for m in meshes if np.linalg.norm(m.extents) > 0.06]
    trimesh.util.concatenate(big).export(out["arm_lod"])
    return out


if __name__ == "__main__":
    for name, path in build(force=True).items():
        mesh = trimesh.load(str(path), force="mesh")
        print(f"{name}: {len(mesh.faces)} triangles, {path.stat().st_size / 1e6:.1f} MB, bounds {mesh.bounds.round(3).tolist()}")
