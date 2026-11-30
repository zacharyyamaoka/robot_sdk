"""Where a black box sits in a robot: the places a package's `[[boxes]]` entries may name, and the lint that holds them.

    [[boxes]]                         # in a package's robot-sdk.toml; optional, any number
    place = "mind.controllers"        # one of PLACES below
    name = "Joint trajectory controller"
    symbol = "robot_controllers.jtc.controller"   # the public module, class, function or constant that IS the box

WHY (Zach, 2026-11-30, Daily Note "System diagram"): "From the outside we see Sensors, Mind, Actuators; inside the mind
we see Perception, World Model, Policy, Controllers ... show all the black boxes, and tag each black box by what package
it lives in. We don't show wiring ... each deployment is just some subsection of it."

WHY split this way (his hub rule, 2026-11-24: "its decentralized"): robot_sdk owns the grouping (PLACES, this file) and
keeps no fact about a member. A package says which of its public symbols is a box and where it belongs; the lint below
checks the place is one of ours and the symbol is really in that package's public code. A box may sit in more than one
place by repeating the entry (trajectory generation is policy post-processing, and a controller may also run one).
A place nobody has declared a box for stays empty on the page: nothing here invents a home for a box.
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib

from .scan import is_public_module, literal_all, modules_of, parse


@dataclasses.dataclass(frozen=True)
class Place:
    id: str  # dotted: the parent is everything before the last dot
    label: str
    what: str  # one line; the definitions are Zach's (Daily Note 2026-11-30), tidied
    holds_boxes: bool = True  # False = a pure group (its children hold the boxes)

    @property
    def parent(self) -> str | None:
        return self.id.rsplit(".", 1)[0] if "." in self.id else None


# Display order: outside in, then the way data flows through the mind.
PLACES: tuple[Place, ...] = (
    Place("sensors", "Sensors",
          "What the robot reads. One part type per kind of sensor; the manufactured parts that implement it sit inside it."),
    Place("mind", "Mind", "Everything between reading and acting.", holds_boxes=False),
    Place("mind.perception", "Perception",
          "One time step: an observation in, a detection or an estimate out. Close to preprocessing."),
    Place("mind.world_model", "World model",
          "Observations integrated over time into the state the policy reads."),
    Place("mind.policy", "Policy",
          "State in, a static description of an action out: a behaviour tree that ticks fast and never blocks. "
          "A box placed here is the tree engine itself."),
    Place("mind.policy.mission", "Mission", "What the machine is for, in its owner's terms."),
    Place("mind.policy.task", "Task", "A job with an end: bring up, calibrate, clear the belt."),
    Place("mind.policy.skill", "Skill", "One capability a task calls. It outputs a plan and never touches hardware."),
    Place("mind.policy.skill.motion", "Motion skills", "Skills whose plan moves the robot to do the work."),
    Place("mind.policy.skill.calibration", "Calibration skills",
          "Skills whose plan measures the robot itself: homing, hand-eye, kinematic calibration, tuning."),
    Place("mind.policy.post", "Post-processing",
          "Turns what a policy outputs into what a controller accepts, for example waypoints into a joint trajectory."),
    Place("mind.controllers", "Controllers",
          "Achieve the target: the fast feedback loops with actuators and sensors."),
    Place("interface", "Hardware interface",
          "The one seam between the mind and the body: read the sensors, write the actuators. "
          "Swap the backend (real, simulated, mock) and nothing above it changes."),
    Place("actuators", "Actuators",
          "What the robot drives. One part type per kind of actuator; the manufactured parts that implement it sit inside it."),
)
BY_ID = {place.id: place for place in PLACES}
KEYS = ("place", "name", "symbol")


def as_rows() -> list[dict]:
    """graph.json's `places`: the hierarchy, in display order."""
    return [{"id": p.id, "label": p.label, "parent": p.parent, "what": p.what, "holds_boxes": p.holds_boxes} for p in PLACES]


@dataclasses.dataclass(frozen=True)
class Box:
    place: str
    name: str
    symbol: str
    line: int  # of its [[boxes]] header in robot-sdk.toml


