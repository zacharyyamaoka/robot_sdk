"""The headline view's ground truth: every zoom level, from the fleet of fleets down to one callback's code, as frozen
dataclasses. `python hierarchy.py` writes data/hierarchy.json; the page (blocks) and serve.py (3D) both read only that.

    uv run --directory /home/bam/robot_sdk/headline python hierarchy.py

Where each level's facts come from (`Level.provenance` carries it into the page):

- fleets and deployments: Zach's list (Daily Note 2026-11-29, "Ok concrete exampls"), grouped here into a fleet of
  fleets and deployments (the grouping is this file's call);
- North Shore's size: bam_ws `bam_facility_model` F0, run live: the BAM five-bar, every item touched -> installed arms
  and lines (234 arms on 13 lines on the day this was written);
- the rack: bam_pick_worlds `mount_rack` (four arms, 0.202 m off the belt's centre line, the pairs 0.40 m up- and
  downstream, the bases 0.615 m over the belt top) and RobotDx's recorded rack frame (the rack PC's devices);
- the arm, its hardware, the servo loop, the component and its code: like_keras Systems, read by export_like_keras.py
  (data/like_keras.json) from like_keras' own examples, never retyped here.
"""

from __future__ import annotations

import dataclasses
import io
import json
import keyword
import math
import pathlib
import subprocess
import sys
import tokenize
from dataclasses import dataclass, field
from typing import Literal

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "data"
FACILITY_MODEL = pathlib.Path("/home/bam/bam_ws/src/dev/bam_facility_model/src")
ROBOTDX_FRAME = pathlib.Path("/home/bam/io-diagnostics/tests/fixtures/live/rack-state-2026-10-22-1741.json")

Role = Literal["sense", "decide", "act", "hardware", "member", "record", "scene"]
Vec3 = tuple[float, float, float]

# ---------------------------------------------------------------- the types


@dataclass(frozen=True)
class Port:
    name: str
    type: str = ""


@dataclass(frozen=True)
class Block:
    """One box on the block side: a fleet, a deployment, a system or a component."""

    id: str
    title: str  # plain words
    kind: Literal["fleet", "deployment", "scene", "system", "component"]
    role: Role
    note: str = ""  # one line under the title
    code_id: str = ""  # the code's own name beside the plain one (a like_keras child name, a class)
    inputs: tuple[Port, ...] = ()
    outputs: tuple[Port, ...] = ()
    count: int = 1  # "x12": a group of identical members drawn as one block
    real: bool = False  # True: read from running code or a model; False: modelled in this file
    health: str = ""  # a RobotDx level ("ok", "warn", "error", "unknown"), only where RobotDx reports one
    health_note: str = ""


@dataclass(frozen=True)
class Edge:
    src: str  # a block id, or "" for the container's own input
    src_port: str
    dst: str  # a block id, or "" for the container's own output
    dst_port: str


@dataclass(frozen=True)
class Camera:
    """Where the 3D pane looks at this level: a target, a distance and the direction from target to eye."""

    target: Vec3
    distance: float
    direction: Vec3 = (0.55, -0.75, 0.62)


@dataclass(frozen=True)
class Code:
    file: str
    start_line: int
    qualname: str
    lines: tuple[tuple[tuple[str, str], ...], ...]  # per line: (token class, text) spans from Python's tokenize


@dataclass(frozen=True)
class Level:
    id: str
    title: str  # what you are looking at, plain words
    kind_label: str  # "Fleet of fleets and deployments", "Deployment = scene + robot", ...
    sentence: str  # the one calm line under the blocks
    container: Block
    children: tuple[Block, ...]
    edges: tuple[Edge, ...]
    zoom: str  # the child the next level zooms into ("" at the bottom)
    camera: Camera
    provenance: str
    labels: tuple[tuple[str, Vec3], ...] = ()  # 3D labels shown at this level: the same names as the blocks
    highlight: str = ""  # a 3D layer accented at this level and below ("servos", "j1_drive")
    code: Code | None = None
    fields: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = ()  # component level: Config / State
    composition: str = ""  # computed by finish(): "systems of systems", "systems and components", ...


@dataclass(frozen=True)
class Placement:
    """Where instances of one mesh sit in the 3D world (positions and rotations)."""

    positions: tuple[Vec3, ...]
    yaw_deg: tuple[float, ...]


@dataclass(frozen=True)
class BoxShape:
    name: str
    center: Vec3
    size: Vec3
    color: tuple[int, int, int]
    opacity: float = 1.0
    placeholder: str = ""  # why this is a stand-in (empty: measured geometry)


@dataclass(frozen=True)
class Disc:
    name: str
    center: tuple[float, float]
    radius: float
    color: tuple[int, int, int]
    z: float = 0.0


