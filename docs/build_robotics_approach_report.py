"""Build the one-page view of the whole robotics approach, from the market down to a servo.

    python3 /home/bam/robot_sdk/docs/build_robotics_approach_report.py

Writes reports/robotics-approach-2026-11-30.html: self-contained (inline SVG diagrams, four small inline
screenshots kept under 256 KB of data URIs in total, so the page stays a text page in reports/ and not in the
gitignored reports/media/).

What it reads, all optional except git (a missing input drops its figure or falls back to the recorded value):
- sibling checkouts next to this repo, for `git log` (the built-vs-proposed table's shas);
- robot_fleet/reports/media/demo-run.json (the toy fleet's KPI curve, drawn as the loop's evidence);
- robot_msgs' venv, to run the RecordingPolicy snippet and paste its real output;
- screenshots other reports already made (headline view, data_recorder, like_keras).

WHY the diagrams are drawn by hand-placed coordinates here and not by a layout engine: the domain map is the
deliverable (Zach, 2026-11-30: "a key thing will of course be the domain map, is a system diagram and it kinda
shows you all the parts and the types and how they communicate"), and where a box sits carries meaning: outside
in, company left, fleet right, the data plane along the bottom of every level.
"""

from __future__ import annotations

import base64
import html
import io
import json
import keyword
import pathlib
import subprocess
import tokenize

REPO = pathlib.Path(__file__).resolve().parents[1]
ROOT = REPO.parent  # sibling checkouts: <root>/like_keras, <root>/robot_msgs, ...
ROOTS = (ROOT, pathlib.Path(__file__).absolute().parents[2], pathlib.Path.home())  # a repo may sit beside a symlink


def checkout(repo: str) -> pathlib.Path:
    """Where `repo` is checked out: the first root that has it (ROOT when none does)."""
    return next((root / repo for root in ROOTS if (root / repo / ".git").exists()), ROOT / repo)
OUT = REPO / "reports" / "robotics-approach-2026-11-30.html"
DATA_URI_BUDGET = 240_000  # bytes of base64; the repo's rule is < 256 KB inline for a page in reports/
E = html.escape


# ---------------------------------------------------------------------------------------------------- git


def sha(repo: str, path: str = ".") -> str:
    """`repo@sha` of the last commit touching `path`; "uncommitted" when git has none."""
    done = subprocess.run(["git", "-C", str(checkout(repo)), "log", "-1", "--format=%h", "--", path],
                          capture_output=True, text=True)
    return done.stdout.strip() or "uncommitted"


def at(repo: str, path: str = ".") -> str:
    return f"<code>{E(repo)}@{E(sha(repo, path))}</code>"


# ---------------------------------------------------------------------------------------------------- svg helpers


def rect(x, y, w, h, cls="bx", rx=8):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" class="{cls}"/>'


def txt(x, y, s, cls="t", anchor="start"):
    return f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{E(s)}</text>'


def box(x, y, w, h, title, lines=(), cls="bx", tcls="tb", lcls="tm", pitch=14):
    out = [rect(x, y, w, h, cls), txt(x + 10, y + 18, title, tcls)]
    for i, line in enumerate(lines):
        out.append(txt(x + 10, y + 34 + pitch * i, line, lcls))
    return "".join(out)