def read(data: dict, text: str, file: str) -> tuple[list[Box], list[str]]:
    """The `[[boxes]]` entries of a parsed robot-sdk.toml, and what is wrong with their shape (not yet their truth)."""
    headers = [n for n, line in enumerate(text.splitlines(), 1) if line.split("#", 1)[0].strip() == "[[boxes]]"]
    raw = data.get("boxes", [])
    if not isinstance(raw, list) or not all(isinstance(entry, dict) for entry in raw):
        return [], [f"{file}: boxes must be [[boxes]] tables"]
    boxes: list[Box] = []
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    for i, entry in enumerate(raw):
        line = headers[i] if i < len(headers) else 1
        missing = [k for k in KEYS if not (isinstance(entry.get(k), str) and entry[k].strip())]
        extra = sorted(set(entry) - set(KEYS))
        if missing:
            problems.append(f"{file}:{line}: a [[boxes]] entry needs {', '.join(k + ' = \"…\"' for k in missing)}")
            continue
        if extra:
            problems.append(f"{file}:{line}: a [[boxes]] entry takes only place, name and symbol, got {', '.join(extra)}")
        place = entry["place"]
        if place not in BY_ID:
            problems.append(f"{file}:{line}: place {place!r} is not one of robot_sdk's places ({', '.join(BY_ID)})")
        elif not BY_ID[place].holds_boxes:
            kids = [p.id for p in PLACES if p.parent == place]
            problems.append(f"{file}:{line}: place {place!r} is a group; pick one of {', '.join(kids)}")
        if (place, entry["symbol"]) in seen:
            problems.append(f"{file}:{line}: {entry['symbol']} is listed twice in {place!r}")
        seen.add((place, entry["symbol"]))
        boxes.append(Box(place, entry["name"].strip(), entry["symbol"].strip(), line))
    return boxes, problems


class PublicNames:
    """Every public dotted path of one package, read with `ast` (never imported): modules, and the names bound at the
    top of a public module. WHY its own reader and not PackageScan: a box may be a module or a constant (a registry,
    a stock tree), and robot_msgs is never scanned for type uses, yet its boxes are checked the same way."""

    def __init__(self, repo: pathlib.Path, package: str) -> None:
        self.repo = repo
        self.where: dict[str, str] = {}  # public dotted path → "src/pkg/mod.py:line"
        for module, path in modules_of(repo / "src", package):
            if not is_public_module(module):
                continue
            rel = path.relative_to(repo).as_posix()
            self.where[module] = f"{rel}:1"
            tree = parse(path)
            listed = literal_all(tree)
            for node in tree.body:
                for name, line in self._bound(node, is_package=path.name == "__init__.py", listed=listed):
                    if (listed is None and not name.startswith("_")) or (listed is not None and name in listed):
                        self.where.setdefault(f"{module}.{name}", f"{rel}:{line}")

    @staticmethod
    def _bound(node: ast.stmt, is_package: bool, listed: list[str] | None):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name, node.lineno
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id != "__all__":
                    yield target.id, node.lineno
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            yield node.target.id, node.lineno
        elif isinstance(node, ast.ImportFrom) and (is_package or listed is not None):
            # A re-export: a package __init__'s imported names, or any module's when its __all__ lists them.
            for alias in node.names:
                if alias.name != "*":
                    yield alias.asname or alias.name, node.lineno


def lint(package: str, boxes: list[Box], names: PublicNames, file: str) -> tuple[list[dict], list[str]]:
    """(graph.json rows, failures): each box's symbol must be a public path of this package's own code."""
    rows: list[dict] = []
    failures: list[str] = []
    for box in boxes:
        where = names.where.get(box.symbol)
        if not box.symbol.startswith(package + ".") and box.symbol != package:
            failures.append(f"{file}:{box.line}: box {box.name!r} names {box.symbol}, which is not in {package}; "
                            f"a package declares only its own boxes")  # fmt: skip
        elif where is None:
            failures.append(f"{file}:{box.line}: box {box.name!r} names {box.symbol}, but the code has no public module, "
                            f"class, function or constant at that path")  # fmt: skip
        rows.append({"package": package, "place": box.place, "name": box.name, "symbol": box.symbol,
                     "where": where, "verified": where is not None})  # fmt: skip
    return rows, failures