@dataclass(frozen=True)
class World:
    """The one 3D world every level is a camera move in. Arms are the real bam_fb_v2 mesh (assets.py)."""

    focus_arm: Vec3
    focus_arm_yaw_deg: float
    arms: Placement  # every other arm: GPU instances of the decimated copy
    boxes: tuple[BoxShape, ...]
    cameras: tuple[tuple[str, Vec3, Vec3], ...]  # (name, position, look-at): sensor stand-ins drawn as frustums
    discs: tuple[Disc, ...] = ()  # the map's fleet regions and site pads


@dataclass(frozen=True)
class Headline:
    schema: str
    levels: tuple[Level, ...]
    world: World
    placeholders: tuple[str, ...]
    sources: dict = field(default_factory=dict)


# ---------------------------------------------------------------- real inputs


def facility_size() -> dict:
    """North Shore, BAM five-bar, every item touched: installed arms and lines (bam_facility_model F0, run now)."""
    sys.path.insert(0, str(FACILITY_MODEL))
    from bam_facility_model.model import evaluate
    from bam_facility_model.scenarios import north_shore_case

    result = evaluate(north_shore_case())
    sha = subprocess.run(["git", "-C", "/home/bam/bam_ws", "log", "-1", "--format=%h", "--",
                          str(FACILITY_MODEL.parent)], capture_output=True, text=True).stdout.strip()
    return {"arms": int(result.installed_arms), "lines": int(result.lines), "commit": sha}


def robotdx_rack() -> dict:
    """The rack PC's sensors and bus adapter from a recorded RobotDx frame (io-diagnostics fixture)."""
    frame = json.loads(ROBOTDX_FRAME.read_text())
    found: list[dict] = []

    def walk(node: dict) -> None:
        if node.get("kind") in ("device", "bus") and node.get("icon") in ("camera", "adapter", "bus") \
                and "/dev/" not in node.get("name", ""):
            found.append({"name": node["name"], "icon": node["icon"], "level": node.get("level") or "",
                          "message": node.get("message") or ""})
        for child in node.get("children", []):
            walk(child)

    walk(frame["tree"])
    return {"host": frame["host"]["name"], "when": frame["clock"]["iso"], "devices": found}


def like_keras() -> dict:
    return json.loads((DATA / "like_keras.json").read_text())


# ---------------------------------------------------------------- the 3D world (metres; z up; schematic map)

SITES = {  # WHY schematic: the sites' addresses are not in the vault; the map is a diagram, labelled so
    "home": (-430.0, 170.0), "rays": (-250.0, -190.0),
    "ra": (250.0, 220.0), "vitacore": (480.0, 110.0), "north_shore": (300.0, -170.0),
}
MRF_FLEET_CENTRE = (343.0, 53.0)
BELT_TOP_M = 0.80  # ASSUMED belt top height (the cell model's own value was not read here)
RACK_BASE_ABOVE_BELT_M = 0.615  # bam_pick_worlds.mount_rack: the real rack's measured height
ARM_ACROSS_M = 0.202  # mount_rack: bases 0.202 m either side of the belt's centre line
ARM_ALONG_M = 0.40  # mount_rack: front pair 0.40 m upstream of the rack centre, back pair 0.40 m downstream
BELT_WIDTH_M = 0.40  # bam_pick_worlds.scene.DEFAULT_BELT_WIDTH_M (PEP 0032)
RACK_PITCH_M = 1.30  # ASSUMED spacing of racks along a line
LINE_PITCH_M = 1.80  # ASSUMED spacing of lines across the machine
ARMS_PER_RACK = 4
# Base frame of the bam_fb_v2 URDF -> world (columns: where base x, y, z point). Base x is J1's axis, along which the
# zero-pose arm extends to -0.55 m, so it points up and the arm hangs from its mount. serve.py poses meshes with this.
ARM_FROM_BASE = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))  # rows of the 3x3 matrix


def arm_point(mount: Vec3, yaw_deg: float, p: Vec3) -> Vec3:
    """A point of the arm's base frame in the world, for an arm at `mount` turned `yaw_deg` about z."""
    q = tuple(sum(ARM_FROM_BASE[r][c] * p[c] for c in range(3)) for r in range(3))
    yaw = math.radians(yaw_deg)
    x, y = q[0] * math.cos(yaw) - q[1] * math.sin(yaw), q[0] * math.sin(yaw) + q[1] * math.cos(yaw)
    return (mount[0] + x, mount[1] + y, mount[2] + q[2])


def mesh_centre(name: str) -> Vec3:
    """The centre of a cached arm mesh's bounds (assets.py), base frame."""
    import assets
    import trimesh

    bounds = trimesh.load(str(assets.build()[name]), force="mesh").bounds
    return tuple(float(v) for v in (bounds[0] + bounds[1]) / 2)


GREY, FLOOR, SHELL, BELT, ACCENT = (150, 154, 160), (226, 229, 233), (196, 204, 214), (70, 74, 82), (214, 120, 52)


