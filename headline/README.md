# Headline view

The Robot SDK's headline view: one page, 3D on the left (viser, through the house `viser_3d_viewer`), blocks on the
right, one zoom from BAM's fleet of fleets down to a like_keras component's code. Report:
`reports/headline-view-2026-11-29.html`.

```bash
uv run --directory /home/bam/robot_sdk/headline python serve.py
```

Then open http://127.0.0.1:8890/ (viser on 8891). → or scroll zooms in, ← zooms out.

Rebuild the one data file (`data/hierarchy.json`) after a like_keras or facility-model change:

```bash
env -u VIRTUAL_ENV uv run --frozen --directory /home/bam/like_keras python /home/bam/robot_sdk/headline/export_like_keras.py
uv run --directory /home/bam/robot_sdk/headline python hierarchy.py
```

| File | What |
|---|---|
| `hierarchy.py` | the levels as frozen dataclasses, and where each fact comes from; writes `data/hierarchy.json` |
| `export_like_keras.py` | walks the real like_keras Systems (BamFBArm, ShoulderServoLoop, PdJointController) into `data/like_keras.json` |
| `assets.py` | the bam_fb_v2 meshes, grouped (body / servos / J1 drive) and decimated into `data/assets/` (gitignored) |
| `serve.py` | the page server and the viser scene; flies the camera on each level change |
| `web/` | the page: shared zoom, block layout, draggable split |

Hero video: `uv run --with playwright python /home/bam/robot_sdk/docs/record_headline.py` while `serve.py` runs.
