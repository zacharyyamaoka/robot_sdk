"""Where a black box sits in a robot: the places a package's `[[boxes]]` entries may name, and the lint that holds them.

    [[boxes]]                         # in a package's (or an agent's) own robot-sdk.toml; optional, any number
    place = "mind.controllers"        # one of PLACES below
    name = "Joint trajectory controller"
    symbol = "robot_controllers.jtc.controller"   # the public module, class, function or constant that IS the box
    # path = "subtrees/Bringup.xml"   # instead of symbol, for a box that is not a Python symbol: a file or folder
    # kind = "component"              # optional: module | class | function | constant | component | system | file | folder
    # implements = "robot_models.sensors.rgbd"    # optional: this box is one make of that box (a part of a part type)
    # note = "..."                    # optional: one line the owner wants read beside it

WHY (Zach, 2026-11-30, Daily Note "System diagram"): "From the outside we see Sensors, Mind, Actuators; inside the mind
we see Perception, World Model, Policy, Controllers ... show all the black boxes, and tag each black box by what package
it lives in. We don't show wiring ... each deployment is just some subsection of it." And the same day: "each package
... should have the information itself ... it can also declare the components/systems it has and where they live in
those major areas ... that way we can always autogenerate that overview".

WHY split this way (his hub rule, 2026-11-24: "its decentralized"): robot_sdk owns the grouping (PLACES, this file) and
keeps no fact about a member. A member says which of its code is a box, what kind of thing it is and where it belongs;
the lint below checks the place is one of ours, the symbol is really in that member's public code (or the path is in
its repo), and a stated kind is the kind the code has: a symbol declared a like_keras `component` or `system` must be a
class that derives from one. A box may sit in more than one place by repeating the entry.
A box nobody wrote yet is not a member's fact, so it is a SLOT here: a planned box the hub owns, drawn as planned.
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib

from .scan import Imports, is_public_module, literal_all, modules_of, parse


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


@dataclasses.dataclass(frozen=True)
class Slot:
    """A planned box: named in the outline, written by nobody yet. The hub's own, never a member's fact."""

    place: str
    name: str
    what: str


SLOTS: tuple[Slot, ...] = (
    Slot("mind.perception", "Stereo depth model", "Depth from a learned stereo model, one frame pair in."),
    Slot("mind.controllers", "Trajectory generation inside a controller",
         "Retiming or replanning online, inside the control loop. No controller here does it yet."),
)

REQUIRED = ("place", "name")
OPTIONAL = ("symbol", "path", "kind", "implements", "note")
CODE_KINDS = ("module", "class", "function", "constant", "component", "system")
PATH_KINDS = ("file", "folder")
KINDS = CODE_KINDS + PATH_KINDS
# What a like_keras block derives from, by every path it can be imported from. A System is also a Component there,
# so `system` is tested first.
LK_BASES = {"system": {"like_keras.System", "like_keras.system.System"},
            "component": {"like_keras.Component", "like_keras.component.Component"}}


def as_rows() -> list[dict]:
    """graph.json's `places`: the hierarchy, in display order."""
    return [{"id": p.id, "label": p.label, "parent": p.parent, "what": p.what, "holds_boxes": p.holds_boxes} for p in PLACES]


def slot_rows(slots: tuple[Slot, ...] = SLOTS, owner: str = "robot_sdk") -> list[dict]:
    """graph.json's `slots`: the planned boxes, each owned by a hub (never by a member)."""
    return [{"place": s.place, "name": s.name, "what": s.what, "owner": owner} for s in slots]