@dataclass(frozen=True)
class Line:
    origin: Vec3  # upstream end of the belt, on its centre line, at the floor
    arms: int

    @property
    def racks(self) -> int:
        return math.ceil(self.arms / ARMS_PER_RACK)

    @property
    def length(self) -> float:
        return 1.0 + self.racks * RACK_PITCH_M + 0.6

    def rack_centre(self, j: int) -> Vec3:
        x0, y0, _ = self.origin
        return (x0 + 1.0 + (j + 0.5) * RACK_PITCH_M, y0, 0.0)

    def arm_mounts(self) -> list[tuple[Vec3, float]]:
        """(J1 base position, yaw deg) for every arm: front right, front left, back left, back right per rack."""
        out = []
        for j in range(self.racks):
            cx, cy, _ = self.rack_centre(j)
            slots = [(-ARM_ALONG_M, +ARM_ACROSS_M, 0.0), (-ARM_ALONG_M, -ARM_ACROSS_M, 180.0),
                     (+ARM_ALONG_M, -ARM_ACROSS_M, 180.0), (+ARM_ALONG_M, +ARM_ACROSS_M, 0.0)]
            for dx, dy, yaw in slots[: min(ARMS_PER_RACK, self.arms - j * ARMS_PER_RACK)]:
                out.append(((cx + dx, cy + dy, BELT_TOP_M + RACK_BASE_ABOVE_BELT_M), yaw))
        return out

    def boxes(self, tag: str) -> list[BoxShape]:
        x0, y0, _ = self.origin
        out = [BoxShape(f"{tag}/belt", (x0 + self.length / 2, y0, BELT_TOP_M - 0.03), (self.length, BELT_WIDTH_M, 0.06),
                        BELT),
               BoxShape(f"{tag}/belt_frame", (x0 + self.length / 2, y0, (BELT_TOP_M - 0.06) / 2),
                        (self.length, BELT_WIDTH_M + 0.08, BELT_TOP_M - 0.06), GREY, 1.0, "belt frame: no CAD")]
        for j in range(self.racks):
            cx, cy, _ = self.rack_centre(j)
            top = BELT_TOP_M + RACK_BASE_ABOVE_BELT_M + 0.06
            for sx in (-0.58, 0.58):
                for sy in (-0.42, 0.42):
                    out.append(BoxShape(f"{tag}/rack{j}/post_{sx}_{sy}", (cx + sx, cy + sy, top / 2), (0.04, 0.04, top),
                                        GREY, 1.0, "rack frame: no CAD (mount_rack: the v11 export has no rack bodies)"))
            for sy in (-0.30, 0.30):
                out.append(BoxShape(f"{tag}/rack{j}/rail_{sy}", (cx, cy + sy, top), (1.20, 0.06, 0.04), GREY, 1.0,
                                    "rack frame: no CAD (mount_rack: the v11 export has no rack bodies)"))
            for sx in (-0.58, 0.58):
                out.append(BoxShape(f"{tag}/rack{j}/cross_{sx}", (cx + sx, cy, top), (0.04, 0.88, 0.04), GREY, 1.0,
                                    "rack frame: no CAD (mount_rack: the v11 export has no rack bodies)"))
        return out


def building(tag: str, centre: tuple[float, float], size: Vec3, why: str) -> list[BoxShape]:
    cx, cy = centre
    sx, sy, sz = size
    return [BoxShape(f"{tag}/floor", (cx, cy, 0.01), (sx, sy, 0.02), FLOOR, 1.0, why),
            BoxShape(f"{tag}/shell", (cx, cy, sz / 2), (sx, sy, sz), SHELL, 0.16, why)]


def machine_lines(centre: tuple[float, float], count: int, arms_per_line: list[int]) -> list[Line]:
    cx, cy = centre
    lines = []
    for i in range(count):
        line = Line((0.0, 0.0, 0.0), arms_per_line[i])
        y = cy + (i - (count - 1) / 2) * LINE_PITCH_M
        lines.append(Line((cx - line.length / 2, y, 0.0), arms_per_line[i]))
    return lines


# ---------------------------------------------------------------- the levels


def sda(prefix: str, sense: tuple[str, str], decide: tuple[str, str], act: tuple[str, str]) -> list[Block]:
    """The repeated trio: every level of the stack has its own sensors, policy and controllers."""
    return [Block(f"{prefix}.sense", sense[0], "component", "sense", sense[1]),
            Block(f"{prefix}.decide", decide[0], "component", "decide", decide[1]),
            Block(f"{prefix}.act", act[0], "component", "act", act[1])]


def sda_edges(prefix: str) -> list[Edge]:
    return [Edge(f"{prefix}.sense", "", f"{prefix}.decide", ""), Edge(f"{prefix}.decide", "", f"{prefix}.act", "")]


FLEET_IN = (Port("software updates"), Port("hardware updates"), Port("start / stop"))
FLEET_OUT = (Port("KPIs"), Port("health"))

