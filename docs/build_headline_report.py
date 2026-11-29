"""Build the headline view's report: hero video, a still per level, what is real and what is a stand-in, next steps.

    python3 /home/bam/robot_sdk/docs/build_headline_report.py

Reads headline/data/hierarchy.json (the one data file the page reads) and the media docs/record_headline.py wrote to
reports/media/headline/. Writes reports/headline-view-2026-11-29.html (text only; media stay in the gitignored
reports/media/ and are linked relatively).
"""

from __future__ import annotations

import html
import json
import pathlib
import subprocess

REPO = pathlib.Path(__file__).resolve().parents[1]
DATA = json.loads((REPO / "headline" / "data" / "hierarchy.json").read_text())
OUT = REPO / "reports" / "headline-view-2026-11-29.html"
MEDIA = "media/headline"
E = html.escape

# Which side of each level is read from something real. WHY a table here and not in the data: it is the report's
# judgement over the data's provenance lines, for Zach to check at a glance.
REAL = {
    "fleet_of_fleets": ("Zach's site list (names)", "schematic map, building shells; fleet services are modelled names"),
    "fleet": ("Zach's three MRF sites (names)", "schematic map; rollout services are modelled names"),
    "deployment": ("North Shore 123,170 t, 234 arms / 13 lines from bam_facility_model F0, run at build",
                   "transfer-station building and MRF enclosure are shells"),
    "machine": ("13 lines x 18 arms (F0); every arm is the real bam_fb_v2 mesh (instanced copy)",
                "infeed / balancer / gate services modelled; line pitch assumed"),
    "line": ("rack layout from bam_pick_worlds mount_rack; belt 0.40 m (PEP 0032)",
             "line-scan camera, pick scheduler, belt drive named only; belt frame and rack frame are boxes"),
    "rack": ("four arm mounts (mount_rack); D405 x2, webcam, fdcanusb, CAN bus and their health from a recorded "
             "RobotDx frame", "rack frame (no CAD), camera frustum positions"),
    "arm": ("like_keras BamFBArm traced live: 7 children, their ports, every binding; the focus arm's real mesh",
            "arm pose (zero config, J1 vertical)"),
    "hardware": ("like_keras BamFBHardware: servos + two cameras, exposed ports; servos lit on the real mesh", "-"),
    "servo": ("like_keras ShoulderServoLoop: PdJointController + TwinJointHwi; the J1 JMC 60ASM400 + moteus r4 drive "
              "mesh", "-"),
    "component": ("PdJointController: ports, Config and State fields, its two callbacks, read by introspection", "-"),
    "code": ("on_joint_feedback, read by inspect.getsource, tokenized by Python's tokenize", "-"),
}

STOCK = [
    ("3D renderer, camera, labels, instancing", "viser 1.1.1 (scene API, batched meshes, labels, CameraHandle)",
     "per-level camera flight (log-distance tween) in serve.py"),
    ("House viewer chrome (no logo, ViewCube, hidden panel, embed URL)", "viser_3d_viewer.Viewer (~/viser-3d-viewer)",
     "nothing"),
    ("BAM arm geometry", "cad2robot bam_fb_v2 bundle (cad-exporter 09374d7), yourdfpy FK, trimesh",
     "grouping into body / servos / J1 drive; per-part decimation (fast-simplification) in assets.py"),
    ("Rack / line layout", "bam_pick_worlds mount_rack constants, scene.DEFAULT_BELT_WIDTH_M", "boxes for the frame"),
    ("Facility size", "bam_facility_model F0 evaluate(north_shore_case())", "arms split evenly over lines"),
    ("Rack devices and health", "RobotDx (io-diagnostics) recorded live frame", "a filter: cameras, adapter, bus"),
    ("Arm / hardware / servo / component blocks", "like_keras System tree (_children, _bindings, _exposed, port_of)",
     "export_like_keras.py walker -> like_keras.json"),
    ("Code at the bottom", "inspect.getsource + tokenize (stdlib)", "span classes -> page colours"),
    ("Page and zoom", "-", "web/ (one HTML, one CSS, one JS, no framework): the shared zoom, the draggable split"),
    ("Hero video", "Playwright + installed Chrome (GPU via ANGLE/Vulkan), ffmpeg", "docs/record_headline.py"),
]


def head_sha() -> str:
    return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip()