@dataclasses.dataclass(frozen=True)
class Box:
    place: str
    name: str
    symbol: str
    line: int  # of its [[boxes]] header in robot-sdk.toml
    path: str = ""
    kind: str = ""
    implements: str = ""
    note: str = ""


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
        given = {k: v.strip() for k, v in entry.items() if isinstance(v, str) and v.strip()}
        blank = sorted(k for k in entry if k in REQUIRED + OPTIONAL and k not in given)
        missing = [k for k in REQUIRED if k not in given]
        if missing:
            problems.append(f"{file}:{line}: a [[boxes]] entry needs {', '.join(k + ' = \"…\"' for k in missing)}")
            continue
        extra = sorted(set(entry) - set(REQUIRED + OPTIONAL))
        if extra:
            problems.append(f"{file}:{line}: a [[boxes]] entry takes {', '.join(REQUIRED + OPTIONAL)}; got {', '.join(extra)}")
        if blank:
            problems.append(f"{file}:{line}: {', '.join(blank)} must be a non-empty string when given")
        if ("symbol" in given) == ("path" in given):
            problems.append(f"{file}:{line}: box {given['name']!r} needs exactly one of symbol = \"…\" (public code) "
                            f"or path = \"…\" (a file or folder of this repo)")  # fmt: skip
            continue
        place, kind = given["place"], given.get("kind", "")
        if place not in BY_ID:
            problems.append(f"{file}:{line}: place {place!r} is not one of robot_sdk's places ({', '.join(BY_ID)})")
        elif not BY_ID[place].holds_boxes:
            kids = [p.id for p in PLACES if p.parent == place]
            problems.append(f"{file}:{line}: place {place!r} is a group; pick one of {', '.join(kids)}")
        allowed = CODE_KINDS if "symbol" in given else PATH_KINDS
        if kind and kind not in allowed:
            problems.append(f"{file}:{line}: kind {kind!r} is not one of {', '.join(allowed)} "
                            f"(for a box given by {'symbol' if 'symbol' in given else 'path'})")  # fmt: skip
        key = (place, given.get("symbol") or given["path"])
        if key in seen:
            problems.append(f"{file}:{line}: {key[1]} is listed twice in {place!r}")
        seen.add(key)
        boxes.append(Box(place, given["name"], given.get("symbol", ""), line, given.get("path", ""), kind,
                         given.get("implements", ""), given.get("note", "")))
    return boxes, problems


def import_packages(repo: pathlib.Path) -> list[str]:
    """The top-level import packages a checkout holds: `src/<name>/__init__.py` (src layout) or `<name>/__init__.py`."""
    found = []
    for base in (repo / "src", repo):
        if base.is_dir():
            found += [p.name for p in sorted(base.iterdir())
                      if (p / "__init__.py").is_file() and p.name.isidentifier() and not p.name.startswith("_")]
    return list(dict.fromkeys(found))


class PublicNames:
    """Every public dotted path of a checkout's import packages, read with `ast` (never imported): modules, and the
    names bound at the top of a public module, each with the kind of thing it is. WHY its own reader and not
    PackageScan: a box may be a module or a constant (a registry, a stock tree), and robot_msgs is never scanned for
    type uses, yet its boxes are checked the same way."""

    def __init__(self, repo: pathlib.Path, packages: str | list[str]) -> None:
        self.repo = repo
        self.packages = [packages] if isinstance(packages, str) else list(packages)
        self.where: dict[str, str] = {}  # public dotted path → "src/pkg/mod.py:line"
        self.kind: dict[str, str] = {}  # public dotted path → module | class | function | constant | component | system
        defs: dict[str, tuple[str, list[str]]] = {}  # every top-level def, private ones too → (kind, resolved bases)
        reexports: dict[str, str] = {}  # public path → the path it was imported from
        for package in self.packages:
            src = repo / "src" if (repo / "src" / package).is_dir() else repo
            for module, path in modules_of(src, package):
                try:
                    tree = parse(path)
                except (SyntaxError, UnicodeDecodeError):
                    continue  # a file that does not parse binds no public name
                is_package = path.name == "__init__.py"
                imports = Imports.of(tree, module, is_package)
                public = is_public_module(module)
                rel = path.relative_to(repo).as_posix()
                if public:
                    self.where[module], self.kind[module] = f"{rel}:1", "module"
                listed = literal_all(tree)
                for node in tree.body:
                    for name, line, kind, bases, source in self._bound(node, imports, module, is_package, listed):
                        full = f"{module}.{name}"
                        if source is None:
                            defs.setdefault(full, (kind, bases))
                        if public and ((listed is None and not name.startswith("_")) or (listed is not None and name in listed)):
                            if full not in self.where:
                                self.where[full] = f"{rel}:{line}"
                                self.kind[full] = kind
                                if source is not None:
                                    reexports[full] = source

        def lk_kind(path: str, seen: frozenset[str] = frozenset()) -> str | None:
            """`system` or `component` when the class at `path` derives from a like_keras one, through this checkout's
            own classes; else None."""
            bases = defs.get(path, ("", []))[1]
            for want, names in LK_BASES.items():
                if any(base in names for base in bases):
                    return want
            found = [lk_kind(base, seen | {path}) for base in bases if base in defs and base not in seen]
            return next((want for want in LK_BASES if want in found), None)

        for full in list(self.kind):
            target, hops = full, 0
            while target in reexports and hops < 8:  # a re-export is the kind of what it re-exports
                target, hops = reexports[target], hops + 1
            if target != full:
                self.kind[full] = self.kind.get(target) or defs.get(target, ("constant", []))[0]
            if self.kind[full] == "class":
                self.kind[full] = lk_kind(target) or "class"

    @staticmethod
    def _bound(node: ast.stmt, imports: Imports, module: str, is_package: bool, listed: list[str] | None):
        """(name, line, kind, resolved bases, import source or None) for what one top-level statement binds."""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, node.lineno, "function", [], None
        elif isinstance(node, ast.ClassDef):
            bases = [imports.resolve(base) or f"{module}.{ast.unparse(base)}" for base in node.bases]
            yield node.name, node.lineno, "class", bases, None
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id != "__all__":
                    yield target.id, node.lineno, "constant", [], None
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            yield node.target.id, node.lineno, "constant", [], None
        elif isinstance(node, ast.ImportFrom) and (is_package or listed is not None):
            # A re-export: a package __init__'s imported names, or any module's when its __all__ lists them.
            for alias in node.names:
                if alias.name != "*":
                    local = alias.asname or alias.name
                    yield local, node.lineno, "constant", [], imports.names.get(local, "")