ROLE_BY_CLASS = {  # like_keras classes -> where they sit in the sense / decide / act picture
    "ItemDetector": "sense", "TwinCamera": "sense", "RealSenseCamera": "sense", "ObsbotCamera": "sense",
    "Policy": "decide", "BehaviorTree": "decide", "Skills": "decide",
    "Controller": "act", "PdJointController": "act", "TwinServos": "act", "RealServos": "act",
    "BamFBHardware": "hardware", "TwinJointHwi": "hardware",
    "Recorder": "record", "Trace": "record", "Logger": "record",
}
PLAIN = {  # plain words beside each like_keras child's own name
    "hw": "Hardware", "detector": "Item detector", "policy": "Policy", "controller": "Controller",
    "recorder": "Camera recorder", "trace": "Joint trace", "logger": "Logger", "servos": "Servos",
    "overhead_cam": "Overhead camera", "front_cam": "Front camera", "joint_hw": "Joint hardware interface", "joint_hwi": "Joint hardware interface",
    "bt": "Behaviour tree", "skills": "Skills",
}


def first_sentence(doc: str, limit: int = 90) -> str:
    """Calm cards: a docstring's first sentence, cut at a word with an ellipsis (the full text is one click away in
    the source the provenance line names)."""
    sentence = doc.split(". ", 1)[0].split(": ", 1)[0].rstrip(".")
    if len(sentence) <= limit:
        return sentence
    return sentence[:limit].rsplit(" ", 1)[0] + " …"


def lk_ports(items: list[dict]) -> tuple[Port, ...]:
    return tuple(Port(p["name"], p["type"]) for p in items)


def lk_children(prefix: str, system: dict) -> tuple[list[Block], list[Edge]]:
    blocks = []
    for child in system["children"]:
        blocks.append(Block(
            f"{prefix}.{child['name']}", PLAIN.get(child["name"], child["name"]),
            "system" if child["is_system"] else "component", ROLE_BY_CLASS.get(child["class"], "member"),
            first_sentence(child["doc"]), f"{child['name']}: {child['class']}", lk_ports(child["inputs"]),
            lk_ports(child["outputs"]), real=True))
    edges = []
    seen = set()
    for e in system["edges"]:
        if e["src_port"] in ("log", "health", "metrics"):
            continue  # facility fan-in to the logger: drawn once below, not as four lines
        src = f"{prefix}.{e['src']}" if e["src"] else ""
        key = (src, e["src_port"], e["dst"], e["dst_port"])
        if key not in seen:
            seen.add(key)
            edges.append(Edge(src, e["src_port"], f"{prefix}.{e['dst']}" if e["dst"] else "", e["dst_port"]))
    return blocks, edges