def chip(x, y, w, s, cls="chip", tcls="tchip", h=20):
    return rect(x, y, w, h, cls, rx=h // 2) + txt(x + w / 2, y + h / 2 + 3.6, s, tcls, "middle")


def line(points, cls="a-ink", arrow=True):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    marker = f' marker-end="url(#m-{cls.split()[0][2:]})"' if arrow else ""
    return f'<path d="{d}" class="{cls}" fill="none"{marker}/>'


def port_arrow(y, label, sub, cls, x1=390, x2=588, up=False):
    points = [(x2, y), (x1, y)] if up else [(x1, y), (x2, y)]
    mid = (x1 + x2) / 2
    return (line(points, cls) + txt(mid, y - 6, label, "tb " + cls.replace("a-", "c-"), "middle")
            + txt(mid, y + 14, sub, "tm", "middle"))


def svg(width, height, body, label):
    return (f'<div class="scroll"><svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
            f'aria-label="{E(label)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


MARKERS = ('<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
           + "".join(f'<marker id="m-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                     f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="mk-{name}"/></marker>'
                     for name in ("ink", "ctl", "data", "kpi"))
           + "</defs></svg>")


# ---------------------------------------------------------------------------------------------------- the domain map


def domain_map() -> str:
    s: list[str] = []
    # WasteTycoon and Ecosystem frames
    s += [rect(10, 10, 1220, 1490, "fr0", 14), txt(28, 38, "WasteTycoon", "th"),
          txt(150, 38, "the market, the customers and the money the Ecosystem lives in", "t"),
          txt(1212, 38, "business ledger: tonnes diverted, revenue, cost per tonne", "tm c-data", "end"),
          rect(30, 62, 1180, 1424, "fr1", 12), txt(48, 90, "Ecosystem", "th"),
          txt(136, 90, "= Company ⟷ Fleet   (many agents around one environment, and everything between them)", "t"),
          txt(1192, 84, "up: picks/day · uptime · cost per pick", "tm c-kpi", "end"),
          txt(1192, 100, "down: money · priorities", "tm c-ctl", "end")]

    # ---- Company
    s += [rect(50, 118, 330, 1352, "fr2"), txt(64, 142, "Company", "th"), txt(144, 142, "the agents", "t"),
          txt(64, 160, "decides WHICH update to try next", "tm"),
          txt(64, 176, "members: Person · Agent · improver loops", "tm")]
    company = [
        (190, 70, "Person", ["human developers: manual pushes (V2);", "one may lease a single robot"]),
        (272, 84, "Agent", ["AI agents, incl. the Vibe Track black-box", "agent repos (~/…_agent): each owns one",
                            "box and its ruler"]),
        (368, 106, "Improver loops", ["object detection · hyperspectral oracle", "grasping · preventive maintenance",
                                      "(robot_company: in progress)", "fleet_improver.Improver: fits its sim from",
                                      "clips, searches, sends an update (V3)"]),
        (486, 66, "Simulated branches", ["what-if versions of the Ecosystem", "merging one is the decision"]),
        (562, 66, "Scoreboard", ["DORA keys + improvement yield", "% of improvements with no human"]),
    ]
    for y, h, title, lines in company:
        s.append(box(66, y, 298, h, title, lines))
    s += [txt(66, 648, "Every member reaches the Fleet only through", "tm"),
          txt(66, 662, "the same input ports; each update names its", "tm"),
          txt(66, 676, "author. HR, finance, sales also live in the", "tm"),
          txt(66, 690, "company: out of scope here.", "tm"),
          txt(66, 716, "▲ loops, agents and people read here", "tm c-data"),
          rect(58, 728, 314, 730, "frd"), txt(70, 750, "Company data plane", "tb c-data")]
    plane = [
        (764, "Cloud store", ["kept windows as MCAP, by RecordingRef", "ReductStore or object storage",
                              "(proposed; stand-in: the /archive pool)"]),
        (866, "Index + query", ["events and labels, searchable", "Rerun catalog and dataframes (proposed)"]),
        (954, "Dataset export", ["versioned training sets, LeRobot v3", "retention: 10 per failure group"]),
        (1042, "Receipts ledger", ["one immutable final word per input", "the fleet's history is a fold over it"]),
        (1130, "Model registry", ["immutable versions; only aliases move", "shadow · canary · champion"]),
        (1218, "Descriptions + calibrations", ["rd_nominal and each copy's fitted values", "git + provenance"]),
    ]
    for y, title, lines in plane:
        s.append(box(70, y, 290, 76 if len(lines) == 2 else 90, title, lines, "bxd"))
    s += [txt(70, 1330, "Read by: the loops, the agents, the", "tm"),
          txt(70, 1344, "scoreboard, the fleet's replay stage, and", "tm"),
          txt(70, 1358, "you (Rerun opens any RecordingRef).", "tm"),
          txt(70, 1386, "Today: receipts, registry and descriptions", "tm"),
          txt(70, 1400, "are real; the cloud store, the index and", "tm"),
          txt(70, 1414, "the export are typed but not built.", "tm"),
          # dataset export -> improver
          line([(70, 990), (62, 990), (62, 400), (66, 400)], "a-data dash"),
          line([(215, 854), (215, 866)], "a-data"), line([(215, 942), (215, 954)], "a-data")]

    # ---- ports between Company and Fleet
    s += [txt(490, 182, "IN: what anyone may do to a fleet", "tm", "middle"),
          port_arrow(212, "SoftwareUpdate", "config · weights · RecordingPolicy", "a-ctl"),
          port_arrow(258, "HardwareUpdate", "a desired description revision", "a-ctl"),
          port_arrow(304, "ControlSignal", "start · stop · ping", "a-ctl"),
          port_arrow(350, "LeaseRequest", "+ keepalive, return", "a-ctl"),
          txt(490, 400, "OUT: what the fleet answers", "tm", "middle"),
          port_arrow(430, "Receipt", "received → … → a final status", "a-kpi", up=True),
          port_arrow(476, "FleetTelemetry", "KPIs, versions each robot runs", "a-kpi", up=True),
          port_arrow(522, "DiagnosticRecord", "health, rolled up the same tree", "a-kpi", up=True),
          port_arrow(568, "LeaseGrant", "epoch + attach address", "a-kpi", up=True),
          port_arrow(614, "WorkOrder", "a hardware change a person does", "a-kpi", up=True),
          txt(490, 660, "Human / AI parity: a Person,", "tm", "middle"),
          txt(490, 674, "an Agent and a loop send the", "tm", "middle"),
          txt(490, 688, "same message and get the same", "tm", "middle"),
          txt(490, 702, "receipts, by author id.", "tm", "middle"),
          # the data trunk: offload box -> out of the deployment, the fleet -> cloud store
          line([(612, 1080), (578, 1080), (578, 802), (364, 802)], "a-data"),
          txt(477, 776, "EpisodeUpload", "tb c-data", "middle"),
          txt(477, 792, "carrying a RecordingRef", "tm c-data", "middle"),
          txt(477, 818, "only the windows a trigger kept", "tm", "middle"),
          txt(477, 832, "filtered · rate-capped · resumable", "tm", "middle"),
          txt(562, 950, "DATA crosses every boundary as a port", "tm c-data rot", "middle")]
    for x, y in ((624, 1080), (612, 1080), (597, 1080)):
        s.append(f'<circle cx="{x}" cy="{y}" r="4" class="dot-data"/>')

    # ---- Fleet
    s += [rect(600, 118, 590, 1352, "fr2"), txt(614, 142, "Fleet", "th"), txt(658, 142, "the environment", "t"),
          txt(614, 160, "a System of Deployments and Fleets · decides HOW an update lands", "tm"),
          txt(614, 176, "robot_fleet.Fleet.tick() · never imports the improver", "tc")]
    for i, (title, sub) in enumerate((("RolloutController", "staged, gated, undoable"),
                                      ("Lease service", "one holder, an epoch"),
                                      ("Registry aliases", "move back = rollback"),
                                      ("Upload budget", "UploadTrigger, per day"))):
        x = 612 + i * 143
        s += [rect(x, 188, 137, 54, "bx"), txt(x + 8, 206, title, "tb"), txt(x + 8, 224, sub, "ts")]
    s += [rect(755, 250, 423, 44, "bxd"), txt(765, 268, "Fleet data: receipts ledger · census (who exists, what "
                                              "contract, who is leased)", "ts c-data"),
          txt(765, 284, "upload queue: what each site recorded, kept and sent home (the DATA row)", "ts c-data"),
          line([(680, 242), (680, 348)], "a-ctl"), line([(1010, 348), (1010, 296)], "a-kpi"),
          line([(1125, 348), (1125, 296)], "a-data")]

    # Deployment
    s += [rect(612, 304, 566, 818, "fr3"), txt(624, 326, "Deployment", "th"),
          txt(734, 326, "lk.Deployment = Robot + Scene + Recorder", "tc"),
          txt(1166, 326, "", "tm", "end")]
    for i, (name, cls) in enumerate((("updates", "ctl"), ("user_request", "ctl"), ("user_response", "kpi"),
                                     ("diagnostics", "kpi"), ("logs", "kpi"), ("episodes", "data"))):
        s.append(chip(624 + i * 91.4, 338, 86, name, f"chip chip-{cls}", f"tchip tsm c-{cls}"))
    # Robot
    s += [rect(624, 370, 542, 492, "fr4"), txt(636, 390, "Robot", "th"), txt(684, 390, "= body + mind", "t"),
          txt(1154, 390, "sim ↔ real is swapping the one hw slot", "tm", "end")]
    # body
    s += [rect(634, 402, 232, 450, "fr5"), txt(644, 420, "Body", "tb"), txt(680, 420, "the hw slot", "tm"),
          txt(644, 436, "HardwareInterface(rd, Config)", "tc"),
          txt(644, 452, "one read() / write(); backend picked by", "ts"),
          txt(644, 464, "a frozen config, the code above unchanged", "ts")]
    for i, name in enumerate(("mock", "sim", "real", "attached")):
        s.append(chip(642 + i * 54.5, 472, 51, name, "chip chip-on" if name == "sim" else "chip", "tchip"))
    s.append(txt(644, 512, "SENSORS", "tl"))
    for i, name in enumerate(("RGBD cameras", "Hyperspectral line scan", "Encoders · servo state")):
        s += [rect(642, 518 + i * 34, 216, 28, "bx", 6), txt(652, 536 + i * 34, name, "t")]
    s.append(txt(644, 638, "ACTUATORS", "tl"))
    for i, name in enumerate(("Servo bus → servos", "Conveyor belt", "Lights")):
        s += [rect(642, 644 + i * 34, 216, 28, "bx", 6), txt(652, 662 + i * 34, name, "t")]
    s += [txt(644, 764, "COMPUTE", "tl"), rect(642, 770, 216, 28, "bx", 6),
          txt(652, 788, "Computer (a part with slots)", "t"),
          txt(644, 818, "PartTree: every part is a component", "ts"),
          txt(644, 830, "with read / command / settings ports,", "ts"),
          txt(644, 842, "built from the robot description", "ts")]
    # mind
    s += [rect(876, 402, 280, 450, "fr5"), txt(886, 420, "Mind", "tb"), txt(922, 420, "the mind slot", "tm")]
    mind = [("Perception", "one time step", "object detection · ArUco · HSI oracle"),
            ("World model", "state over time", "marker + object trackers · scan tunnel"),
            ("Policy", "planning: mission › task › skill", "behaviour tree → JointCommandSequence"),
            ("Controllers", "tracking, the fast loop, collision guard", "JTC · sequence runner → ServoCommand")]
    for i, (title, a, b) in enumerate(mind):
        y = 432 + i * 104
        s += [rect(886, y, 260, 78, "bx"), txt(896, y + 20, title, "tb"), txt(896, y + 40, a, "tm"),
              txt(896, y + 58, b, "ts")]
        if i < 3:
            s.append(line([(1016, y + 78), (1016, y + 104)], "a-ink"))
    s += [txt(1024, 527, "Detections", "ts"), txt(1024, 631, "estimated state", "ts"),
          txt(1024, 735, "plan", "ts"),
          line([(858, 549), (872, 549), (872, 471), (886, 471)], "a-ink"),
          line([(886, 783), (872, 783), (872, 675), (858, 675)], "a-ink"),
          ]
    # scene, recorder, edge store, offload
    s += [box(624, 874, 170, 96, "Scene", ["SceneDescription", "the world it is put in", "reset(scenario): sim only"],
              "bx"),
          box(804, 874, 362, 96, "Recorder", ["always-on low-rate log: 2 Hz, images 0.2 Hz",
                                               "RAM ring: last 300 s at full rate, + 5 s after",
                                               "Trigger → Window(before, after) → Event, budget/day"],
              "bxd", "tb c-data", "ts"),
          txt(1156, 892, "the recorder slot", "tm", "end"),
          line([(840, 852), (840, 874)], "a-data dash"), line([(1016, 852), (1016, 874)], "a-data dash"),
          box(624, 982, 542, 58, "Edge store", ["kept windows + the low-rate log, as MCAP, with event labels · "
                                                "Retention(quota, age, fifo | refuse)"], "bxd", "tb c-data", "ts"),
          line([(985, 970), (985, 982)], "a-data"),
          box(624, 1052, 542, 56, "Offload", ["Replication(source=\"edge\", dest=\"company\", filter, priority, "
                                              "max_bytes_per_s) · kept until it is home"],
              "bxd", "tb c-data", "ts"),
          line([(895, 1040), (895, 1052)], "a-data")]

    # child fleet
    s += [rect(612, 1134, 566, 152, "fr3"), txt(624, 1156, "MRF-in-a-box fleet", "tb"),
          txt(748, 1156, "a Fleet inside a Fleet: parent_fleet.child_fleet.deployment", "tm")]
    for i, name in enumerate(("RA", "Vitacore", "North Shore")):
        x = 624 + i * 184
        s += [rect(x, 1168, 174, 106, "bx"), txt(x + 10, 1187, name, "tb"), txt(x + 10, 1204, "robot · scene", "tm"),
              chip(x + 10, 1214, 154, "recorder → edge store", "chip chip-data", "tchip c-data"),
              chip(x + 10, 1240, 154, "offload → company", "chip chip-data", "tchip c-data")]
    # twin fleet
    s += [rect(612, 1298, 566, 160, "fr3 dashed"), txt(624, 1320, "Twin fleet", "tb"),
          txt(696, 1320, "simulation only: the same ports, hw = mock or sim", "tm"),
          txt(624, 1344, "• every rollout's replay stage reads recorded windows by RecordingRef", "t c-data"),
          txt(624, 1364, "• the plan-level mock runs 1,000 picks 4,108 times faster than real time", "t"),
          txt(624, 1384, "• what-if branches of the Ecosystem are scored here, never on the real line", "t"),
          txt(624, 1404, "• a sim run writes the same recording schema as a real one, so the same", "t"),
          txt(634, 1420, "viewer, triggers and dataset export work on both", "t"),
          txt(624, 1444, "• scenario: dep.reset(scenario) sets the world; a sim-only verb", "t")]
    # WHY a drawn border (Zach, 2026-11-30): "the extent of robot sdk actually ends with the fleet. outside of that now
    # we actually need like company-sdk... a different type of language and domain". Drawn last so it sits on top.
    s += [rect(593, 111, 604, 1366, "sdk", 12), rect(606, 101, 318, 20, "sdk-tab", 10),
          txt(765, 115, "ROBOT SDK: the Fleet and everything inside it", "tl c-sdk", "middle"),
          rect(43, 111, 344, 1366, "co", 12), rect(56, 101, 250, 20, "co-tab", 10),
          txt(181, 115, "COMPANY DOMAIN · robot_company", "tl c-co", "middle")]
    return svg(1240, 1510, "".join(s), "Domain map: WasteTycoon, Ecosystem, Company and Fleet, Deployment, Robot body "
                                       "and mind, with the data path at every level")


# ---------------------------------------------------------------------------------------------------- the data path


def data_path() -> str:
    stages = [
        ("Channels", ["every port of every", "component: Out(...)"], "Channel", "built", "like_keras ports"),
        ("Recorder", ["low-rate log, always;", "RAM ring, full rate"], "Fidelity|Retention", "built",
         "data_recorder (.rrd)"),
        ("Triggers", ["a predicate, or two", "models disagreeing"], "Trigger, Window|Event", "part",
         "types built; faults only"),
        ("Edge store", ["kept windows on the", "site's own disk"], "Retention|RecordingRef", "part",
         "files today; ReductStore"),
        ("Offload", ["filter, priority, cap;", "resumable"], "Replication", "prop", "nothing leaves today"),
        ("Cloud store", ["bytes + an index of", "events and labels"], "RecordingRef", "prop",
         "object store + Rerun"),
        ("Dataset", ["versioned sets, kept", "by failure group"], "(export)", "prop", "LeRobot v3"),
        ("Improver", ["reads clips, fits its", "sim, proposes"], "SoftwareUpdate", "part", "toy fleet only"),
    ]
    s = []
    bands = [(20, 138, "ROBOT"), (173, 444, "DEPLOYMENT (the edge)"), (632, 138, "FLEET"), (785, 444, "COMPANY")]
    for x, w, label in bands:
        s += [rect(x, 14, w, 24, "band", 12), txt(x + w / 2, 31, label, "tl", "middle")]
    for i, (title, lines, kind, status, where) in enumerate(stages):
        x = 20 + i * 153
        kinds = kind.split("|")
        s += [box(x, 52, 138, 132, title, lines, "bxd", "tb c-data"), txt(x + 10, 126, kinds[0], "tc"),
              txt(x + 10, 140, kinds[1] if len(kinds) > 1 else "", "tc"),
              chip(x + 10, 154, 118, {"built": "built", "part": "partly built", "prop": "proposed"}[status],
                   f"chip chip-{status}", f"tchip c-{status}"),
              txt(x + 69, 202, where, "ts", "middle")]
        if i < 7:
            s.append(line([(x + 138, 110), (x + 153, 110)], "a-data"))
    s += [line([(1160, 210), (1160, 244), (242, 244), (242, 210)], "a-ctl"),
          txt(700, 236, "what to record is itself an update: a RecordingPolicy rolls out replay → canary → fleet",
              "tb c-ctl", "middle"),
          txt(700, 264, "so a data campaign (\"send me every grasp where the claw closed on nothing\") needs no new "
                        "port, receipt or rollback", "tm", "middle")]
    return svg(1240, 280, "".join(s), "The data path from a port to the improver and back")


# ---------------------------------------------------------------------------------------------------- inner loop


def inner_loop() -> str:
    blocks = [
        ("Sensors", ["cameras, encoders", "hyperspectral line scan"], "body"),
        ("Perception", ["one time step", "detections, markers"], "mind"),
        ("World model", ["integrates over time", "the best state estimate"], "mind"),
        ("Policy", ["planning, never hardware", "tree: mission › task › skill"], "mind"),
        ("Controller", ["tracks the plan", "the fast feedback loop"], "mind"),
        ("Actuators", ["servos, belt, lights", ""], "body"),
    ]
    flows = ["Image, JointState", "Detection3DArray", "state", "JointCommandSequence", "ServoCommand"]
    rulers = ["", "vs sim ground truth", "vs the true state", "state in, plan out", "tracking error", ""]
    s = [rect(214, 20, 812, 176, "fr4"), txt(226, 40, "Mind", "tb"),
         txt(266, 40, "the same code on every backend", "tm")]
    for i, (title, lines, side) in enumerate(blocks):
        x = 20 + i * 204
        s += [box(x, 56, 170, 88, title, lines, "bx" if side == "mind" else "fr5")]
        if rulers[i]:
            s += [txt(x + 10, 132, "ruler: " + rulers[i], "ts c-kpi")]
        if i < 5:
            s += [line([(x + 170, 100), (x + 204, 100)], "a-ink"), txt(x + 187, 166, flows[i], "ts", "middle")]
    s += [rect(20, 226, 1200, 56, "fr5"), txt(34, 248, "Body, behind one HardwareInterface", "tb"),
          txt(34, 268, "read() gives state, write() takes a command; the backend is the only thing that changes",
              "tm")]
    for i, name in enumerate(("mock", "kinematic", "analytical", "MuJoCo", "real", "attached")):
        s.append(chip(640 + i * 96, 244, 90, name, "chip chip-on" if name == "mock" else "chip", "tchip"))
    s += [line([(1125, 144), (1125, 226)], "a-ink"), line([(105, 226), (105, 144)], "a-ink"),
          line([(610, 196), (610, 288)], "a-data dash"),
          line([(1125, 282), (1125, 300), (720, 300)], "a-data dash"),
          rect(520, 288, 200, 26, "bxd", 13), txt(620, 305, "Recorder taps every arrow", "ts c-data", "middle")]
    return svg(1240, 324, "".join(s), "The inner robot loop and the hardware interface swap")


# ---------------------------------------------------------------------------------------------------- descriptions


def description_pipeline() -> str:
    steps = [
        ("CAD + parts", ["Fusion 360 assembly", "sub-assemblies map to", "robotparts SKUs and their", "datasheets"]),
        ("cad2robot", ["cad_exporter: one click to", "URDF / MJCF + meshes", "part types are Python", "dataclasses"]),
        ("rd_nominal", ["RobotDescription:", "what every copy shares", "parts → robot_models types", "(M1 "
                        "datasheet rung)"]),
        ("sim2real", ["RobotTwin", ".from_robot_description(rd)", ".calibrate(): configure →", "fit → tune → "
                      "measure"]),
        ("rd calibrated", ["fitted.to_robot_description", "(rd_nominal): this copy's", "values, with provenance",
                           "gate: tool error ≤ 1 mm"]),
    ]
    s = []
    for i, (title, lines) in enumerate(steps):
        x = 20 + i * 250
        s.append(box(x, 20, 200, 108, title, lines, "bx", "tb", "tm" if i != 3 else "ts"))
        if i < 4:
            s.append(line([(x + 200, 74), (x + 250, 74)], "a-ink"))
    s += [line([(870, 128), (870, 160)], "a-data dash"),
          rect(640, 160, 460, 44, "bxd"),
          txt(652, 178, "calibration runs are recordings too: the same store, the same RecordingRef,", "ts c-data"),
          txt(652, 194, "so a fitted value can always be traced to the run that produced it", "ts c-data"),
          line([(1120, 128), (1120, 226)], "a-ink"),
          txt(1110, 222, "feeds: HardwareInterface.from_robot_description(rd, Config) · the twin · reach · "
                         "collision · PartTree · the headline view", "tm", "end")]
    return svg(1240, 240, "".join(s), "CAD to calibrated robot description")


# ---------------------------------------------------------------------------------------------------- the loop


def improvement_loop() -> str:
    top = [("Fleet runs", ["robots work; every port", "is tapped by a recorder"]),
           ("A trigger fires", ["a window around the event", "is kept at full rate"]),
           ("Offload + dataset", ["the window goes home by", "reference; sets are versioned"])]
    bottom = [("Receipts → KPIs", ["DORA keys + yield:", "did the update move a KPI?"]),
              ("Rollout ladder", ["replay → shadow → canary →", "fleet; swap only at READY"]),
              ("Improver proposes", ["fits its sim from the clips,", "searches, sends an update"])]
    s = []
    for i, (title, lines) in enumerate(top):
        x = 150 + i * 340
        s.append(box(x, 20, 260, 76, title, lines, "bxd" if i else "bx", "tb c-data" if i else "tb"))
        if i < 2:
            s.append(line([(x + 260, 58), (x + 340, 58)], "a-data"))
    for i, (title, lines) in enumerate(bottom):
        x = 150 + i * 340
        s.append(box(x, 150, 260, 76, title, lines, "bx", "tb c-ctl" if i else "tb c-kpi"))
        if i < 2:
            s.append(line([(x + 340, 188), (x + 260, 188)], "a-ctl"))
    s += [line([(960, 96), (960, 150)], "a-data"), line([(280, 150), (280, 96)], "a-kpi"),
          txt(620, 128, "the improver sits OUTSIDE the fleet and touches it only through its input ports", "tm",
              "middle")]
    return svg(1240, 240, "".join(s), "The self-improving loop")


def kpi_chart() -> str:
    """The toy fleet's KPI per tick, from robot_fleet's recorded demo run; empty string when the file is absent."""
    path = ROOT / "robot_fleet" / "reports" / "media" / "demo-run.json"
    if not path.exists():
        return ""
    run = json.loads(path.read_text())
    ticks = [p for p in run["kpi_by_tick"] if p.get("kpi") is not None]
    x0, x1, y0, y1 = 60, 1210, 190, 26
    t_max = ticks[-1]["at"] or 1.0
    px = lambda t: x0 + (x1 - x0) * t / t_max  # noqa: E731
    py = lambda k: y0 + (y1 - y0) * k  # noqa: E731
    points = " ".join(f"{px(p['at']):.1f},{py(p['kpi']):.1f}" for p in ticks)
    s = [line([(x0, y0), (x1, y0)], "a-ink", arrow=False), line([(x0, y0), (x0, y1)], "a-ink", arrow=False)]
    for k in (0.0, 0.5, 1.0):
        s += [txt(x0 - 8, py(k) + 4, f"{k:.1f}", "ts", "end"),
              f'<line x1="{x0}" y1="{py(k)}" x2="{x1}" y2="{py(k)}" class="grid"/>']
    for r in run["rounds"]:
        cls = "tick-ok" if r["outcome"] == "done" else "tick-bad"
        s.append(f'<line x1="{px(r["ended_at"]):.1f}" y1="{y0}" x2="{px(r["ended_at"]):.1f}" y2="{y0 + 8}" '
                 f'class="{cls}"/>')
    s += [f'<polyline points="{points}" class="curve"/>',
          txt(x0, 14, "fleet KPI (share of an episode the cart-pole stays balanced), every tick", "tm"),
          txt(x1, y0 + 26, f"simulated seconds, 0 to {t_max:.0f}", "tm", "end"),
          txt(x0, y0 + 26, "ticks below the axis: an update finished (green: landed, amber: rolled back or refused)",
              "tm")]
    dora = run["dora"]
    first = sum(p["kpi"] for p in ticks[:5]) / 5
    last = sum(p["kpi"] for p in ticks[-5:]) / 5
    caption = (f"Real output of <code>robot_fleet/examples/self_improving_fleet.py</code> (seed {run['seed']}): "
               f"{run['robots']} toy cart-pole robots, {run['episodes']:,} episodes, {run['uploads']} clips uploaded "
               f"by a trigger, {len(run['rounds'])} improvement rounds. Fleet KPI {first:.2f} → {last:.2f}; "
               f"{dora['deployments']} updates landed, {dora['failures']} rolled back, {dora['refused']} refused; "
               f"improvement yield {dora['improvement_yield']:.2f}. Toy robots: this proves the loop closes, not that "
               f"a real arm improves.")
    return (f"<figure>{svg(1240, 224, ''.join(s), 'Toy fleet KPI over time')}"
            f"<figcaption>{caption}</figcaption></figure>")


def timeline() -> str:
    s = [line([(40, 150), (1200, 150)], "a-ink"), txt(40, 176, "main: the one real Ecosystem", "tb")]
    commits = [(120, "Nov 13", "recorder on", "ring + low-rate log"),
               (330, "Nov 15", "like_keras", "ports, systems, deployments"),
               (540, "Nov 29", "fleet black box", "ports, receipts, leases"),
               (750, "Nov 30", "data types", "robot_msgs.data"),
               (960, "next", "offload", "edge store → home"),
               (1130, "later", "V3 on real arms", "data closes the loop")]
    for x, when, what, sub in commits:
        future = when in ("next", "later")
        s += [f'<circle cx="{x}" cy="150" r="6" class="{"dot-open" if future else "dot-ink"}"/>',
              txt(x, 120, what, "tb", "middle"), txt(x, 134, sub, "ts", "middle"),
              txt(x, 196, when, "tm", "middle")]
    s += [f'<path d="M600,150 C660,150 650,60 720,60 L800,60" class="a-ctl dash" fill="none"/>',
          f'<path d="M800,60 C860,60 840,150 898,150" class="a-ctl dash" fill="none" marker-end="url(#m-ctl)"/>',
          txt(750, 48, "sim branch: selective upload on the twin fleet", "ts c-ctl", "middle"),
          txt(866, 96, "merge = the decision", "ts c-ctl"),
          f'<path d="M750,150 C810,150 810,238 880,238 L1010,238" class="a-ctl dash" fill="none"/>',
          txt(945, 228, "sim branch: auto-promote canaries", "ts c-ctl", "middle"),
          txt(1022, 242, "✕ scored worse, discarded", "ts"),
          txt(40, 22, "Schematic. The dated points are real commits; the branches illustrate the rule, they are not "
                      "recorded runs.", "tm")]
    return svg(1240, 260, "".join(s), "One real history line with simulated branches")


# ---------------------------------------------------------------------------------------------------- code


def highlight(code: str) -> str:
    """Python source as HTML spans (comments, strings, keywords, numbers); also proves the block tokenizes."""
    out, row, col = [], 1, 0
    lines = code.splitlines(keepends=True)
    for tok in tokenize.generate_tokens(io.StringIO(code).readline):
        (srow, scol), (erow, ecol) = tok.start, tok.end
        if tok.type in (tokenize.ENDMARKER, tokenize.DEDENT, tokenize.INDENT) and not tok.string.strip():
            continue
        while row < srow:
            out.append(E(lines[row - 1][col:]))
            row, col = row + 1, 0
        out.append(E(lines[row - 1][col:scol]))
        text = tok.string
        cls = {tokenize.COMMENT: "cm", tokenize.STRING: "st", tokenize.NUMBER: "nu"}.get(tok.type)
        if tok.type == tokenize.NAME and keyword.iskeyword(text):
            cls = "kw"
        out.append(f'<span class="{cls}">{E(text)}</span>' if cls else E(text))
        row, col = erow, ecol
    return "".join(out)


def code(source: str) -> str:
    source = source.strip("\n") + "\n"
    compile(source, "<report>", "exec")  # every block is valid Python, even where it is pseudo code
    return f'<pre class="code"><code>{highlight(source)}</code></pre>'


DATA_SNIPPET = '''
from robot_msgs.data import (Channel, Event, Fidelity, RecordingPolicy, Replication,
                             Retention, Trigger, Window, select_windows)

policy = RecordingPolicy(
    channels=(Channel("/arm/joint_state", "sensor/JointState"),
              Channel("/camera/color", "sensor/Image")),
    always=Fidelity(rate_hz=2.0, image_rate_hz=0.2, compression="zstd"),      # the low-rate log
    ring=Retention(max_bytes=8 * 1024**3, max_age_s=300.0, when_full="fifo"),  # the full-rate ring
    triggers=(Trigger(id="claw_closed_on_nothing", when="claw.closed and not claw.holding",
                      window=Window(before_s=10.0, after_s=5.0), budget_per_day=50),),
    offload=(Replication(source="edge", dest="company", max_bytes_per_s=2_000_000,
                         filter="trigger_id == 'claw_closed_on_nothing'", priority=1),),
)
events = [Event("claw_closed_on_nothing", start=100.0, end=101.0, labels={"site": "pilot"}),
          Event("claw_closed_on_nothing", start=108.0, end=109.0),    # a burst: one window
          Event("claw_closed_on_nothing", start=400.0, end=400.5)]
for ref in select_windows(events, policy, store="edge"):              # RecordingRef: never the bytes
    print(ref.store, ref.start, ref.end, f"{ref.duration_s:.1f} s")
'''
DATA_OUTPUT_RECORDED = "edge 90.0 114.0 24.0 s\nedge 390.0 405.5 15.5 s\n"  # robot_msgs@18c611a, 2026-11-30


def run_data_snippet() -> tuple[str, bool]:
    """The snippet's real stdout from robot_msgs' own venv, and whether it ran in this build."""
    python = ROOT / "robot_msgs" / ".venv" / "bin" / "python"
    if python.exists():
        done = subprocess.run([str(python), "-c", DATA_SNIPPET], capture_output=True, text=True, timeout=60)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout, True
    return DATA_OUTPUT_RECORDED, False


PSEUDO = [
    ("5", "WasteTycoon", "proposed wrapper",
     "The market the Ecosystem lives in. Only a few numbers cross this seam: KPIs up, money and priorities down.",
     '''
class WasteTycoon:                                  # proposed: the wastetycoon_agent ladder is cards, not this class
    ecosystem: Ecosystem

    def step(self, market: Market) -> Ledger:
        kpis = self.ecosystem.kpis()               # up: picks/day, uptime, cost per pick
        revenue = market.pays(tonnes_diverted=kpis.tonnes, purity=kpis.purity)
        self.ecosystem.fund(revenue, priorities=market.priorities())   # down: money, priorities
        return Ledger(revenue=revenue, cost=kpis.cost, tonnes=kpis.tonnes)   # the business record
'''),
    ("4", "Ecosystem = Company ⟷ Fleet", "name settled 2026-11-30; the class is proposed, both halves exist",
     "The top level: one fleet and every agent that reads it and improves it. The company's members are people, AI "
     "agents and improver loops; all of them reach the fleet through the same ports, and each update names its author.",
     '''
class Ecosystem(lk.System):                         # proposed class; the name is Zach's (2026-11-30)
    company: Company                                # the agents: decide WHICH update to try. NOT Robot SDK:
                                                    # the company domain (robot_company, later a company-sdk)
    fleet: Fleet                                    # the environment: decides HOW it lands. Robot SDK ends here

    def tick(self) -> None:
        for message in self.company.act(self.observed):   # SoftwareUpdate | HardwareUpdate | ControlSignal | LeaseRequest
            self.fleet.ports.send(message)                # human / AI parity: one door for every member
        self.fleet.tick()
        self.observed = self.fleet.ports.read()     # Receipt, FleetTelemetry, CommsReport, LeaseGrant, EpisodeUpload
        self.store.append(self.observed)            # DATA: the receipts ledger and the uploads, kept forever


class Person: ...                                   # a human developer; may hold a lease on one robot
class Agent: ...                                    # an AI agent; a Vibe Track black-box agent repo is one
class ImproverLoop: ...                             # robot_company (in progress): object detection, hyperspectral
                                                    # oracle, grasping, preventive maintenance


class Company:                                      # proposed box (HR, finance, sales live here too: out of scope)
    members: list[Person | Agent | ImproverLoop]

    def act(self, observed) -> list:
        updates = []
        for member in self.members:
            member.read(observed, self.store)       # DATA: every member reads the same store
            update = member.propose()               # V2: a Person types it. V3: a loop computes it
            if update:
                updates.append(attributed(update, author=member.id))   # every update names its author
        return updates
'''),
    ("3", "Fleet = a System of Deployments and Fleets", "robot_fleet built on toy robots; the lk.System form is "
                                                        "proven in like_keras' tests",
     "A fleet is a grouping, like a System is a grouping of components, so fleets nest. Its services deliver updates; "
     "they never invent them.",
     '''
class Fleet(lk.System):                             # the Slot.many form: like_keras tests/test_slots.py
    members = Slot.many(lk.Deployment, "Fleet")     # named members; a Fleet takes Deployments and Fleets

mrf = Fleet("mrf_in_a_box", members={"ra": ra, "vitacore": vitacore, "north_shore": north_shore})
bam = Fleet("bam", members={"pilot": pilot_cell, "mrf": mrf})
bam.mrf.north_shore.robot.hw.j1                     # one tree: attribute access all the way down

# The black box around it (robot_fleet.ports), exactly as built:
ports.send(SoftwareUpdate(id="u-41", artifact="pick_policy", node="arm.policy", values=new_config,
                          canary_count=2, to="fleet", gate=RegressionGate(tolerance=0.03)))
ports.send(UploadTrigger(id="t-7", when="failure", max_per_tick=2, clip_steps=40))   # DATA: what comes home
fleet.tick()                                        # RolloutController: canary -> fleet, swap at READY, roll back
for record in ports.read():                         # Receipt("u-41", "software_update", "done", ...), EpisodeUpload(...)
    ledger.append(record)                           # DATA: the ledger is the fleet's history
'''),
    ("2", "Deployment = Robot + Scene + Recorder", "built (slots: like_keras A60); nothing fills the recorder slot yet",
     "The stable sub-assembly: one robot in one world, with six declared ports a fleet reads. The recorder is a "
     "component in its own slot, outside the robot.",
     '''
dep = lk.Deployment(
    robot=Robot(hw=hardware, mind=mind),            # the robot slot
    scene=pilot_cell_scene,                         # SceneDescription: the world it is put in
    recorder=RingRecorder(policy),                  # DATA: proposed component; today data_recorder runs beside it
)
dep.updates          # In : software and config updates (and a RecordingPolicy is one)
dep.user_request     # In : what an operator asks          dep.user_response  # Out
dep.diagnostics      # Out: health (DiagnosticRecord)       dep.logs           # Out: LogRecord
dep.episodes         # Out: DATA, recorded runs for training and review

dep.record("run.mcap")                              # built: every edge between groups, as MCAP
dep.reset(scenario)                                 # sim only: the scenario changes, the deployment does not
dep.start()
'''),
    ("1", "Robot = body + mind", "built: like_keras.slot.Robot; Mind as one composite is proposed",
     "Sim to real is swapping the one hw slot. Everything in the mind is the same code on every backend.",
     '''
class Robot(lk.System):                             # like_keras.slot
    hw = Slot(lk.Component)                         # the body: a hardware interface, a twin, a PartTree
    mind = Slot(lk.Component)                       # the software


class Mind(lk.System):                              # proposed composite of boxes that exist one by one
    perception: Perception                          # one time step: Image -> Detection3DArray
    world_model: WorldModel                         # over time: detections + joint state -> estimated state
    policy: Policy                                  # planning: state -> JointCommandSequence (a behaviour tree)
    controller: Controller                          # tracking: plan + state -> ServoCommand, every tick


rd = robot_description("bam_fb_v2")                 # calibrated, from the description pipeline
hw = HardwareInterface.from_robot_description(rd, MockConfig())     # or MujocoConfig(), RealConfig(...)
run = run_sequence(hw, plan)                        # robot_msgs.control: the one runner; a skill only returns a plan
'''),
    ("0", "Component", "built: like_keras contract v0",
     "The leaf: typed ports in and out, wired from outside. A recorder is just one more component whose inputs are "
     "everyone else's outputs.",
     '''
class PickPlanner(lk.Component):
    target = lk.In(PickTarget, queue=8)             # forward runs once per target
    state = lk.In(ServoState, stale=0.1)            # the latest; None if older than 0.1 s
    trajectory = lk.Out(JointTrajectory)

    def forward(self, target, state):
        if state is None:
            return None
        return plan_pick(target, start=state.joint_state())    # returning is sending


class RingRecorder(lk.Component):                   # proposed: data_recorder's ring behind a like_keras port
    def __init__(self, policy: RecordingPolicy): ...
    def on_message(self, channel, message):         # every tapped Out lands here
        self.low_rate.offer(channel, message)       # policy.always: 2 Hz, images 0.2 Hz
        self.ring.push(channel, message)            # policy.ring: the last 300 s at full rate
    def on_event(self, event: Event):               # a Trigger held
        for ref in select_windows([event], self.policy, store="edge"):
            self.edge_store.keep(ref)               # a RecordingRef; Replication takes it home later
'''),
]


# ---------------------------------------------------------------------------------------------------- tables


def table(head, rows, cls=""):
    out = [f'<div class="scroll"><table class="{cls}"><thead><tr>'] + [f"<th>{h}</th>" for h in head]
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def badge(kind: str) -> str:
    label = {"built": "built", "part": "partly built", "prop": "proposed"}[kind]
    return f'<span class="badge b-{kind}">{label}</span>'


LEVEL_DATA = [
    ("Component / part", "every <code>Out</code> port is a channel", "nothing itself", "its messages, to the recorder",
     "the recorder"),
    ("Robot (body + mind)", "joint state, commands, images, detections, plans, controller status",
     "nothing itself", "all of it, tapped",
     "RobotDx (health), the recorder"),
    ("Deployment", "low-rate log always (2 Hz, images 0.2 Hz); a 300 s full-rate ring in RAM; a window per trigger",
     "edge store: the log (5 GiB cap) and the kept windows (20 GiB ceiling that refuses, never deletes)",
     "kept windows by <code>RecordingRef</code>, filtered and rate-capped; diagnostics; logs",
     "the operator (Rerun, live and replay), the fleet"),
    ("Fleet", "one <code>Receipt</code> trail per input; telemetry every tick; the census",
     "the receipts ledger; registry versions and alias moves; the upload queue and its budget",
     "receipts, KPIs, health roll-up, uploads", "the rollout controller's gates, the company"),
    ("Company", "which update was tried, why, and what it did to the KPI",
     "the cloud store and its index; versioned datasets; descriptions and calibrations in git",
     "updates back down; KPIs up to the business", "the loops, the agents, the people, the scoreboard"),
    ("WasteTycoon", "tonnes, purity, revenue, cost per tonne", "the business ledger", "priorities and money down",
     "the customer dashboard, planning"),
]

BACKENDS = [
    ("mock", "<code>sim2real MockConfig</code>", "state = command; jumps its clock to where a plan ends; outcomes and "
     "faults can be injected", "4,108 × real time on 1,000 picks (measured)", "behaviour: trees, skills, a whole shift"),
    ("kinematic", "<code>KinematicConfig</code>", "state follows command, tick by tick", "52.5 × real time (measured)",
     "plans and controllers without dynamics"),
    ("analytical", "<code>AnalyticalConfig</code>", "closed-form joint models (friction, inertia)", "",
     "tuning, system identification"),
    ("MuJoCo", "<code>MujocoConfig</code>, <code>MjcfConfig</code>", "physics and contact, with hidden ground truth",
     "", "grasping, collision, calibration against a sealed truth"),
    ("real", "<code>RealConfig</code>", "the guarded board stack: bus lock, lease, preflight", "1 ×",
     "the rig, after the same code passed in sim"),
    ("attached", "<code>RemoteConfig</code> / <code>AttachedBackend</code>", "a pipe to an always-on core that already "
     "owns the hardware", "the core's rate", "scripts and leased developers"),
]

STOCK = [
    ("Message types", "ROS message shapes (geometry, sensor, trajectory, vision, diagnostics)",
     "<code>robot_msgs</code>: the same shapes as frozen dataclasses, with the functions between them"),
    ("Dataflow between components", "dora-rs 0.5; Arrow C Data layout on the wire; in-process threads",
     "<code>like_keras</code>: one stable API over both backends"),
    ("Durable recording format", "MCAP", "<code>like_keras.record</code> writer and <code>replay</code>"),
    ("Live viewer and query", "Rerun (viewer, dataframes, catalog)",
     "<code>robot_msg_viz</code> blueprints; <code>data_recorder</code>'s schema"),
    ("Ring buffer + trigger design", "rosbag2 snapshot mode; NVIDIA Isaac ROS data recorder's look-back window",
     "<code>data_recorder</code> RingConfig / LowRateConfig (the same design, already running)"),
    ("Edge store and offload", "ReductStore: FIFO quota, label-conditional replication, pre/post windows",
     "the intent types in <code>robot_msgs.data</code>; adopt at the first remote site"),
    ("Cloud store", "object storage, or self-hosted ReductStore; the ZFS archive pool as the stand-in", "nothing"),
    ("Event and trigger vocabulary", "Roboto AI (events, actions, triggers, collections); Tesla's data engine",
     "<code>Trigger</code>, <code>Event</code>, <code>select_windows</code> and the two BAM triggers"),
    ("Training dataset", "LeRobot dataset v3", "an exporter from kept windows"),
    ("Experiment summaries and model registry", "Weights &amp; Biases (summary scalars, artifact aliases)",
     "<code>ModelRegistry</code> protocol; <code>LocalRegistry</code>, <code>WandbRegistry</code>"),
    ("Delivering an update to a device", "balena; Argo Rollouts' progressive-delivery shape",
     "<code>RolloutController</code>; <code>BalenaAdapter</code>"),
    ("Is the loop fast and useful?", "DORA four keys", "<code>dora_keys(receipts)</code> + improvement yield"),
    ("Lending a robot to a developer", "Boston Dynamics' lease service (a fencing epoch)",
     "<code>LeaseRequest</code> / <code>LeaseGrant.epoch</code>"),
    ("Behaviour", "BehaviorTree.CPP v4 XML, Groot2; py_trees' mocked outcomes", "<code>robot_bt</code> stock leaves "
     "and subtrees; <code>robot_skills</code>"),
    ("Simulation", "MuJoCo; ros2_control's mock hardware (state = command)",
     "<code>sim2real.hardware</code> backend configs"),
    ("Motion and control", "Ruckig, TOPP-RA; ros2_control's joint trajectory controller semantics",
     "<code>robot_trajectories</code>, <code>robot_controllers</code>"),
    ("Health", "ROS DiagnosticStatus shape", "<code>robot_diagnostics</code> (RobotDx) checks and roll-ups"),
    ("Geometry", "Fusion 360; URDF / MJCF; yourdfpy; viser", "<code>cad_exporter</code>; the headline view"),
    ("The top-level shape", "Beer's Viable System Model; Kubernetes label selectors; event sourcing; git history "
     "and branches", "the names: Ecosystem, Company, Fleet, Deployment"),
]


def built_rows():
    return [
        ("Message types, incl. HardwareInterface and run_sequence", "robot_msgs/src/robot_msgs/control", badge("built"),
         at("robot_msgs", "src/robot_msgs/control")),
        ("Data-management types: Channel, Fidelity, Retention, Window, Trigger, Event, RecordingRef, Replication, "
         "RecordingPolicy, select_windows", "robot_msgs/src/robot_msgs/data", badge("built"),
         at("robot_msgs", "src/robot_msgs/data")),
        ("Component, In, Out, System (contract v0), two backends", "like_keras/src/like_keras, docs/CONTRACT.md",
         badge("built"), at("like_keras", "src/like_keras/component.py")),
        ("Deployment is a System with six declared ports", "like_keras/src/like_keras/deployment.py", badge("built"),
         at("like_keras", "src/like_keras/deployment.py")),
        ("Typed slots: Robot(hw, mind), Deployment(robot, scene, recorder), Fleet = Slot.many",
         "like_keras/src/like_keras/slot.py, tests/test_slots.py",
         badge("built") + " a shipped <code>Fleet</code> class is not: the form is proven in the tests",
         at("like_keras", "src/like_keras/slot.py")),
        ("MCAP recording and replay of a deployment's ports", "like_keras/src/like_keras/record.py", badge("built"),
         at("like_keras", "src/like_keras/record.py")),
        ("A robot part is a component; the hardware interface is a tree of parts", "like_keras/src/like_keras/part.py",
         badge("built"), at("like_keras", "src/like_keras/part.py")),
        ("Attached hardware interface (always-on core, write lease)", "like_keras/src/like_keras/hardware_interface.py",
         badge("built"), at("like_keras", "src/like_keras/hardware_interface.py")),
        ("Backend configs: mock, kinematic, analytical, MuJoCo, real, remote", "sim2real/src/sim2real/hardware",
         badge("built"), at("sim2real", "src/sim2real/hardware")),
        ("RobotTwin, .calibrate(), to_robot_description(rd_nominal)", "sim2real/src/sim2real/twin.py", badge("built"),
         at("sim2real", "src/sim2real/twin.py")),
        ("Computer as a part with slots, and its twin", "robotparts/computer_twin", badge("built"),
         at("robotparts", "computer_twin")),
        ("CAD to robot description", "cad2robot (cad_exporter)", badge("built"), at("cad2robot")),
        ("Behaviour-tree leaves, subtrees, simulated clock", "robot_bt/src", badge("built"), at("robot_bt", "src")),
        ("Skills as pure plan builders (home, recover, calibrate, pick and place)", "robot_skills/src", badge("built"),
         at("robot_skills", "src")),
        ("Health checks and roll-ups (RobotDx)", "robot_diagnostics/src", badge("built"),
         at("robot_diagnostics", "src")),
        ("Fleet black box: ports, receipts, leases with an epoch, upload trigger", "robot_fleet/src/robot_fleet/ports.py",
         badge("built") + " on toy cart-poles", at("robot_fleet", "src/robot_fleet/ports.py")),
        ("RolloutController, registry aliases, rollback", "robot_fleet/src/robot_fleet/controller.py", badge("built"),
         at("robot_fleet", "src/robot_fleet/controller.py")),
        ("Improver outside the fleet; DORA keys from receipts", "robot_fleet/src/fleet_improver, src/robot_fleet/dora.py",
         badge("built") + " on toy cart-poles", at("robot_fleet", "src/fleet_improver")),
        ("Live recorder: 300 s ring, 5 s post-roll, 2 Hz low-rate log, dump ceiling",
         "data_recorder/src/data_recorder/config.py", badge("built") + " runs as a service; writes .rrd",
         at("data_recorder", "src/data_recorder/config.py")),
        ("Headline view: fleet of fleets down to code", "robot_sdk/headline", badge("built"),
         at("robot_sdk", "headline")),
        ("Economics ladder above the fleet", "wastetycoon_agent", badge("part") + " cards and a ladder, not a System",
         at("wastetycoon_agent")),
        ("data_recorder and robot_fleet adopt robot_msgs.data; EpisodeUpload carries a RecordingRef, not the clip",
         "data_recorder, robot_fleet", badge("prop"), "—"),
        ("Recorder as a like_keras component in the Deployment's recorder slot", "like_keras + data_recorder",
         badge("prop") + " the slot exists, nothing fills it", "—"),
        ("BAM triggers: claw closed on nothing; hyperspectral and RGB disagree", "pilot cell", badge("prop"), "—"),
        ("Edge store with quota and labels; offload off the machine", "ReductStore at the first remote site",
         badge("prop") + " nothing leaves the machine today", "—"),
        ("Cloud store, index and query; LeRobot export", "company side", badge("prop"), "—"),
        ("Company members: about 60 Vibe Track black-box agent repos, each one box with a ruler", "~/…_agent (blackbox_agent "
         "format)", badge("built") + " as repos; not yet typed as <code>Agent</code> members", at("blackbox_agent")),
        ("The company domain as its own package, outside Robot SDK (a company-sdk later)", "robot_company",
         badge("part") + " in progress in another session; no commit yet", "—"),
        ("Improver loops: object detection, hyperspectral oracle, grasping, preventive maintenance", "robot_company",
         badge("part") + " in progress in another session; no commit yet", "—"),
        ("Ecosystem, Company, Person and Agent as named types; every update attributed to its author; rollouts targeted by a selector (<code>site=…</code>)",
         "like_keras + robot_fleet", badge("prop"), "—"),
        ("Headline view: Ecosystem frame, DATA row, Health and Performance overlays", "robot_sdk/headline",
         badge("prop"), "—"),
        ("The loop on real arms (V3)", "pilot cell", badge("prop") + " proven on toy robots only", "—"),
    ]


# ---------------------------------------------------------------------------------------------------- screenshots

SHOTS = [
    ("fleet", "robot_sdk/reports/media/headline/level-02-fleet.png",
     "The headline view at the fleet level (robot_sdk/headline): the fleet's ports along the top and bottom, the "
     "sense / decide / act card, and the three sites as parts. The DATA row and the Ecosystem frame around it are "
     "the next additions."),
    ("arm", "robot_sdk/reports/media/headline/level-07-arm.png",
     "The same view at the arm: a like_keras System traced live. Camera recorder, joint trace and logger are already "
     "components beside the detector, policy and controller."),
    ("recorder", "data_recorder/docs/media/01_live_view_real_arm.jpg",
     "data_recorder's live Rerun view of the real arm (Nov 13): joints, device voltage, temperature, mode and "
     "faults, logged under one schema that a sim run also writes."),
    ("pendulum", "like_keras/reports/media/lk-pendulum-always-on-2026-11-28/viewer-still.png",
     "An always-on like_keras core on the one-joint rack (Nov 28): commanded against measured position, velocity "
     "and torque, with the event log, streamed while scripts attach and leave."),
]


def screenshots() -> dict[str, str]:
    """Each available screenshot as a <figure>, downscaled so all of them fit the data-URI budget."""
    try:
        from PIL import Image
    except ImportError:
        return {}
    found = [(key, ROOT / rel, caption) for key, rel, caption in SHOTS if (ROOT / rel).exists()]
    for width, quality in ((1000, 62), (960, 55), (900, 48), (820, 42), (720, 38)):
        encoded = {}
        for key, path, caption in found:
            image = Image.open(path).convert("RGB")
            image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=quality, optimize=True)
            encoded[key] = (base64.b64encode(buffer.getvalue()).decode(), caption)
        if sum(len(data) for data, _ in encoded.values()) <= DATA_URI_BUDGET:
            break
    return {key: (f'<figure><img alt="{E(caption)}" src="data:image/jpeg;base64,{data}">'
                  f"<figcaption>{E(caption)}</figcaption></figure>") for key, (data, caption) in encoded.items()}


# ---------------------------------------------------------------------------------------------------- page

CSS = """
:root{--bg:#f5f6f8;--card:#fff;--ink:#1b2230;--mute:#5a6575;--line:#d3d9e2;--soft:#eef1f5;
--ctl:#6246d6;--data:#0a8576;--kpi:#2467d1;--warn:#a86400;--ok:#1c8748;--datab:#e6f5f2;--codebg:#f3f5f8}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1218;--card:#161b23;--ink:#e7ebf1;
--mute:#9aa6b6;--line:#2b3441;--soft:#1c232d;--ctl:#a594ff;--data:#45cdbb;--kpi:#74acff;--warn:#e3a548;--ok:#52c990;
--datab:#12302c;--codebg:#11161d}}
:root[data-theme="dark"]{--bg:#0e1218;--card:#161b23;--ink:#e7ebf1;--mute:#9aa6b6;--line:#2b3441;--soft:#1c232d;
--ctl:#a594ff;--data:#45cdbb;--kpi:#74acff;--warn:#e3a548;--ok:#52c990;--datab:#12302c;--codebg:#11161d}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1290px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:30px;line-height:1.2;margin:0 0 6px}
h2{font-size:22px;margin:54px 0 6px;padding-top:10px;border-top:1px solid var(--line)}
h3{font-size:16px;margin:26px 0 6px}
p{margin:8px 0;max-width:86ch}
.lede{font-size:17px;max-width:92ch}
.sub{color:var(--mute);margin:0 0 18px}
code{font:12.5px/1.4 ui-monospace,"SF Mono",Menlo,Consolas,monospace;background:var(--soft);padding:1px 4px;
border-radius:4px}
nav{display:flex;flex-wrap:wrap;gap:6px 8px;margin:18px 0 6px;font-size:13px}
nav a{color:var(--ink);text-decoration:none;border:1px solid var(--line);background:var(--card);border-radius:999px;
padding:3px 11px}
nav a:hover{border-color:var(--kpi)}
.verdict{background:var(--card);border:1px solid var(--line);border-left:5px solid var(--data);border-radius:10px;
padding:16px 20px;margin:18px 0}
.verdict ul{margin:8px 0 0;padding-left:20px}
.verdict li{margin:5px 0}
.stack{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0}
.stack div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.stack b{display:block}
.stack span{color:var(--mute);font-size:13px}
.stack i{font-style:normal;color:var(--data);font-size:13px;display:block;margin-top:4px}
.scroll{overflow-x:auto;margin:12px 0;border:1px solid var(--line);border-radius:12px;background:var(--card)}
.scroll svg{display:block}
figure{margin:16px 0}
figure img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:10px;display:block}
figcaption{color:var(--mute);font-size:13px;margin-top:6px;max-width:100ch}
.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--mute);margin:8px 0}
.legend i{display:inline-block;width:22px;height:0;border-top:3px solid;vertical-align:middle;margin-right:6px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid var(--line)}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mute);background:var(--soft)}
tr:last-child td{border-bottom:0}
.badge{display:inline-block;font-size:11.5px;font-weight:600;border-radius:999px;padding:1px 9px;border:1px solid;
white-space:nowrap}
.b-built{color:var(--ok)}.b-part{color:var(--warn)}.b-prop{color:var(--mute)}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:10px 0;padding:0 14px}
summary{cursor:pointer;padding:11px 0;font-weight:600}
summary small{font-weight:400;color:var(--mute);margin-left:8px}
summary .lv{display:inline-block;min-width:22px;text-align:center;border:1px solid var(--line);border-radius:6px;
margin-right:8px;font-size:12px;color:var(--mute)}
pre.code{background:var(--codebg);border:1px solid var(--line);border-radius:8px;padding:12px 14px;overflow-x:auto;
font:12.5px/1.5 ui-monospace,"SF Mono",Menlo,Consolas,monospace;margin:8px 0 14px}
pre.code code{background:none;padding:0;font:inherit}
.tsm{font-size:9.8px}.kw{color:var(--ctl)}.st{color:var(--ok)}.cm{color:var(--mute);font-style:italic}.nu{color:var(--kpi)}
pre.out{background:var(--soft);border-left:3px solid var(--data);border-radius:6px;padding:8px 12px;
font:12.5px/1.5 ui-monospace,Menlo,monospace;margin:-6px 0 14px}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:14px 0}
.cards div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.cards b{font-size:15px}.cards p{font-size:13.5px;margin:6px 0 0}
.now{border-color:var(--data)!important;box-shadow:inset 0 3px 0 var(--data)}
.theme{position:fixed;top:12px;right:14px;border:1px solid var(--line);background:var(--card);color:var(--ink);
border-radius:999px;padding:4px 12px;font:13px system-ui;cursor:pointer}
@media (max-width:820px){.stack{grid-template-columns:1fr 1fr}.two,.cards{grid-template-columns:1fr}main{padding:20px 16px 60px}}
/* svg */
svg text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink)}
.th{font-size:15px;font-weight:700}.tb{font-size:12.5px;font-weight:650}.t{font-size:12px}
.tm{font-size:11.5px;fill:var(--mute)}.ts{font-size:10.8px;fill:var(--mute)}
.tl{font-size:10px;font-weight:700;letter-spacing:.08em;fill:var(--mute)}
.tc{font-size:11px;font-family:ui-monospace,Menlo,Consolas,monospace;fill:var(--mute)}
.tchip{font-size:10.5px;font-weight:600}
svg text.c-ctl{fill:var(--ctl)}svg text.c-data{fill:var(--data)}svg text.c-kpi{fill:var(--kpi)}
svg text.c-built{fill:var(--ok)}svg text.c-part{fill:var(--warn)}svg text.c-prop{fill:var(--mute)}
.rot{transform-box:fill-box;transform-origin:center;transform:rotate(-90deg)}
.rot2{transform-box:fill-box;transform-origin:center;transform:rotate(-90deg)}
.fr0{fill:var(--bg);stroke:var(--line);stroke-width:1.5}.fr1{fill:var(--card);stroke:var(--line);stroke-width:1.5}
.fr2{fill:var(--bg);stroke:var(--line);stroke-width:1.5}.fr3{fill:var(--card);stroke:var(--line);stroke-width:1.5}
.fr4{fill:var(--bg);stroke:var(--line)}.fr5{fill:var(--soft);stroke:var(--line)}
.dashed{stroke-dasharray:6 5}
.sdk{fill:none;stroke:var(--ink);stroke-width:2.6}.sdk-tab{fill:var(--ink);stroke:none}svg text.c-sdk{fill:var(--card)}
.co{fill:none;stroke:var(--warn);stroke-width:2.2;stroke-dasharray:9 5}.co-tab{fill:var(--card);stroke:var(--warn)}svg text.c-co{fill:var(--warn)}
.frd{fill:var(--datab);stroke:var(--data);stroke-opacity:.45}
.bx{fill:var(--card);stroke:var(--line)}.bxd{fill:var(--datab);stroke:var(--data);stroke-opacity:.6}
.band{fill:var(--soft);stroke:var(--line)}
.chip{fill:var(--card);stroke:var(--line)}.chip-on{stroke:var(--ink);stroke-width:1.6}
.chip-ctl{stroke:var(--ctl)}.chip-kpi{stroke:var(--kpi)}.chip-data{stroke:var(--data);fill:var(--datab)}
.chip-built{stroke:var(--ok)}.chip-part{stroke:var(--warn)}.chip-prop{stroke:var(--mute);stroke-dasharray:3 3}
.a-ink{stroke:var(--mute);stroke-width:1.4}.a-ctl{stroke:var(--ctl);stroke-width:1.8}
.a-data{stroke:var(--data);stroke-width:2}.a-kpi{stroke:var(--kpi);stroke-width:1.8}
.dash{stroke-dasharray:5 4}
.mk-ink{fill:var(--mute)}.mk-ctl{fill:var(--ctl)}.mk-data{fill:var(--data)}.mk-kpi{fill:var(--kpi)}
.dot-data{fill:var(--data);stroke:var(--card);stroke-width:1.5}
.dot-ink{fill:var(--ink)}.dot-open{fill:var(--card);stroke:var(--ink);stroke-width:1.8}
.grid{stroke:var(--line);stroke-width:1}.curve{fill:none;stroke:var(--data);stroke-width:2}
.tick-ok{stroke:var(--ok);stroke-width:2.5}.tick-bad{stroke:var(--warn);stroke-width:2.5}
"""

JS = """
(function(){var r=document.documentElement,k='robotics-approach-theme',v=null;
try{v=localStorage.getItem(k)}catch(e){}
if(location.hash==='#dark'||location.hash==='#light'){v=location.hash.slice(1)}
if(v){r.setAttribute('data-theme',v)}
document.getElementById('theme').addEventListener('click',function(){
var dark=r.getAttribute('data-theme')?r.getAttribute('data-theme')==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
var next=dark?'light':'dark';r.setAttribute('data-theme',next);try{localStorage.setItem(k,next)}catch(e){}});})();
"""


def main() -> None:
    shots = screenshots()
    output, ran = run_data_snippet()
    built = built_rows()
    fig = lambda key: shots.get(key, "")  # noqa: E731

    pseudo = []
    for i, (level, title, status, blurb, source) in enumerate(PSEUDO):
        pseudo.append(f'<details{" open" if i in (1, 2, 3, 4) else ""}><summary><span class="lv">{level}</span>{E(title)}'
                      f"<small>{E(status)}</small></summary><p>{E(blurb)}</p>{code(source)}</details>")
    ran_note = ("run by this build in robot_msgs' own environment" if ran
                else "recorded from robot_msgs@18c611a (its environment was not available to this build)")

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Robotics Approach</title><style>{CSS}</style></head><body>{MARKERS}
<button class="theme" id="theme" type="button">light / dark</button>
<main>
<h1>The whole robotics approach, in one place</h1>
<p class="sub">2026-11-30 · the top-level thinking from the market down to a servo, with where the data is recorded
and kept at every level · built by <code>docs/build_robotics_approach_report.py</code> at robot_sdk@{E(sha("robot_sdk"))}</p>

<div class="verdict">
<p class="lede"><b>The stack is one shape repeated: a black box with typed ports, nested from the market down to a
servo, with a recorder at every level.</b> It is built and running through the fleet level on toy robots and through
the robot level on the real arm; the data path is typed end to end but nothing leaves the machine yet.</p>
<ul>
<li><b>Four nested levels.</b> WasteTycoon › Ecosystem (Company ⟷ Fleet) › Fleet (Deployments and Fleets) ›
Deployment = Robot (body + mind) + Scene.</li>
<li><b>Robot SDK ends at the Fleet.</b> Fleet › Deployment › Robot › parts is Robot SDK. The company around it
(people, AI agents, improver loops) is a different domain, for now in <code>robot_company</code>.</li>
<li><b>The same ports at every boundary.</b> In: software update, hardware update, control, lease. Out: receipts,
KPIs, health, data. A person and the automatic loop send the same messages.</li>
<li><b>Simulation is the ruler.</b> One hardware interface, six backends; the mind's code does not change. The
plan-level mock runs 1,000 picks 4,108 times faster than real time.</li>
<li><b>Data: the recorder runs, the vocabulary landed today, the path home is missing.</b> A 300 s full-rate ring and
a 2 Hz log run as a service; <code>robot_msgs.data</code> names what to record, keep and offload; no edge store,
offload or dataset export exists.</li>
<li><b>The self-improving loop closes on toy robots, not yet on real ones.</b> The improver sits outside the fleet
and reaches it only through its input ports.</li>
</ul></div>

<div class="stack">
<div><b>WasteTycoon</b><span>market, customers, money</span><i>data: the business ledger</i></div>
<div><b>Ecosystem</b><span>Company ⟷ Fleet, the outer loop</span><i>data: cloud store, datasets, receipts</i></div>
<div><b>Fleet</b><span>a System of Deployments and Fleets</span><i>data: ledger, census, upload budget</i></div>
<div><b>Deployment</b><span>Robot (body + mind) + Scene</span><i>data: recorder, edge store, offload</i></div>
</div>

<nav><a href="#map">Domain map</a><a href="#data">Data at every level</a><a href="#code">In Python</a>
<a href="#loop">Inner loop</a><a href="#desc">Descriptions</a><a href="#improve">Self-improving loop</a>
<a href="#stock">Stock parts</a><a href="#built">Built vs proposed</a><a href="#next">What is left</a></nav>

<h2 id="map">1 · The domain map</h2>
<p>Read it from the outside in. Every frame is a black box; the labelled arrows between Company and Fleet are the
only way in or out, and the same six ports repeat on every Deployment. Teal is data being recorded, kept or sent
home.</p>
<div class="legend"><span><i style="color:var(--ctl)"></i>updates, control, lease (in)</span>
<span><i style="color:var(--kpi)"></i>receipts, KPIs, health (out)</span>
<span><i style="color:var(--data)"></i>data: recording, storage, offload</span>
<span><i style="color:var(--mute)"></i>the robot's own loop</span>
<span><i style="color:var(--ink)"></i>where Robot SDK ends</span>
<span><i style="color:var(--warn);border-top-style:dashed"></i>the company domain</span></div>
<p><b>Robot SDK ends at the Fleet.</b> The Fleet and everything inside it (Deployment, Robot, parts) is one language:
ports, messages, descriptions. Outside it is a different domain, a company that works on robots and whose data is
all robot data. For now that lives in <code>robot_company</code> (in progress); it may become its own company-sdk.
The Fleet's ports are the whole seam between the two.</p>
{domain_map()}
{fig("fleet")}{fig("arm")}

<h2 id="data">2 · Data recording and storage, at every level</h2>
<p>The strategy has been the same for over a year: one recorder that is always on at low fidelity, keeps the recent
past at full fidelity in memory, and saves a window when something triggers it. The left half exists; the right half
is typed and waiting for its first remote site.</p>
{data_path()}
{table(["Level", "What is recorded", "What is kept there", "What goes up", "Who reads it"],
       [(f"<b>{a}</b>", b, c, d, e) for a, b, c, d, e in LEVEL_DATA])}
<h3>The recording policy is a value, and it runs</h3>
<p>What a site records, keeps and offloads is one frozen value, so changing it ships like any other update. This
block is real code against <code>robot_msgs.data</code>; the output under it was {ran_note}.</p>
{code(DATA_SNIPPET)}<pre class="out">{E(output.rstrip())}</pre>
<p>Three events became two windows: the two close together merged into one 24 s window (10 s before, 5 s after), and
each returned value is a reference into the edge store, never the bytes.</p>
{fig("recorder")}

<h2 id="code">3 · The same model in Python</h2>
<p>One block per level, outermost first. Class names are the real ones where they exist; anything marked proposed
does not exist yet. Every block is valid Python, but only the recording-policy block above is run.</p>
{"".join(pseudo)}

<h2 id="loop">4 · The inner robot loop, and the one switch</h2>
<p>Sensing at a single time step is perception; anything that integrates over time is the world model. The policy is
planning and never touches hardware; the controller tracks the plan. Each block has its own ruler, so each can be
improved alone, in simulation, before the arm is involved.</p>
{inner_loop()}
{table(["Backend", "Config", "What it is", "Speed", "Used for"],
       [(f"<b>{a}</b>", b, c, d, e) for a, b, c, d, e in BACKENDS])}
<p>Speeds are from hardware_interface_agent's mock-backend analysis (2026-11-30): the same tree and skills on both
backends gave the same outcomes, with every duration within 0.76 %. A year in a minute is not reached at this
level; the measurement supports about 30 days of picks in 11 minutes.</p>
{fig("pendulum")}

<h2 id="desc">5 · Where the robot description comes from</h2>
<p>The body starts as CAD and ends as a calibrated description of this exact copy. The nominal description is what
every copy shares; calibration writes only what differs.</p>
{description_pipeline()}

<h2 id="improve">6 · The self-improving loop and its maturity</h2>
<p>Success is a system that gets better on its own. The fleet only accepts inputs and reports outputs; whatever
generates updates lives outside it, in the company: a Person, an Agent or an improver loop. The fleet does not
change when one replaces another; the ledger records who sent each update.</p>
{improvement_loop()}
{kpi_chart()}
<div class="cards">
<div><b>V1 · open loop</b><p>No improvement. The system runs as shipped; data is recorded but nothing reads it.</p></div>
<div class="now"><b>V2 · humans close the loop</b><p>Engineers and coding agents read the data and push updates by
hand. <b>This is where the real robots are today.</b></p></div>
<div><b>V3 · data closes the loop</b><p>Triggers, uploads, training and rollouts run without a person. Running on
toy robots; the number that says which version you are on is improvements shipped per week and the share with no
human.</p></div>
</div>
<h3>Versioning the top level</h3>
<p>The real Ecosystem has one line of history, like a note's version history: each change is tied to the last one.
Alternatives are branches that only ever run in simulation; merging one into the main line is the decision.</p>
{timeline()}

<h2 id="stock">7 · Stock parts</h2>
<p>Each element, the off-the-shelf part it uses, and the smallest piece that is ours.</p>
{table(["Element", "Stock part", "Ours"], [(f"<b>{a}</b>", b, c) for a, b, c in STOCK])}

<h2 id="built">8 · What is built and what is proposed</h2>
<p>Each sha is the last commit touching that path, read by <code>git log</code> when this page was built.</p>
{table(["Piece", "Where", "Status", "Commit"], [(a, f"<code>{E(b)}</code>" if "/" in b else E(b), c, d)
                                                for a, b, c, d in built])}

<h2 id="next">9 · What is left</h2>
<h3>Next, in order</h3>
<ul>
<li>Ship a <code>Fleet</code> class on the typed slots (they landed today; the fleet form exists only in tests),
and put robot_fleet's black box around it.</li>
<li>Make <code>data_recorder</code> and <code>robot_fleet</code> speak <code>robot_msgs.data</code>, and have
<code>EpisodeUpload</code> carry a <code>RecordingRef</code>. Do this before a real camera flows through it.</li>
<li>Fill the Deployment's recorder slot with the recorder as a component.</li>
<li>Offload: files first on the workstation, the edge store at the first remote site.</li>
<li>Add the Ecosystem frame, the DATA row, and the Health and Performance overlays to the headline view.</li>
</ul>
<h3>Two calls that are yours, with the default taken if you say nothing</h3>
{table(["Question", "Default"], [
    ("The durable format for what is kept", "MCAP for kept data; <code>.rrd</code> only for live viewing"),
    ("The edge store", "ReductStore from the first remote site; plain files until then"),
])}
<p>Settled today: the top level is the <b>Ecosystem</b> (Company ⟷ Fleet), because nothing smaller names all the
agents around the fleet and the interactions between them.</p>
<h3>Sources</h3>
<p>Vault notes "The Outside View: Data Flow, the Company Black Box and the Top Level (2026-11-30)" and "Fleet Black
Box and the Self-Improvement Loop (2026-11-29)"; the Nov 30 daily note; the repos named in section 8, read at the
commits shown.</p>
</main><script>{JS}</script></body></html>
"""
    OUT.write_text(page)
    uris = sum(len(shots[key]) for key in shots)
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB; {len(shots)} screenshots, {uris / 1024:.0f} KB inline; "
          f"snippet {'ran' if ran else 'recorded'})")


if __name__ == "__main__":
    main()