def lint(member: str, boxes: list[Box], names: PublicNames, file: str) -> tuple[list[dict], list[str]]:
    """(graph.json rows, failures): each box's symbol must be public code of this member's own packages, or its path a
    file or folder of its repo, and a stated kind must be the kind the code has."""
    rows: list[dict] = []
    failures: list[str] = []
    own = tuple(names.packages)
    for box in boxes:
        where, kind = None, None
        if box.symbol:
            where, kind = names.where.get(box.symbol), names.kind.get(box.symbol)
            if not any(box.symbol == p or box.symbol.startswith(p + ".") for p in own):
                failures.append(f"{file}:{box.line}: box {box.name!r} names {box.symbol}, which is not in {member}; "
                                f"a package declares only its own boxes")  # fmt: skip
                where = kind = None
            elif where is None:
                failures.append(f"{file}:{box.line}: box {box.name!r} names {box.symbol}, but the code has no public "
                                f"module, class, function or constant at that path")  # fmt: skip
            elif box.kind and box.kind != kind and not (box.kind == "class" and kind in LK_BASES):
                hint = (" (a like_keras block derives from like_keras.Component or like_keras.System)"
                        if box.kind in LK_BASES else "")
                failures.append(f"{file}:{box.line}: box {box.name!r} says kind = {box.kind!r}, but {box.symbol} is a "
                                f"{kind}{hint}")  # fmt: skip
        else:
            target = names.repo / box.path
            inside = not pathlib.PurePosixPath(box.path).is_absolute() and ".." not in pathlib.PurePosixPath(box.path).parts
            if not inside or not target.exists():
                failures.append(f"{file}:{box.line}: box {box.name!r} names path {box.path}, but this repo has no such "
                                f"file or folder")  # fmt: skip
            else:
                where, kind = box.path, "folder" if target.is_dir() else "file"
                if box.kind and box.kind != kind:
                    failures.append(f"{file}:{box.line}: box {box.name!r} says kind = {box.kind!r}, but {box.path} is a {kind}")
        rows.append({"package": member, "place": box.place, "name": box.name, "symbol": box.symbol or None,
                     "path": box.path or None, "kind": kind, "implements": box.implements or None,
                     "note": box.note or None, "where": where, "verified": where is not None})  # fmt: skip
    return rows, failures


def implements_failures(rows: list[dict], file: str) -> dict[str, list[str]]:
    """member → failures: an `implements` must name a box some member declared, in the same place."""
    place_of = {row["symbol"]: row["place"] for row in rows if row["symbol"]}
    out: dict[str, list[str]] = {}
    for row in rows:
        target = row["implements"]
        if target is None:
            continue
        if target not in place_of:
            out.setdefault(row["package"], []).append(
                f"{file}: box {row['name']!r} implements {target}, which no package declares as a box")
        elif place_of[target] != row["place"]:
            out.setdefault(row["package"], []).append(
                f"{file}: box {row['name']!r} sits in {row['place']!r} but implements {target}, which sits in "
                f"{place_of[target]!r}")
    return out