def tokens(source: str) -> tuple[tuple[tuple[str, str], ...], ...]:
    """Python's own tokenizer, per line: (class, text). WHY stdlib: no highlighter to vendor into the page."""
    lines = source.splitlines()
    spans: list[list[tuple[str, str]]] = [[] for _ in lines]
    cursor = [(i, 0) for i in range(len(lines))]
    import textwrap

    dedented = textwrap.dedent(source)
    indent = len(lines[0]) - len(lines[0].lstrip())
    for tok in tokenize.generate_tokens(io.StringIO(dedented).readline):
        if tok.type in (tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
            continue
        (row, col), (erow, ecol) = tok.start, tok.end
        row -= 1
        if row >= len(lines):
            continue
        line_index, at = cursor[row]
        col += indent
        if col > at:
            spans[row].append(("", lines[row][at:col]))
        kind = ("kw" if tok.type == tokenize.NAME and keyword.iskeyword(tok.string) else
                "name" if tok.type == tokenize.NAME else "str" if tok.type == tokenize.STRING else
                "num" if tok.type == tokenize.NUMBER else "com" if tok.type == tokenize.COMMENT else
                "op" if tok.type == tokenize.OP else "")
        text = tok.string if erow - 1 == row else lines[row][col:]
        spans[row].append((kind, text))
        cursor[row] = (line_index, col + len(text))
    for row, line in enumerate(lines):
        at = cursor[row][1]
        if at < len(line):
            spans[row].append(("", line[at:]))
    return tuple(tuple(s) for s in spans)


def build() -> Headline:
    facility, rack_dx, lk = facility_size(), robotdx_rack(), like_keras()
    n_lines, n_arms = facility["lines"], facility["arms"]
    per_line = [n_arms // n_lines + (1 if i < n_arms % n_lines else 0) for i in range(n_lines)]

    # -------- the world
    ns = SITES["north_shore"]
    ns_lines = machine_lines(ns, n_lines, per_line)
    machine_size = (max(l.length for l in ns_lines) + 2.0, n_lines * LINE_PITCH_M + 1.5, 4.0)
    mini = {key: machine_lines(SITES[key], 1, [18]) for key in ("ra", "vitacore")}
    rays_line = Line((SITES["rays"][0] - 1.2, SITES["rays"][1], 0.0), 1)
    boxes: list[BoxShape] = [BoxShape("map", (60.0, 0.0, -0.05), (3200.0, 2200.0, 0.1), (238, 240, 243), 1.0,
                                      "schematic map: site positions are not geographic")]
    discs = (Disc("region/home", SITES["home"], 70.0, (205, 216, 232), 0.02),
             Disc("region/rays", SITES["rays"], 60.0, (205, 216, 232), 0.02),
             Disc("region/mrf", MRF_FLEET_CENTRE, 255.0, (205, 216, 232), 0.02),
             *(Disc(f"pad/{key}", xy, 38.0 if key != "north_shore" else 62.0, (150, 174, 206), 0.04)
               for key, xy in SITES.items()))
    boxes += building("north_shore", ns, (90.0, 60.0, 14.0), "transfer station building: no survey, a shell")
    boxes += [BoxShape("north_shore/machine", (ns[0], ns[1], machine_size[2] / 2), machine_size, (120, 160, 200), 0.10,
                       "MRF-in-a-box enclosure: no CAD")]
    for key, label in (("ra", "RA"), ("vitacore", "Vitacore")):
        boxes += building(key, SITES[key], (40.0, 26.0, 10.0), f"{label} building: no survey, a shell")
    boxes += building("rays", SITES["rays"], (30.0, 20.0, 8.0), "Ray's facility: no survey, a shell")
    boxes += building("home", SITES["home"], (16.0, 11.0, 5.0), "home lab: a shell")
    for i, line in enumerate(ns_lines):
        boxes += line.boxes(f"north_shore/line{i}")
    for key, lines in mini.items():
        boxes += lines[0].boxes(f"{key}/line0")
    boxes += rays_line.boxes("rays/line0")
    mounts = [m for line in ns_lines for m in line.arm_mounts()]
    focus, focus_yaw = mounts[0]
    others = mounts[1:] + [m for lines in mini.values() for m in lines[0].arm_mounts()] + rays_line.arm_mounts()
    hx, hy = SITES["home"]
    home_arms = [((hx - 5.0, hy - 2.5, 1.35), 0.0)] + [((hx - 3.0 + 1.2 * k, hy + 2.5, 1.35), 0.0) for k in range(6)]
    boxes += [BoxShape(f"home/bench{k}", (x, y, 0.38), (0.8, 0.6, 0.76), GREY, 1.0, "bench: a stand-in")
              for k, ((x, y, _), _) in enumerate(home_arms)]
    others += home_arms
    rack0 = ns_lines[0].rack_centre(0)
    cams = (("overhead camera", (rack0[0], rack0[1], 1.78), (rack0[0], rack0[1], BELT_TOP_M)),
            ("front camera", (rack0[0] - 0.9, rack0[1] - 0.6, 1.3), (rack0[0], rack0[1], 1.0)))
    world = World(focus, focus_yaw, Placement(tuple(p for p, _ in others), tuple(y for _, y in others)),
                  tuple(boxes), cams, discs)

    # -------- the levels
    arm_lk, loop_lk, comp_lk, code_lk = (lk["systems"]["bam_fb_arm"], lk["systems"]["shoulder_servo_loop"],
                                         lk["component"], lk["code"])
    lk_at = f"like_keras @ {lk['like_keras_commit']}"
    levels: list[Level] = []

    # 1. fleet of fleets and deployments
    kids = [Block("home", "Home lab fleet", "fleet", "member", "Mini PC + BAM arm, and 6 BAM arms", count=1),
            Block("rays", "Pilot cell at Ray's facility", "deployment", "member", "one five-bar cell"),
            Block("mrf", "MRF-in-a-box fleet", "fleet", "member", "RA, Vitacore, North Shore")]
    kids += sda("top", ("Fleet health", "every robot's activity and RobotDx roll-up"),
                ("Update policy", "which update goes where, and when"),
                ("Fleet controls", "apply updates, start / stop"))
    levels.append(Level(
        "fleet_of_fleets", "BAM", "Fleet of fleets and deployments",
        "The top fleet only takes updates and start / stop; whatever improves it sits outside and sends them in.",
        Block("bam", "BAM", "fleet", "member", inputs=FLEET_IN, outputs=FLEET_OUT), tuple(kids),
        tuple(sda_edges("top")), "mrf", Camera((20.0, 0.0, 0.0), 1250.0, (0.0, -0.62, 0.78)),
        "Zach's fleet, Daily Note 2026-11-29; grouping and the sense / decide / act services modelled here",
        (("Home lab fleet", (*SITES["home"], 14.0)), ("Pilot cell at Ray's", (*SITES["rays"], 14.0)),
         ("MRF-in-a-box fleet", (*MRF_FLEET_CENTRE, 40.0)))))

    # 2. fleet of deployments
    kids = [Block("ra", "MRF-in-a-box at RA", "deployment", "member", "a mini MRF"),
            Block("vitacore", "MRF-in-a-box at Vitacore", "deployment", "member", "a mini MRF"),
            Block("north_shore", "MRF-in-a-box at North Shore", "deployment", "member", "the transfer station")]
    kids += sda("mrf", ("Site throughput and uptime", "per site"), ("Rollout plan", "which site updates first"),
                ("Roll out / roll back", "per site"))
    levels.append(Level(
        "fleet", "MRF-in-a-box fleet", "Fleet of deployments",
        "A fleet is a list of deployments with the same sense, decide, act loop around them.",
        Block("mrf", "MRF-in-a-box fleet", "fleet", "member", inputs=FLEET_IN, outputs=FLEET_OUT), tuple(kids),
        tuple(sda_edges("mrf")), "north_shore", Camera((*MRF_FLEET_CENTRE, 0.0), 520.0, (0.15, -0.7, 0.7)),
        "Zach's three MRF-in-a-box sites; fleet services modelled here",
        (("RA", (*SITES["ra"], 14.0)), ("Vitacore", (*SITES["vitacore"], 14.0)),
         ("North Shore", (*SITES["north_shore"], 18.0)))))

    # 3. deployment = scene + robot
    kids = [Block("ns.scene", "Scene: North Shore transfer station", "scene", "scene",
                  "123,170 t of garbage in 2024 (facility model input)", real=True),
            Block("ns.robot", "Robot: MRF-in-a-box", "system", "member",
                  f"{n_lines} sorting lines, {n_arms} arms (facility model F0)", real=True)]
    levels.append(Level(
        "deployment", "MRF-in-a-box at North Shore", "Deployment = scene + robot",
        "A deployment is a scene plus a robot system. The biggest one is a whole facility.",
        Block("north_shore", "North Shore deployment", "deployment", "member", inputs=FLEET_IN, outputs=FLEET_OUT),
        tuple(kids), (Edge("ns.scene", "waste stream", "ns.robot", "infeed"),), "ns.robot",
        Camera((ns[0], ns[1], 0.0), 135.0, (0.5, -0.65, 0.58)),
        f"bam_facility_model F0 (bam_ws {facility['commit']}): BAM five-bar, every item -> {n_arms} arms, "
        f"{n_lines} lines; building is a stand-in",
        (("Scene: transfer station", (ns[0] - 30.0, ns[1] + 22.0, 15.0)),
         ("Robot: MRF-in-a-box", (ns[0], ns[1], 6.0)))))

    # 4. the machine, made from cells
    kids = [Block("line1", "Sorting line 1", "system", "member", f"{per_line[0]} arms", real=True),
            Block("lines", f"Sorting lines 2-{n_lines}", "system", "member", f"{sum(per_line[1:])} arms",
                  count=n_lines - 1, real=True)]
    kids += sda("machine", ("Infeed scale and stream camera", "what is coming in"),
                ("Line balancer", "which line takes the stream"), ("Infeed gates", "open / close each line"))
    levels.append(Level(
        "machine", "MRF-in-a-box", "Machine made from cells",
        "The machine is a robot system made of cells: sorting lines, each one a machine cell.",
        Block("machine", "MRF-in-a-box (robot system)", "system", "member", inputs=(Port("waste stream"),),
              outputs=(Port("sorted bins"), Port("residue"))),
        tuple(kids), tuple(sda_edges("machine")) + (Edge("machine.act", "", "line1", ""),
                                                    Edge("machine.act", "", "lines", "")),
        "line1", Camera((ns[0], ns[1], 0.0), 38.0, (0.55, -0.6, 0.6)),
        f"line count and arms per line: bam_facility_model F0 ({n_lines} lines, {n_arms} arms); "
        "line services modelled here",
        (("Sorting line 1", (ns_lines[0].origin[0] + ns_lines[0].length / 2, ns_lines[0].origin[1], 2.4)),
         (f"Lines 2-{n_lines}", (ns[0], ns[1] + 4.0, 4.6)))))

    # 5. a sorting line
    line = ns_lines[0]
    kids = [Block("rack1", "Robot rack 1", "system", "member", "4 BAM five-bar arms", real=True),
            Block("racks", f"Robot racks 2-{line.racks}", "system", "member",
                  f"{line.arms - ARMS_PER_RACK} arms", count=line.racks - 1, real=True)]
    kids += sda("line", ("Line-scan camera", "hyperspectral item ids"), ("Pick scheduler", "which arm takes which item"),
                ("Belt drive", "speed and stops"))
    lc = (line.origin[0] + line.length / 2, line.origin[1], 0.9)
    levels.append(Level(
        "line", "Sorting line 1", "Sorting line (machine cell)",
        "A sorting line: a belt, its racks of arms, and the line's own sense, decide, act.",
        Block("line1", "Sorting line 1", "system", "member", inputs=(Port("items"),),
              outputs=(Port("picks"), Port("residue"))), tuple(kids),
        tuple(sda_edges("line")) + (Edge("line.decide", "", "rack1", ""), Edge("line.decide", "", "racks", "")),
        "rack1", Camera(lc, 9.5, (0.45, -0.75, 0.5)),
        f"{line.arms} arms = {n_arms} / {n_lines} lines; rack layout from bam_pick_worlds mount_rack; belt 0.40 m "
        "(PEP 0032)",
        (("Robot rack 1", (*line.rack_centre(0)[:2], 1.85)),
         (f"Racks 2-{line.racks}", (line.rack_centre(2)[0], line.origin[1], 1.85)),
         ("Belt", (line.origin[0] + 0.5, line.origin[1], 1.0)))))

    # 6. the robot rack
    cams = [d for d in rack_dx["devices"] if d["icon"] == "camera"]
    adapters = [d for d in rack_dx["devices"] if d["icon"] in ("adapter", "bus")]
    kids = [Block("arm_fr", "Front right arm", "system", "member", "BAM five-bar", real=True),
            Block("arm_fl", "Front left arm", "system", "member", "BAM five-bar", real=True),
            Block("arm_bl", "Back left arm", "system", "member", "BAM five-bar", real=True),
            Block("arm_br", "Back right arm", "system", "member", "BAM five-bar", real=True)]
    kids += [Block(f"dx.cam{k}", d["name"].replace("RealSense ", ""), "component", "sense", "camera",
                   real=True, health=d["level"], health_note=d["message"]) for k, d in enumerate(cams)]
    kids += [Block("rack.decide", "Robot Activity", "component", "decide", "the rack's one hardware dispatcher")]
    kids += [Block(f"dx.bus{k}", d["name"], "component", "act",
                   "USB to CAN-FD adapter" if d["icon"] == "adapter" else "the moteus servos' bus", real=True,
                   health=d["level"], health_note=d["message"]) for k, d in enumerate(adapters)]
    edges = [Edge(f"dx.cam{k}", "", "rack.decide", "") for k in range(len(cams))]
    edges += [Edge("rack.decide", "", f"dx.bus{k}", "") for k in range(len(adapters))]
    rc = line.rack_centre(0)
    levels.append(Level(
        "rack", "Robot rack 1", "Robot rack",
        "A rack: four arms on one frame, the rack PC's cameras and its CAN bus.",
        Block("rack1", "Robot rack 1", "system", "member", inputs=(Port("pick tasks"),),
              outputs=(Port("pick results"),)),
        tuple(kids), tuple(edges), "arm_fr", Camera((rc[0], rc[1], 1.15), 3.2, (0.55, -0.72, 0.42)),
        f"arm mounts: bam_pick_worlds mount_rack; devices and health: RobotDx recorded frame on {rack_dx['host']} "
        f"({rack_dx['when'][:16].replace('T', ' ')}); Robot Activity: bam_ws robot-activity-sole-dispatcher",
        (("Front right arm", (focus[0], focus[1] + 0.12, focus[2] + 0.16)),
         ("Front left arm", (focus[0], focus[1] - 0.52, focus[2] + 0.16)),
         ("Overhead camera", (rc[0], rc[1], 1.9)))))

    # 7. the robot arm: like_keras BamFBArm
    blocks, edges = lk_children("arm", arm_lk)
    arm_centre = arm_point(focus, focus_yaw, mesh_centre("arm_body"))
    j1 = arm_point(focus, focus_yaw, mesh_centre("arm_j1_drive"))
    levels.append(Level(
        "arm", "Front right arm", "Robot arm: systems and components",
        "The arm repeats the fleet's pattern: cameras and a detector sense, a policy decides, one controller acts.",
        Block("arm", "BAM five-bar arm", "system", "member", "", "BamFBArm", lk_ports(arm_lk["inputs"]),
              lk_ports(arm_lk["outputs"]), real=True),
        tuple(blocks), tuple(edges), "arm.hw", Camera(arm_centre, 1.35, (0.62, -0.7, 0.36)),
        f"like_keras examples/bam_fb_arm/arm.py BamFBArm, traced live ({lk_at})",
        (("Hardware: servos", (focus[0], focus[1] + 0.05, focus[2] + 0.08)),)))

    # 8. the arm's hardware: BamFBHardware (only components)
    hw = next(c for c in arm_lk["children"] if c["name"] == "hw")
    blocks, edges = lk_children("hw", hw)
    levels.append(Level(
        "hardware", "Arm hardware", "System of only components",
        "The hardware is a system of parts; a binding fills each slot with a twin or a real device.",
        Block("arm.hw", "Arm hardware", "system", "hardware", "", "hw: BamFBHardware", lk_ports(hw["inputs"]),
              lk_ports(hw["outputs"]), real=True),
        tuple(blocks), tuple(edges), "hw.servos", Camera(arm_centre, 0.95, (0.7, -0.55, 0.45)),
        f"like_keras examples/bam_fb_arm/arm.py BamFBHardware ({lk_at})",
        (("Servos", (focus[0], focus[1] - 0.05, focus[2] - 0.12)),), highlight="servos"))

    # 9. one servo: the shoulder J1 loop
    blocks, edges = lk_children("loop", loop_lk)
    levels.append(Level(
        "servo", "Shoulder J1 servo", "Servo: system of only components",
        "One joint's servo loop: a PD controller and the joint's hardware interface, nothing else.",
        Block("hw.servos", "Shoulder J1 servo loop", "system", "act", "", "ShoulderServoLoop",
              lk_ports(loop_lk["inputs"]), lk_ports(loop_lk["outputs"]), real=True),
        tuple(blocks), tuple(edges), "loop.controller", Camera(j1, 0.55, (0.7, -0.6, 0.4)),
        f"like_keras examples/scenarios/pd_joint_servo.py ShoulderServoLoop ({lk_at}); mesh: the JMC60ASM400 + "
        "moteus r4 J1 drive of the bam_fb_v2 bundle",
        (("Shoulder J1 drive", (j1[0], j1[1], j1[2] + 0.13)),), highlight="j1_drive"))

    # 10. the component
    comp_block = Block("loop.controller", "PD joint controller", "component", "act", comp_lk["doc"],
                       "PdJointController", lk_ports(comp_lk["inputs"]), lk_ports(comp_lk["outputs"]), real=True)
    callbacks = tuple(Block(f"cb.{name}", name, "component", "act", "callback", name, real=True)
                      for name in comp_lk["callbacks"])
    levels.append(Level(
        "component", "PD joint controller", "Component",
        "A component is ports, a frozen config, the state it carries, and one callback per input.",
        comp_block, callbacks, (), "cb.on_joint_feedback", Camera(j1, 0.45, (0.8, -0.35, 0.45)),
        f"like_keras examples/scenarios/pd_joint_servo.py PdJointController ({lk_at})",
        highlight="j1_drive",
        fields=(("Config (built with, frozen)", tuple((f["name"], f["type"], f["default"]) for f in comp_lk["config"])),
                ("State (carried tick to tick)", tuple((f["name"], f["type"], f["default"]) for f in comp_lk["state"])))))

    # 11. the code
    file = code_lk["file"].replace("/home/bam/", "~/")
    levels.append(Level(
        "code", "on_joint_feedback", "Functional code inside a component",
        "At the bottom it is plain Python: read the feedback, compute the error, send the command.",
        Block("cb.on_joint_feedback", "on_joint_feedback", "component", "act", "", "PdJointController.on_joint_feedback",
              (Port("joint_feedback", "ServoState"),), (Port("servo_command", "ServoCommand"),), real=True),
        (), (), "", Camera(j1, 0.40, (0.85, -0.15, 0.5)),
        f"read from source by inspect.getsource: {file}:{code_lk['start_line']} ({lk_at})", highlight="j1_drive",
        code=Code(file, code_lk["start_line"], code_lk["qualname"], tokens(code_lk["source"]))))

    placeholders = tuple(sorted({b.placeholder for b in boxes if b.placeholder})) + (
        "RA and Vitacore: one 18-arm line each (their real size is not modelled)",
        "Ray's pilot cell: one arm on a short belt",
        "camera frustums at the rack: positions approximate",
        "the other arms: GPU instances of a decimated copy of the real mesh (about 32 k triangles)",
        "arm pose: the URDF's zero configuration hung with J1 vertical; the real rack mounts J1 level (mount_rack)",
        "left arms: the right arm turned 180 deg, not mirrored as rack_model mirrors them",
        "belt height 0.80 m, rack pitch 1.30 m, line pitch 1.80 m: assumed",
        "fleet, machine, line services (sense / decide / act) above the rack: modelled names, no code yet",
    )
    return Headline("headline/1", finish(levels), world, placeholders,
                    {"facility": facility, "robotdx": {k: rack_dx[k] for k in ("host", "when")},
                     "like_keras": lk["like_keras_commit"]})


def finish(levels: list[Level]) -> tuple[Level, ...]:
    """Label each level by what it is made of (Zach: systems of systems, then systems and components, then only
    components, then the components, then the code), computed from its children, never typed."""
    out = []
    for level in levels:
        kinds = {c.kind for c in level.children if c.role != "scene"}
        if level.code is not None:
            composition = "code"
        elif level.fields:
            composition = "one component"
        elif any(c.role == "scene" for c in level.children):
            composition = "scene + robot"
        elif kinds <= {"component"}:
            composition = "only components"
        elif "component" not in kinds:
            composition = "systems of systems"
        else:
            composition = "systems and components"
        out.append(dataclasses.replace(level, composition=composition))
    return tuple(out)


def main() -> None:
    headline = build()
    path = DATA / "hierarchy.json"
    path.write_text(json.dumps(dataclasses.asdict(headline), indent=1) + "\n")
    print(f"wrote {path}: {len(headline.levels)} levels, "
          + ", ".join(f"{lv.id} ({lv.composition})" for lv in headline.levels))


if __name__ == "__main__":
    main()
