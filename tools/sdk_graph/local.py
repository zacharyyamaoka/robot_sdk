"""python -m tools.sdk_graph boxes --root DIR [--root DIR ...] [--slots FILE.toml] [--out FILE]

The complete black-box map of the folders on this machine, private ones included. Same places, same `[[boxes]]`
reader, same lint as the public graph: only the members differ. Every `robot-sdk.toml` found under a root is a member
(a pinned package, a repo that is not pinned or not public, a package nested in a monorepo, an agent box), and every
box it lists is checked against that member's own code. Nothing is published and nothing is written unless --out.

WHY a second run and not a wider public graph (Zach, 2026-11-30: every package "should have the information itself ...
that way we can always autogenerate that overview"): the public graph holds only what the hourly refresh can clone,
the pins. A private repo declares its boxes in the same file and the same words; this run is where they are read.
Zero rows are placed by hand: a box is either declared by the member that owns its code, or it is a planned slot.

    {"schema": "robot-sdk-boxes/1", "places": [...], "slots": [...], "members": [...], "boxes": [...], "failures": [...]}

- `members`: id (the folder's name), dir, role and layer when its file states them, category (its ws.toml's, or null),
  packages (its import packages), boxes (count).
- `boxes`: graph.json's rows (docs/graph-schema.md), `package` being the member's id.
- `slots`: places.SLOTS, plus the `[[slots]]` (place, name, what) of each --slots file, owned by its `owner = "…"`.
  WHY a file per hub: a planned box that only makes sense for one company's robots is that company's, not robot_sdk's.
- Exit 1 when any declaration fails the lint; the failures name `<member dir>/robot-sdk.toml:<line>`.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import tomllib

from . import declaration as decl
from . import places

SCHEMA = "robot-sdk-boxes/1"
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", ".claude", "site-packages", "_build", "build", "dist",
        ".tox", ".pytest_cache", ".mypy_cache", "target"}
DEPTH = 8


def find(root: pathlib.Path) -> list[pathlib.Path]:
    """Folders under `root` (itself included) that hold a robot-sdk.toml. Symlinked folders are followed once.
    A member holds no member, and a git checkout below the root is one unit: it is a member at its top or not at all.
    WHY (measured 2026-11-30: 2 min 47 s over a folder of 140 checkouts before this, seconds after): packages nested
    inside a monorepo are found by passing that monorepo as a root, never by walking every repo to the bottom."""
    found: list[pathlib.Path] = []
    seen: set[str] = set()
    for folder, subfolders, files in os.walk(root, followlinks=True):
        real = os.path.realpath(folder)
        depth = len(pathlib.Path(folder).relative_to(root).parts)
        if real in seen or depth > DEPTH:
            subfolders[:] = []
            continue
        seen.add(real)
        member = decl.FILE in files
        if member:
            found.append(pathlib.Path(real))
        if member or (depth > 0 and (".git" in subfolders or ".git" in files)):
            subfolders[:] = []
            continue
        subfolders[:] = sorted(d for d in subfolders if d not in SKIP and not d.startswith("."))
    return found


def category_of(repo: pathlib.Path) -> str | None:
    try:
        value = tomllib.loads((repo / "ws.toml").read_text(encoding="utf-8")).get("category")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    return value if isinstance(value, str) else None


def read_slots(path: pathlib.Path) -> tuple[list[dict], list[str]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    owner = data.get("owner") or path.parent.name
    rows, problems = [], []
    for entry in data.get("slots", []):
        if not all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("place", "name", "what")):
            problems.append(f"{path}: a [[slots]] entry needs place, name and what")
        elif entry["place"] not in places.BY_ID or not places.BY_ID[entry["place"]].holds_boxes:
            problems.append(f"{path}: slot {entry['name']!r}: place {entry['place']!r} is not one of robot_sdk's places")
        else:
            rows.append({"place": entry["place"], "name": entry["name"].strip(), "what": entry["what"].strip(), "owner": owner})
    return rows, problems


def build(roots: list[pathlib.Path], slot_files: list[pathlib.Path] | None = None) -> dict:
    members, boxes, failures = [], [], []
    repos = list(dict.fromkeys(repo for root in roots for repo in find(root)))
    taken: dict[str, pathlib.Path] = {}
    for repo in repos:
        member = repo.name.replace("-", "_")
        path = repo / decl.FILE
        text = path.read_text(encoding="utf-8")
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            failures.append(f"{path}: not valid TOML ({error})")
            continue
        declared, problems = places.read(data, text, decl.FILE)
        if not declared and not problems:
            continue  # a member with no boxes is not on this map
        if member in taken:
            failures.append(f"{path}: a second member named {member!r} (the first is {taken[member]}); "
                            f"a member's id is its folder's name")  # fmt: skip
            continue
        taken[member] = repo
        packages = places.import_packages(repo)
        names = places.PublicNames(repo, packages if any(box.symbol for box in declared) else [])
        names.packages = packages
        rows, lint_failures = places.lint(member, declared, names, decl.FILE)
        failures += [f"{repo}/{failure}" for failure in (*problems, *lint_failures)]
        boxes += rows
        members.append({"id": member, "dir": str(repo), "role": data.get("role"), "layer": data.get("layer"),
                        "category": category_of(repo), "packages": packages, "boxes": len(rows)})
    for member, more in places.implements_failures(boxes, decl.FILE).items():
        failures += [f"{taken[member]}/{failure}" for failure in more]
    slots = places.slot_rows()
    for file in slot_files or []:
        more, problems = read_slots(file)
        slots += more
        failures += problems
    order = list(places.BY_ID)
    member_order = {m["id"]: i for i, m in enumerate(members)}
    boxes.sort(key=lambda b: (order.index(b["place"]) if b["place"] in places.BY_ID else len(order), member_order[b["package"]]))
    slots.sort(key=lambda s: order.index(s["place"]))
    return {"schema": SCHEMA, "places": places.as_rows(), "slots": slots, "members": members, "boxes": boxes, "failures": failures}


def main(argv: list[str]) -> int:
    def values(flag: str) -> list[pathlib.Path]:
        return [pathlib.Path(argv[i + 1]).expanduser().resolve() for i, arg in enumerate(argv[:-1]) if arg == flag]

    roots, out = values("--root"), values("--out")
    if not roots:
        print(__doc__)
        return 2
    built = build(roots, values("--slots"))
    text = json.dumps(built, indent=1, ensure_ascii=False) + "\n"
    if out:
        out[0].write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    by_kind: dict[str, int] = {}
    for box in built["boxes"]:
        by_kind[box["kind"] or "not found"] = by_kind.get(box["kind"] or "not found", 0) + 1
    print(f"{len(built['boxes'])} boxes from {len(built['members'])} members, {len(built['slots'])} planned slots; "
          + ", ".join(f"{n} {kind}" for kind, n in sorted(by_kind.items())), file=sys.stderr)
    for failure in built["failures"]:
        print(f"  FAIL {failure}", file=sys.stderr)
    return 1 if built["failures"] else 0
