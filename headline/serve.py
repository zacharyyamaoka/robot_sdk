"""The headline view: one page, 3D on the left (viser, the house viewer), blocks on the right, one shared zoom level.

    uv run --directory /home/bam/robot_sdk/headline python serve.py [--port 8890]

Prints `READY http://127.0.0.1:<port>/` once both servers are up. The page (web/) reads data/hierarchy.json and, on
every level change, POSTs /api/level; this process then flies every viser client's camera to that level's view and
shows that level's 3D labels. Ctrl+C (SIGINT) or SIGTERM stops both servers.

WHY the camera moves in Python, not in the page: viser's public API owns the camera (CameraHandle.position/look_at),
so no viser client internals are touched beyond what viser_3d_viewer already pins.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import math
import pathlib
import signal
import threading
import time

import numpy as np
import trimesh
import viser
import viser.transforms as tf

import assets
import hierarchy
from viser_3d_viewer import Viewer, ViewerConfig

HERE = pathlib.Path(__file__).resolve().parent
WEB, DATA = HERE / "web", HERE / "data"
FLIGHT_S = 1.1  # one level change; the block pane's zoom runs the same time (web/app.js FLIGHT_MS)
STEP_S = 1 / 45

# The arm's base frame -> world: one definition, hierarchy.ARM_FROM_BASE (the camera targets use it too).
ARM_FROM_BASE = np.array(hierarchy.ARM_FROM_BASE)


def arm_wxyz(yaw_deg: float) -> np.ndarray:
    yaw = math.radians(yaw_deg)
    rz = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    return tf.SO3.from_matrix(rz @ ARM_FROM_BASE).wxyz


def ease(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * min(max(t, 0.0), 1.0))


class Scene:
    """Builds the one world from hierarchy.json and flies the camera between levels."""

    def __init__(self, viewer: Viewer, headline: dict) -> None:
        self.viewer, self.server, self.headline = viewer, viewer.server, headline
        self.levels = {level["id"]: level for level in headline["levels"]}
        self.order = [level["id"] for level in headline["levels"]]
        self.current = self.order[0]
        self.lock = threading.Lock()
        self.flight = 0  # a newer flight cancels an older one
        self.label_handles: dict[str, list] = {}
        self.accents: dict[str, tuple] = {}
        self.build()
        self.server.on_client_connect(self.on_connect)

    def build(self) -> None:
        scene, world = self.server.scene, self.headline["world"]
        scene.set_up_direction("+z")
        scene.add_light_hemisphere("/sky", sky_color=(255, 255, 255), ground_color=(180, 176, 168), intensity=1.1)
        scene.add_light_directional("/sun", color=(255, 255, 255), intensity=1.9, cast_shadow=False,
                                    wxyz=tf.SO3.from_rpy_radians(0.6, -0.5, 0.3).wxyz)
        for box in world["boxes"]:
            scene.add_box(f"/world/{box['name']}", dimensions=tuple(box["size"]), color=tuple(box["color"]),
                          position=tuple(box["center"]), opacity=box["opacity"] if box["opacity"] < 1 else None,
                          cast_shadow=False, receive_shadow=False)
        for disc in world["discs"]:
            scene.add_cylinder(f"/world/{disc['name']}", radius=disc["radius"], height=0.04, color=tuple(disc["color"]),
                               position=(*disc["center"], disc["z"]), cast_shadow=False, receive_shadow=False)
        meshes = {name: trimesh.load(str(path), force="mesh") for name, path in assets.build().items()}
        arms = world["arms"]
        positions = np.asarray(arms["positions"], dtype=np.float32)
        wxyzs = np.stack([arm_wxyz(y) for y in arms["yaw_deg"]]).astype(np.float32)
        lod = meshes["arm_lod"]
        lod.visual = trimesh.visual.ColorVisuals(lod, face_colors=(168, 172, 180, 255))
        scene.add_batched_meshes_trimesh("/world/arms", lod, batched_wxyzs=wxyzs, batched_positions=positions,
                                         lod="off", cast_shadow=False, receive_shadow=False)
        focus = dict(position=tuple(world["focus_arm"]), wxyz=arm_wxyz(world["focus_arm_yaw_deg"]))
        scene.add_frame("/focus", show_axes=False, **focus)
        scene.add_mesh_simple("/focus/body", meshes["arm_body"].vertices, meshes["arm_body"].faces,
                              color=(176, 180, 188), flat_shading=False)
        for group, neutral in (("servos", (92, 96, 104)), ("j1_drive", (92, 96, 104))):
            mesh = meshes[f"arm_{group}"]
            plain = scene.add_mesh_simple(f"/focus/{group}", mesh.vertices, mesh.faces, color=neutral)
            accent = scene.add_mesh_simple(f"/focus/{group}_accent", mesh.vertices, mesh.faces, color=(56, 116, 203),
                                           visible=False)
            self.accents[group] = (plain, accent)
        for k, (name, position, look_at) in enumerate(world["cameras"]):
            forward = np.asarray(look_at) - np.asarray(position)
            forward /= np.linalg.norm(forward)
            scene.add_camera_frustum(f"/world/sensors/cam{k}", fov=1.0, aspect=1.5, scale=0.05, color=(120, 140, 170),
                                     position=tuple(position), wxyz=look_rotation(forward))
        for level in self.headline["levels"]:
            self.label_handles[level["id"]] = [
                scene.add_label(f"/labels/{level['id']}/{k}", text, position=tuple(position), visible=False,
                                font_size_mode="screen", font_screen_scale=1.15, anchor="bottom-center")
                for k, (text, position) in enumerate(level["labels"])]
        self.show_labels(self.current)

    def show_labels(self, level_id: str) -> None:
        depth = self.order.index(level_id)
        for lid, handles in self.label_handles.items():
            for handle in handles:
                handle.visible = lid == level_id
        lit = {self.levels[lid]["highlight"] for lid in self.order[: depth + 1] if self.levels[lid]["highlight"]}
        if "j1_drive" in lit and self.levels[level_id]["highlight"] == "j1_drive":
            lit = {"j1_drive"}  # from the servo down, only the J1 drive stays lit
        for group, (plain, accent) in self.accents.items():
            on = group in lit
            plain.visible, accent.visible = not on, on

    def pose(self, level_id: str) -> tuple[np.ndarray, float, np.ndarray]:
        cam = self.levels[level_id]["camera"]
        direction = np.asarray(cam["direction"], dtype=float)
        return np.asarray(cam["target"], dtype=float), float(cam["distance"]), direction / np.linalg.norm(direction)

    def place(self, client: viser.ClientHandle, target: np.ndarray, distance: float, direction: np.ndarray) -> None:
        with client.atomic():
            client.camera.near = max(distance * 0.005, 0.002)
            client.camera.far = distance * 60.0
            client.camera.up_direction = (0.0, 0.0, 1.0)
            client.camera.look_at = tuple(target)
            client.camera.position = tuple(target + direction * distance)

    def on_connect(self, client: viser.ClientHandle) -> None:
        client.camera.fov = math.radians(45.0)
        self.place(client, *self.pose(self.current))

    def go(self, level_id: str) -> None:
        """Fly every client from the level it shows to `level_id`: target lerped, distance log-lerped (so each order
        of magnitude takes the same time), direction normalised-lerped."""
        with self.lock:
            start = self.pose(self.current)
            self.current = level_id
            self.flight += 1
            flight = self.flight
        end = self.pose(level_id)
        self.show_labels(level_id)

        def fly() -> None:
            t0 = time.monotonic()
            while True:
                t = (time.monotonic() - t0) / FLIGHT_S
                if flight != self.flight:
                    return
                s = ease(t)
                target = start[0] + (end[0] - start[0]) * s
                distance = math.exp(math.log(start[1]) + (math.log(end[1]) - math.log(start[1])) * s)
                direction = start[2] + (end[2] - start[2]) * s
                direction /= np.linalg.norm(direction)
                for client in list(self.server.get_clients().values()):
                    self.place(client, target, distance, direction)
                if t >= 1.0:
                    return
                time.sleep(STEP_S)

        threading.Thread(target=fly, daemon=True).start()


def look_rotation(forward: np.ndarray) -> np.ndarray:
    """wxyz of a camera frame (OpenCV: +z forward, -y up) looking along `forward`."""
    z = forward / np.linalg.norm(forward)
    up = np.array([0.0, 0.0, 1.0]) if abs(z[2]) < 0.95 else np.array([1.0, 0.0, 0.0])
    x = np.cross(z, up)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return tf.SO3.from_matrix(np.column_stack([x, y, z])).wxyz


class Handler(http.server.SimpleHTTPRequestHandler):
    scene: Scene
    viewer: Viewer

    def log_message(self, *args) -> None:  # quiet: the page polls nothing, but assets would spam
        return

    def do_GET(self) -> None:
        if self.path.startswith("/api/config"):
            return self.send_json({"viewer": self.viewer.embed_url(panel="hidden"), "level": self.scene.current})
        if self.path.startswith("/data/hierarchy.json"):
            body = (DATA / "hierarchy.json").read_bytes()
            return self.send_bytes(body, "application/json")
        return super().do_GET()

    def do_POST(self) -> None:
        if self.path.startswith("/api/level"):
            length = int(self.headers.get("Content-Length", 0))
            level = json.loads(self.rfile.read(length) or b"{}").get("level", "")
            if level not in self.scene.levels:
                return self.send_json({"error": f"no level {level!r}"}, 404)
            self.scene.go(level)
            return self.send_json({"level": level})
        self.send_error(404)

    def send_json(self, data: dict, status: int = 200) -> None:
        self.send_bytes(json.dumps(data).encode(), "application/json", status)

    def send_bytes(self, body: bytes, kind: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8890, help="the page; viser takes the next port")
    args = parser.parse_args()
    headline = json.loads((DATA / "hierarchy.json").read_text())
    # WHY dark_mode="auto": the page around this iframe follows prefers-color-scheme (web/style.css); a light-pinned 3D pane
    # sat white inside the dark page (Zach, 2026-11-30: viewers switch light/dark). The iframe is another origin, so the
    # page's <html data-theme> pin does not reach it; the OS scheme does.
    viewer = Viewer(ViewerConfig(title="Robot SDK headline", port=args.port + 1, dark_mode="auto", grid=False,
                                 orientation="cube", orientation_size=72, panel="hidden"))
    scene = Scene(viewer, headline)
    handler = functools.partial(type("H", (Handler,), {"scene": scene, "viewer": viewer}), directory=str(WEB))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    httpd.daemon_threads = True

    def stop(*_: object) -> None:
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    print(f"READY http://127.0.0.1:{args.port}/", flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
        viewer.stop(writer_timeout=2.0)


if __name__ == "__main__":
    main()