def main() -> None:
    levels = DATA["levels"]
    stills = []
    for i, level in enumerate(levels, 1):
        real, stand_in = REAL.get(level["id"], ("", ""))
        stills.append(f"""
<figure class="still">
  <a href="{MEDIA}/level-{i:02d}-{level['id']}.png"><img loading="lazy" src="{MEDIA}/level-{i:02d}-{level['id']}.png"
     alt="Level {i}: {E(level['kind_label'])}"></a>
  <figcaption><b>{i}. {E(level['kind_label'])}</b> <span class="chip">{E(level['composition'])}</span><br>
  {E(level['sentence'])}<br><span class="muted">Real: {E(real)}. Stand-in: {E(stand_in)}.</span></figcaption>
</figure>""")
    stock_rows = "".join(f"<tr><td>{E(a)}</td><td>{E(b)}</td><td>{E(c)}</td></tr>" for a, b, c in STOCK)
    real_rows = "".join(
        f"<tr><td>{i}. {E(l['kind_label'])}</td><td>{E(REAL[l['id']][0])}</td><td>{E(REAL[l['id']][1])}</td></tr>"
        for i, l in enumerate(levels, 1))
    placeholders = "".join(f"<li>{E(p)}</li>" for p in DATA["placeholders"])
    src = DATA["sources"]
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Robot SDK Headline</title>
<style>
:root {{ --bg:#f6f7f9; --panel:#fff; --ink:#1d2128; --muted:#69707c; --line:#dfe2e7; --accent:#3874cb; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg:#15181d; --panel:#1c2027; --ink:#e6e8ec; --muted:#9aa1ad; --line:#2c313a; }} }}
:root[data-theme="dark"] {{ --bg:#15181d; --panel:#1c2027; --ink:#e6e8ec; --muted:#9aa1ad; --line:#2c313a; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width:1180px; margin:0 auto; padding:24px 16px 64px; }}
h1 {{ font-size:24px; margin:0 0 6px; }} h2 {{ font-size:18px; margin:34px 0 10px; }}
.verdict {{ font-size:16px; }} .muted {{ color:var(--muted); font-size:13px; }}
video, .hero img {{ width:100%; border:1px solid var(--line); border-radius:10px; display:block; background:#fff; }}
pre {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:10px 12px; overflow-x:auto; font-size:13px; }}
table {{ border-collapse:collapse; width:100%; background:var(--panel); font-size:13.5px; }}
td, th {{ border-top:1px solid var(--line); padding:6px 8px; text-align:left; vertical-align:top; }}
th {{ font-size:12px; color:var(--muted); font-weight:600; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(340px, 1fr)); gap:16px; }}
.still {{ margin:0; background:var(--panel); border:1px solid var(--line); border-radius:10px; overflow:hidden; }}
.still img {{ width:100%; display:block; border-bottom:1px solid var(--line); }}
.still figcaption {{ padding:8px 10px 10px; font-size:13.5px; }}
.chip {{ font-size:11.5px; color:var(--muted); border:1px solid var(--line); border-radius:999px; padding:0 7px; }}
ul {{ padding-left:20px; }} li {{ margin:3px 0; }} code {{ font-size:12.5px; }}
</style></head><body><main>
<h1>Robot SDK headline view: first working prototype</h1>
<p class="verdict"><b>One page zooms from BAM's fleet of fleets down to a component's Python, 3D on the left and blocks
on the right, both driven by one data file.</b> Real data from the arm down (like_keras Systems, the bam_fb_v2 mesh, the
real callback source); above the rack the sizes are real (facility model, RobotDx) but the geometry and the fleet
services are labelled stand-ins.</p>
<p class="muted">robot_sdk @ {E(head_sha())} (this report's build) · like_keras @ {E(src['like_keras'])} · bam_ws
facility model @ {E(src['facility']['commit'])} · RobotDx frame {E(src['robotdx']['host'])} {E(src['robotdx']['when'])}</p>

<div class="hero">
<video src="{MEDIA}/hero.mp4" poster="{MEDIA}/level-01-fleet_of_fleets.png" autoplay muted loop playsinline controls></video>
<p class="muted">Hero: a 20 s recording of the real page in headless Chrome, pressing → ten times (1.1 s per zoom). No
audio. <a href="{MEDIA}/hero.gif">GIF fallback</a> · <a href="{MEDIA}/mid-zoom.png">a mid-zoom frame</a>.</p>
</div>

<h2>Run it</h2>
<pre>uv run --directory /home/bam/robot_sdk/headline python serve.py</pre>
<p class="muted">Then open http://127.0.0.1:8890/ (viser takes 8891). → / ↓ / space or scroll down zooms in, ← / ↑ zooms
out, the breadcrumb jumps, <code>?level=servo</code> opens a level directly. Drag the split; double-click it to reset.
To rebuild the data: <code>export_like_keras.py</code> (in like_keras' environment), then <code>hierarchy.py</code>
(<code>headline/README.md</code>).</p>

<h2>Every level</h2>
<p>Zach's ladder, as data: fleet of fleets and deployments → fleet of deployments → deployment = scene + robot →
machine made from cells → sorting line → robot rack → robot arm → its hardware → one servo → one component → its code.
The chip on each frame (systems and components, only components, ...) is computed from the children, never typed. The
sense / decide / act band sits in the same place at every level, so the repetition Zach asked for is visible as you
zoom: fleet health / update policy / fleet controls at the top, cameras / policy / controller at the arm.</p>
<div class="grid">{''.join(stills)}</div>

<h2>What is real, level by level</h2>
<table><tr><th>Level</th><th>Real (read from code, a model or a recorded frame)</th><th>Stand-in</th></tr>{real_rows}</table>

<h2>Stock parts: reused vs built</h2>
<table><tr><th>Element</th><th>Stock part used</th><th>Built here</th></tr>{stock_rows}</table>

<h2>Placeholders</h2>
<ul>{placeholders}</ul>

<h2>Decided for you</h2>
<ul>
<li><b>The fleet grouping.</b> Zach listed six sites; the top level groups them as a Home lab fleet (Mini PC + arm, the
6 arms), Ray's pilot cell as a lone deployment, and an MRF-in-a-box fleet (RA, Vitacore, North Shore), so level 1 is a
fleet of fleets <i>and</i> deployments. Undo: edit the three <code>kids</code> lists in <code>hierarchy.py</code>.</li>
<li><b>North Shore is the deployment we zoom into</b>, sized by the facility model's every-item case (234 arms on 13
lines, so 18 per line, 5 racks). Undo: change <code>level.zoom</code> or the case in <code>facility_size()</code>.</li>
<li><b>An extra level</b> between arm and servo: the arm's hardware (BamFBHardware), because it is the real "system of
only components" in like_keras. 11 levels in all.</li>
<li><b>The servo is the shoulder J1 loop</b> (like_keras' <code>pd_joint_servo</code> example) and its J1 drive mesh,
and the bottom is <code>PdJointController.on_joint_feedback</code>, as the brief suggested. The like_keras arm's own
<code>TwinServos</code> is a seven-servo MuJoCo block, not a per-joint loop, so the servo level steps sideways into the
per-joint example; the provenance line says so.</li>
<li><b>Placed at <code>robot_sdk/headline/</code></b>. robot_sdk's README says GUIs live outside the SDK; this is
its hero piece, like <code>site/landing.py</code>. Undo: <code>git mv headline</code> wherever it should live.</li>
<li>Lit servos are blue, not orange: amber and red are kept for problems (the CAN bus's red dot is RobotDx's real,
recorded error-passive state).</li>
</ul>

<h2>Recommendation: Clank plugin or standalone</h2>
<p><b>Both, in that order: keep this page as the standalone hero for robotsdk.dev, and make the live tool a Clank
plugin (<code>clank-headline</code>, a viewer of the hierarchy file) once the file format settles.</b> Clank's rule is
"a new view of a file is a Clank plugin", and this is a view of one file (<code>hierarchy.json</code>); the 3D side
already fits clank-viser's variant A wiring (the page drives Python over HTTP, Python drives viser), and clank-robot
already embeds a viser app in a pane the same way. But the headline's first job is to be watched (a landing hero, a
deck), which needs a page with no workbench around it, so the standalone stays. Do the plugin when the hierarchy file
is a frozen contract, or two copies will drift.</p>

<h2>Next steps</h2>
<ul>
<li><b>Real geometry above the rack</b>: the rack frame (the One Dof Test Rack export lists 23 frame bodies), a facility
layout from WasteTycoon's facility / layout boxes, real site coordinates.</li>
<li><b>like_keras Systems above the arm</b>: a rack System (four BamFBArm + the rack's cameras and Robot Activity)
and a line System would let levels 4-6 come from code the way 7-11 do. That code belongs in like_keras or
robot_fleet, not here.</li>
<li><b>Live health</b>: read RobotDx and robot_activity live instead of a recorded frame; the fleet's sense blocks would
then show real roll-ups.</li>
<li><b>Arm pose</b>: hang the arm J1-level with a five-bar-consistent READY pose (sim2real's named pose through the
twin) instead of the zero configuration.</li>
<li><b>Static export</b> for robotsdk.dev: record each level's camera path and serve the page without Python, or keep
viser and host it behind Cloudflare Access.</li>
</ul>

<h2>Not done, on purpose</h2>
<ul>
<li>No audit or second opinion (only on Zach's ask).</li>
<li>No edits to robot_fleet, like_keras, viser-3d-viewer or the vault (sibling lanes; read-only use).</li>
<li>No Clank plugin yet (see the recommendation).</li>
</ul>
</main></body></html>
"""
    OUT.write_text(page)
    print(f"wrote {OUT} ({len(page) / 1000:.0f} kB)")


if __name__ == "__main__":
    main()
