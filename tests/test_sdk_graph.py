"""tools/sdk_graph: the scanner reads what the code says, and the declaration lint goes red when a robot-sdk.toml lies.

WHY mutation tests (a gate's first test is that it can fail): each red test edits a temp copy of a real package's
declaration or code and proves `check` names the file:line that broke.
"""

import json
import pathlib
import shutil
import sys
import textwrap

import pytest

SDK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK))

from tools.sdk_graph import conformance  # noqa: E402
from tools.sdk_graph import declaration as decl  # noqa: E402
from tools.sdk_graph import links as link_check  # noqa: E402
from tools.sdk_graph import places  # noqa: E402
from tools.sdk_graph import readme  # noqa: E402
from tools.sdk_graph.graph import OUT, ROOT, SDK as SDK_ROOT, build, checkouts, link_problems  # noqa: E402
from tools.sdk_graph.scan import PackageScan, TypeIndex  # noqa: E402

needs_checkouts = pytest.mark.skipif(
    not (ROOT / "robot_msgs" / "src").exists() or not (ROOT / "robot_controllers" / "src").exists(),
    reason="reads the sibling checkouts; skipped in CI",
)
pytestmark = needs_checkouts


@pytest.fixture(scope="module")
def index():
    return TypeIndex(ROOT)


@pytest.fixture
def controllers(tmp_path):
    """A temp copy of robot_controllers (code, pyproject, declaration) to break."""
    repo = tmp_path / "robot_controllers"
    shutil.copytree(ROOT / "robot_controllers" / "src", repo / "src", ignore=shutil.ignore_patterns("__pycache__", "*.so"))
    for name in ("pyproject.toml", decl.FILE):
        shutil.copy(ROOT / "robot_controllers" / name, repo / name)
    return repo


def lint_of(repo, index):
    return decl.lint("robot_controllers", PackageScan(repo, "robot_controllers", index).rows(), decl.Declaration.read(repo))


def test_real_declaration_passes(controllers, index):
    assert lint_of(controllers, index).status == "pass", lint_of(controllers, index).failures


def test_declared_symbol_the_code_lacks_goes_red(controllers, index):
    path = controllers / decl.FILE
    text = path.read_text()
    path.write_text(text.replace('"robot_controllers.core.Controller.tick",',
                                 '"robot_controllers.core.Controller.tick",\n  "robot_controllers.core.Controller.nope",', 1))
    result = lint_of(controllers, index)
    assert result.status == "fail"
    line = next(i for i, l in enumerate(path.read_text().splitlines(), 1) if "Controller.nope" in l)
    assert any(f.startswith(f"{decl.FILE}:{line}:") and "Controller.nope" in f for f in result.failures), result.failures
    assert [m.symbol for m in result.missing] == ["robot_controllers.core.Controller.nope"]


def test_omitted_public_type_goes_red(controllers, index):
    path = controllers / decl.FILE
    text = path.read_text()
    block = '[[consumes]]\ntype = "robot_msgs.sensor.JointState"\nsymbols = [\n  "robot_controllers.core.Controller.tick",\n]\n'
    assert block in text
    path.write_text(text.replace(block, ""))
    result = lint_of(controllers, index)
    assert result.status == "fail"
    assert any(f.startswith("src/robot_controllers/") and "robot_msgs.sensor.JointState" in f and "doesn't declare" in f
               for f in result.failures), result.failures  # fmt: skip


def test_wrong_direction_goes_red(controllers, index):
    path = controllers / decl.FILE
    text = path.read_text()
    path.write_text(text.replace('[[produces]]\ntype = "robot_msgs.control.ServoState"',
                                 '[[consumes]]\ntype = "robot_msgs.control.ServoState"'))
    result = lint_of(controllers, index)
    assert result.status == "fail"
    assert any("the code shows it produces" in f for f in result.failures), result.failures


def test_new_public_type_in_code_goes_red(controllers, index):
    # The code side of the lint: a new public function returning a robot_msgs type the declaration never mentions.
    core = controllers / "src" / "robot_controllers" / "core.py"
    core.write_text(core.read_text() + textwrap.dedent('''

        def latest_imu() -> "Imu":
            from robot_msgs.sensor import Imu
            return Imu()
        '''))
    core.write_text(core.read_text().replace("from __future__ import annotations",
                                             "from __future__ import annotations\nfrom robot_msgs.sensor import Imu", 1))
    result = lint_of(controllers, index)
    assert result.status == "fail"
    assert any(f.startswith("src/robot_controllers/core.py:") and "latest_imu" in f and "Imu" in f
               for f in result.failures), result.failures  # fmt: skip


def test_no_declaration_is_undeclared_never_pass(controllers, index):
    (controllers / decl.FILE).unlink()
    assert lint_of(controllers, index).status == "undeclared"


def test_empty_declaration_fails(controllers, index):
    (controllers / decl.FILE).write_text('schema = "robot-sdk-declaration/1"\n')
    result = lint_of(controllers, index)
    assert result.status == "fail"
    assert any("role must be" in f for f in result.failures)
    assert any("doesn't declare" in f for f in result.failures)


def test_check_through_the_graph_goes_red(controllers):
    # End to end: the same mutation seen by `build()`, which is what `python -m tools.sdk_graph check` runs.
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace("core.Controller.tick", "core.Controller.tock"))
    built = build(overrides={"robot_controllers": controllers})
    assert built.lints["robot_controllers"].status == "fail"
    pkg = next(p for p in built.graph["packages"] if p["id"] == "robot_controllers")
    assert pkg["lint"] == "fail"
    rows = [u for u in built.graph["uses"] if u["package"] == "robot_controllers" and not u["verified"]]
    assert rows and all(u["declared"] and u["where"].startswith(decl.FILE + ":") for u in rows)
    assert all(r.status == "pass" for k, r in built.lints.items() if k != "robot_controllers")


# ------------------------------------------------------------------------------------------------ the scanner


def write_pkg(tmp_path, files):
    repo = tmp_path / "toy"
    for name, body in files.items():
        path = repo / "src" / "toy" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body))
    return repo


def test_scanner_directions(tmp_path, index):
    repo = write_pkg(tmp_path, {
        "__init__.py": "from toy._impl import Runner\n__all__ = ['Runner']\n",
        "_impl.py": """
            from robot_msgs.trajectory import JointTrajectory
            from robot_msgs.sensor import JointState
            class Runner:
                def run(self, traj: JointTrajectory) -> "JointState | None": ...
            """,
        "plant.py": """
            from typing import Protocol
            from robot_msgs.control import ServoCommand
            from robot_msgs.sensor import JointState
            class Plant(Protocol):
                def tick(self, command: ServoCommand) -> JointState: ...
            """,
        "out.py": """
            from dataclasses import dataclass
            import robot_msgs.trajectory as rt
            @dataclass
            class Result:
                trajectory: rt.JointTrajectory
            def solve() -> Result: ...
            def _helper(x: rt.JointLimits): ...
            """,
    })  # fmt: skip
    rows = {(u.type.removeprefix("robot_msgs."), u.kind, u.symbol, u.public) for u in PackageScan(repo, "toy", index).rows()}
    assert ("trajectory.JointTrajectory", "consumes", "toy.Runner.run", True) in rows  # re-exported out of a private module
    assert ("sensor.JointState", "produces", "toy.Runner.run", True) in rows  # string annotation, union
    # A Protocol nobody in the package implements: the package hands it commands and takes back states.
    assert ("control.ServoCommand", "produces", "toy.plant.Plant.tick", True) in rows
    assert ("sensor.JointState", "consumes", "toy.plant.Plant.tick", True) in rows
    assert ("trajectory.JointTrajectory", "produces", "toy.out.Result.trajectory", True) in rows  # an output's field
    assert ("trajectory.JointLimits", "imports", "toy.out", False) in rows  # only a private helper names it


def test_type_index_canonical_ids(index):
    jt = index.types["robot_msgs.trajectory.JointTrajectory"]
    assert jt.docs_url == "https://robotmsgs.com/types/trajectory/JointTrajectory/"
    assert index.type_of("robot_msgs.trajectory.joint_trajectory.JointTrajectory") == jt.id
    assert jt.what


# ------------------------------------------------------------------------------------------------ the committed file


def test_committed_graph_matches_the_schema():
    graph = json.loads(OUT.read_text())
    assert graph["schema"] == "robot-sdk-graph/1"
    assert set(graph) == {"schema", "generated", "sources", "packages", "types", "uses", "agents", "places", "boxes", "slots",
                          "lint_rules"}  # fmt: skip
    assert graph["lint_rules"] == conformance.rule_rows()
    ids = {p["id"] for p in graph["packages"]}
    types = {t["id"] for t in graph["types"]}
    for p in graph["packages"]:
        # graph/1 fields, plus the additive ones of 2026-11-24 (summary, use_when, links from each robot-sdk.toml) and
        # 2026-11-25 (languages, read from the repo's files: tests/test_languages.py)
        # … and 2026-11-30 (category from the package's ws.toml, pinned, the conformance linter's result)
        assert set(p) == {"id", "pypi", "repo_url", "role", "layer", "one_line", "version", "deps", "declaration", "lint",
                          "summary", "use_when", "links", "languages", "category", "pinned", "conformance"}  # fmt: skip
        assert p["category"] in conformance.CATEGORIES and isinstance(p["pinned"], bool)
        assert p["conformance"]["state"] in {"pass", "warn", "fail"}
        assert all(i["rule"] in conformance.BY_ID for i in p["conformance"]["issues"])
        assert p["role"] in decl.ROLES and p["layer"] in decl.LAYERS and p["lint"] in {"pass", "fail", "undeclared"}
        assert set(p["deps"]["required"]) <= ids
        assert {"github", "pypi"} <= set(p["links"]) and all(decl.well_formed(u) for u in p["links"].values())
        assert p["links"]["github"] == p["repo_url"]
    for t in graph["types"]:
        assert set(t) == {"id", "name", "package", "module", "what", "docs_url"}
    keys = set()
    for u in graph["uses"]:
        assert set(u) == {"package", "type", "kind", "symbol", "where", "public", "declared", "verified"}
        assert u["package"] in ids and u["type"] in types and u["kind"] in {"consumes", "produces", "imports"}
        assert ":" in u["where"]
        key = (u["package"], u["type"], u["kind"], u["symbol"])
        assert key not in keys
        keys.add(key)
    for a in graph["agents"]:
        assert set(a) == {"id", "name", "repo_url", "objective", "builds_on", "status",
                          "one_line", "summary", "links", "declaration", "lint", "category", "conformance"}  # fmt: skip
        assert set(a["builds_on"]) <= ids and a["id"] not in ids
        assert a["declaration"] == decl.FILE and "github" in a["links"]
    # places + boxes + slots (2026-11-30): the hierarchy and the planned slots are robot_sdk's own, every box is a
    # member's own declaration, found in its code with the kind the code has
    assert graph["places"] == places.as_rows() and graph["slots"] == places.slot_rows()
    holds = {pl["id"] for pl in graph["places"] if pl["holds_boxes"]}
    members = ids | {a["id"] for a in graph["agents"]}
    seen = set()
    for b in graph["boxes"]:
        assert set(b) == {"package", "place", "name", "symbol", "path", "kind", "implements", "note", "where", "verified"}
        assert b["package"] in members and b["place"] in holds and b["name"] and (b["symbol"] is None) != (b["path"] is None)
        assert b["symbol"] is None or b["symbol"].startswith(b["package"] + ".")
        assert b["verified"] is True and b["where"] and b["kind"] in places.KINDS, b
        key = (b["place"], b["symbol"] or b["path"])
        assert key not in seen
        seen.add(key)
    assert graph["boxes"], "no package declares a box: the Black boxes page would be empty"
    assert all(s["place"] in holds and s["owner"] == "robot_sdk" for s in graph["slots"])
    # WHY a subset, not equality: agents join by declaring themselves (role = "agent"), so the list grows without robot_sdk changing
    assert "trajectory_tracking_agent" in [a["id"] for a in graph["agents"]]  # found by its own declaration


# ------------------------------------------------------------------------------------------------ links (2026-11-24)
# WHY: a link is a claim the code can't fully check, so it is at least validated: present, well formed, the repo's own.


def test_missing_pypi_link_goes_red(controllers, index):
    path = controllers / decl.FILE
    text = path.read_text()
    assert 'pypi = "https://pypi.org/project/robot-controllers/"\n' in text
    path.write_text(text.replace('pypi = "https://pypi.org/project/robot-controllers/"\n', ""))
    result = lint_of(controllers, index)
    assert result.status == "fail"
    line = next(i for i, l in enumerate(path.read_text().splitlines(), 1) if l.strip() == "[links]")
    assert any(f.startswith(f"{decl.FILE}:{line}:") and "needs pypi" in f for f in result.failures), result.failures


def test_malformed_link_goes_red(controllers, index):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace('site = "https://', 'site = "http//', 1))
    result = lint_of(controllers, index)
    assert result.status == "fail" and any("links.site is not an https URL" in f for f in result.failures)


def test_link_to_another_repo_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace('github = "https://github.com/zacharyyamaoka/robot_controllers"',
                                             'github = "https://github.com/zacharyyamaoka/robot_reach"'))
    built = build(overrides={"robot_controllers": controllers})
    failures = built.lints["robot_controllers"].failures
    assert built.lints["robot_controllers"].status == "fail"
    assert any("links.github" in f and "pyproject.toml makes it" in f for f in failures), failures


def test_pypi_link_must_name_the_pyproject_project(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace("pypi.org/project/robot-controllers/", "pypi.org/project/robot-control/"))
    built = build(overrides={"robot_controllers": controllers})
    assert any("links.pypi" in f for f in built.lints["robot_controllers"].failures)


def test_pypi_probe_uses_the_json_api():
    # pypi.org/project/<name>/ answers 200 (a bot challenge) for any name, so the HTML page proves nothing.
    assert link_check.probe_url("https://pypi.org/project/robot-msgs/") == "https://pypi.org/pypi/robot-msgs/json"
    assert link_check.probe_url("https://robotmsgs.com") == "https://robotmsgs.com"
    assert link_check.verdict("pypi", 404) == "unpublished" and link_check.verdict("site", 404) == "dead"


@pytest.mark.network
def test_every_declared_link_resolves():
    graph = json.loads(OUT.read_text())
    owners = {p["id"]: p["links"] for p in graph["packages"]} | {a["id"]: a["links"] for a in graph["agents"]}
    rows = link_check.check_all(owners)
    dead = [(owner, key, url, code) for owner, key, url, code, verdict in rows if verdict == "dead"]
    assert not dead, dead
    assert any(key == "pypi" and verdict == "ok" for _, key, _, _, verdict in rows)  # the probe can say yes
    assert link_check.verdict("pypi", link_check.status("https://pypi.org/project/no-such-robot-sdk-pkg-zz/")) == "unpublished"


# ------------------------------------------------------------------------------------------------ agents (2026-11-24)


@pytest.fixture
def agent(tmp_path):
    repo = tmp_path / "trajectory_tracking_agent"
    repo.mkdir()
    for name in ("pyproject.toml", decl.FILE, "status.json"):
        shutil.copy(checkouts(ROOT)["trajectory_tracking_agent"] / name, repo / name)  # in dev/ under bam_ws
    return repo


def test_agent_builds_on_must_match_its_pyproject(agent):
    path = agent / decl.FILE
    path.write_text(path.read_text().replace('builds_on = ["robot_msgs", "robot_controllers"]', 'builds_on = ["robot_msgs"]'))
    built = build(overrides={"trajectory_tracking_agent": agent})
    result = built.lints["trajectory_tracking_agent"]
    assert result.status == "fail" and any("builds_on" in f for f in result.failures), result.failures
    assert next(a for a in built.graph["agents"] if a["id"] == "trajectory_tracking_agent")["lint"] == "fail"


def test_agent_without_objective_goes_red(agent):
    path = agent / decl.FILE
    path.write_text("\n".join(l for l in path.read_text().splitlines() if not l.startswith("objective")) + "\n")
    built = build(overrides={"trajectory_tracking_agent": agent})
    assert any("needs objective" in f for f in built.lints["trajectory_tracking_agent"].failures)


# ------------------------------------------------------------------------------------------------ generated README


def test_readme_and_skill_tables_match_graph():
    graph = json.loads(OUT.read_text())
    assert readme.stale(SDK_ROOT, graph) == [], "run `python -m tools.sdk_graph readme`"


def test_stale_readme_goes_red():
    graph = json.loads(OUT.read_text())
    graph["packages"][0]["one_line"] = "something the README doesn't say"
    graph["packages"][0]["summary"] = "something the skill doesn't say"
    assert readme.stale(SDK_ROOT, graph) == ["README.md", "skill/SKILL.md"]
    graph = json.loads(OUT.read_text())
    graph["agents"][0]["objective"] = "a different objective"
    assert readme.stale(SDK_ROOT, graph) == ["README.md"]


# ------------------------------------------------------------------------------------------------ boxes (2026-11-30)
# WHY: a [[boxes]] entry is a claim ("this public symbol of mine is a black box, and it sits there"). The place must be
# one of robot_sdk's and the symbol must be in the package's own public code, or `check` goes red naming the line.

JTC = "robot_controllers.controllers.joint_trajectory.JointTrajectoryController"


def boxes_of(repo):
    """(rows, failures that are about boxes) for a temp copy of robot_controllers, through the same build `check` runs."""
    built = build(overrides={"robot_controllers": repo})
    rows = [b for b in built.graph["boxes"] if b["package"] == "robot_controllers"]
    return rows, [f for f in built.lints["robot_controllers"].failures if "box" in f or "place" in f]


def test_real_boxes_are_found_in_the_code(controllers):
    rows, failures = boxes_of(controllers)
    assert not failures, failures
    assert rows and all(b["verified"] and b["place"] == "mind.controllers" for b in rows)
    assert next(b for b in rows if b["symbol"] == JTC)["where"].startswith("src/robot_controllers/controllers/joint_trajectory.py:")


def test_box_symbol_the_code_lacks_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace(f'symbol = "{JTC}"', f'symbol = "{JTC}Nope"', 1))
    rows, failures = boxes_of(controllers)
    line = next(i for i, l in enumerate(path.read_text().splitlines(), 1) if "Nope" in l) - 3  # its [[boxes]] header
    assert any(f.startswith(f"{decl.FILE}:{line}:") and "Nope" in f and "no public" in f for f in failures), failures
    assert [b["verified"] for b in rows if b["symbol"].endswith("Nope")] == [False]


def test_box_in_a_place_robot_sdk_does_not_have_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace('place = "mind.controllers"', 'place = "mind.reflexes"', 1))
    _, failures = boxes_of(controllers)
    assert any("'mind.reflexes' is not one of robot_sdk's places" in f for f in failures), failures


def test_box_in_a_group_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace('place = "mind.controllers"', 'place = "mind"', 1))
    _, failures = boxes_of(controllers)
    assert any("'mind' is a group" in f and "mind.controllers" in f for f in failures), failures


def test_box_of_another_package_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace(f'symbol = "{JTC}"', 'symbol = "robot_msgs.control.JointCommandController"', 1))
    _, failures = boxes_of(controllers)
    assert any("not in robot_controllers" in f and "only its own boxes" in f for f in failures), failures


def test_box_missing_its_name_goes_red(controllers):
    path = controllers / decl.FILE
    path.write_text(path.read_text().replace('name = "Joint trajectory controller"\n', "", 1))
    _, failures = boxes_of(controllers)
    assert any('a [[boxes]] entry needs name = "…"' in f for f in failures), failures


def test_a_private_or_unlisted_name_is_not_a_box(tmp_path):
    pkg = tmp_path / "toy" / "src" / "toy"
    (pkg / "_hidden").mkdir(parents=True)
    (pkg / "__init__.py").write_text("from toy.core import Runner\n")
    (pkg / "core.py").write_text('__all__ = ["Runner", "STOCK"]\nSTOCK = ()\nclass Runner: ...\nclass Unlisted: ...\ndef _helper(): ...\n')
    (pkg / "_hidden" / "__init__.py").write_text("class Secret: ...\n")
    names = places.PublicNames(tmp_path / "toy", "toy")
    assert {"toy", "toy.core", "toy.core.Runner", "toy.core.STOCK", "toy.Runner"} <= set(names.where)  # module, class, constant, re-export
    assert not {"toy.core.Unlisted", "toy.core._helper", "toy._hidden", "toy._hidden.Secret"} & set(names.where)
    rows, failures = places.lint("toy", [places.Box("mind.policy", "Hidden", "toy._hidden.Secret", 7)], names, decl.FILE)
    assert rows[0]["verified"] is False and failures and failures[0].startswith(f"{decl.FILE}:7:")


# ------------------------------------------------------------------------------------- kinds, paths, parts, slots, local
# WHY (Zach, 2026-11-30: a package "can also declare the components/systems it has ... that way we can always
# autogenerate that overview"): a box may say what kind of thing it is, and a symbol declared a like_keras component or
# system must be one; a box that is not a Python symbol is a path that must exist; a part names the type it implements.


@pytest.fixture
def toy(tmp_path):
    """A checkout with one import package: a like_keras Component and System (one through its own base class), a
    plain class, a function, a constant, a re-export, and a behaviour tree file."""
    repo = tmp_path / "toy"
    pkg = repo / "src" / "toy"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("from toy.blocks import Tracker\n")
    (pkg / "blocks.py").write_text(textwrap.dedent('''
        import like_keras as lk
        from like_keras.system import System

        STOCK = ()

        class _Base(lk.Component): ...
        class Tracker(_Base): ...
        class Cell(System): ...
        class Plain: ...
        def detect(image): ...
        '''))
    (repo / "trees").mkdir()
    (repo / "trees" / "Bringup.xml").write_text("<root/>\n")
    return repo


def toy_lint(repo, text):
    """(rows, failures) for a robot-sdk.toml holding `text`, read and linted the way the graph does."""
    import tomllib

    boxes, problems = places.read(tomllib.loads(text), text, decl.FILE)
    rows, failures = places.lint("toy", boxes, places.PublicNames(repo, places.import_packages(repo)), decl.FILE)
    return rows, problems + failures


def entry(**fields):
    return "[[boxes]]\n" + "".join(f'{k} = "{v}"\n' for k, v in fields.items())


def test_the_code_says_what_kind_of_thing_a_box_is(toy):
    names = places.PublicNames(toy, "toy")
    assert {k: names.kind[k] for k in ("toy", "toy.blocks", "toy.blocks.Tracker", "toy.blocks.Cell", "toy.blocks.Plain",
                                       "toy.blocks.detect", "toy.blocks.STOCK", "toy.Tracker")} == {
        "toy": "module", "toy.blocks": "module", "toy.blocks.Tracker": "component", "toy.blocks.Cell": "system",
        "toy.blocks.Plain": "class", "toy.blocks.detect": "function", "toy.blocks.STOCK": "constant",
        "toy.Tracker": "component"}  # a re-export is the kind of what it re-exports; a private base still counts


def test_a_declared_component_must_be_one(toy):
    rows, failures = toy_lint(toy, entry(place="mind.world_model", name="Tracker", symbol="toy.blocks.Tracker", kind="component")
                              + entry(place="mind.policy", name="Cell", symbol="toy.blocks.Cell", kind="system")
                              + entry(place="mind.perception", name="Detect", symbol="toy.blocks.detect"))
    assert not failures and [r["kind"] for r in rows] == ["component", "system", "function"]
    for kind, symbol, is_a in (("component", "toy.blocks.Plain", "class"), ("system", "toy.blocks.Tracker", "component"),
                               ("component", "toy.blocks.detect", "function")):
        _, failures = toy_lint(toy, entry(place="mind.policy", name="Liar", symbol=symbol, kind=kind))
        assert any(f.startswith(f"{decl.FILE}:1:") and f"says kind = {kind!r}, but {symbol} is a {is_a}" in f for f in failures), failures


def test_a_box_that_is_not_a_symbol_is_a_path_that_exists(toy):
    rows, failures = toy_lint(toy, entry(place="mind.policy.task", name="Bring up", path="trees/Bringup.xml")
                              + entry(place="mind.policy", name="Trees", path="trees", kind="folder"))
    assert not failures and [(r["kind"], r["where"], r["symbol"]) for r in rows] == [("file", "trees/Bringup.xml", None), ("folder", "trees", None)]
    for bad in ("trees/Nope.xml", "../toy/trees/Bringup.xml", "/etc/hostname"):
        rows, failures = toy_lint(toy, entry(place="mind.policy.task", name="Gone", path=bad))
        assert rows[0]["verified"] is False and any("has no such file or folder" in f for f in failures), failures
    _, failures = toy_lint(toy, entry(place="mind.policy.task", name="Bring up", path="trees/Bringup.xml", kind="folder"))
    assert any("says kind = 'folder', but trees/Bringup.xml is a file" in f for f in failures), failures


def test_a_malformed_box_entry_goes_red(toy):
    for text, said in ((entry(place="mind.policy", name="Both", symbol="toy.blocks", path="trees"), "exactly one of symbol"),
                       (entry(place="mind.policy", name="Neither"), "exactly one of symbol"),
                       (entry(place="mind.policy", name="Odd", symbol="toy.blocks", kind="gizmo"), "kind 'gizmo' is not one of"),
                       (entry(place="mind.policy", name="Odd", path="trees", kind="component"), "kind 'component' is not one of"),
                       (entry(place="mind.policy", name="Extra", symbol="toy.blocks", colour="red"), "got colour")):
        _, failures = toy_lint(toy, text)
        assert any(said in f for f in failures), (text, failures)


def test_a_part_must_implement_a_declared_box_in_its_place():
    row = lambda package, place, symbol, implements=None: {"package": package, "place": place, "name": symbol, "symbol": symbol, "implements": implements}  # noqa: E731
    rows = [row("models", "sensors", "models.camera"), row("parts", "sensors", "parts.d435", "models.camera"),
            row("parts", "actuators", "parts.misplaced", "models.camera"), row("parts", "sensors", "parts.orphan", "models.lidar")]
    failures = places.implements_failures(rows, decl.FILE)
    assert set(failures) == {"parts"} and len(failures["parts"]) == 2
    assert any("implements models.lidar, which no package declares" in f for f in failures["parts"])
    assert any("sits in 'actuators' but implements models.camera, which sits in 'sensors'" in f for f in failures["parts"])


def test_planned_slots_are_the_hubs_and_sit_in_real_places():
    holds = {p.id for p in places.PLACES if p.holds_boxes}
    assert places.SLOTS and all(slot.place in holds and slot.name and slot.what for slot in places.SLOTS)
    assert all(row["owner"] == "robot_sdk" for row in places.slot_rows())


def test_local_run_reads_every_member_under_the_roots(toy, tmp_path):
    from tools.sdk_graph import local

    (toy / decl.FILE).write_text(entry(place="mind.world_model", name="Tracker", symbol="toy.blocks.Tracker", kind="component"))
    nested = tmp_path / "mono" / "src" / "dev" / "belt-driver"  # a package nested in a monorepo, flat layout, a dash in its name
    (nested / "belt_driver").mkdir(parents=True)
    (nested / "belt_driver" / "__init__.py").write_text("class Belt: ...\n")
    (nested / decl.FILE).write_text(entry(place="actuators", name="Belt", symbol="belt_driver.Belt", note="never commanded"))
    box = tmp_path / "mono" / "tracker_agent"  # an agent box: its code is a solution file, not a package
    (box / "solutions" / "s1").mkdir(parents=True)
    (box / "solutions" / "s1" / "solution.py").write_text("x = 1\n")
    (box / decl.FILE).write_text(entry(place="mind.world_model", name="Best tracker", path="solutions/s1/solution.py"))
    hidden = tmp_path / "mono" / ".venv" / "lib" / "copy"  # never a member
    hidden.mkdir(parents=True)
    (hidden / decl.FILE).write_text(entry(place="sensors", name="Ghost", path="nope"))
    slots = tmp_path / "mono" / "slots.toml"
    slots.write_text('owner = "mono"\n[[slots]]\nplace = "mind.policy.mission"\nname = "Sort the most value"\nwhat = "planned"\n')

    built = local.build([toy, tmp_path / "mono"], [slots])
    assert built["failures"] == [], built["failures"]
    assert [(m["id"], m["boxes"]) for m in built["members"]] == [("toy", 1), ("belt_driver", 1), ("tracker_agent", 1)]
    assert {(b["package"], b["kind"], b["note"]) for b in built["boxes"]} == {
        ("toy", "component", None), ("belt_driver", "class", "never commanded"), ("tracker_agent", "file", None)}
    assert [(s["name"], s["owner"]) for s in built["slots"] if s["owner"] != "robot_sdk"] == [("Sort the most value", "mono")]

    (box / decl.FILE).write_text(entry(place="mind.world_model", name="Best tracker", path="solutions/s2/solution.py"))
    built = local.build([toy, tmp_path / "mono"])
    assert len(built["failures"]) == 1 and built["failures"][0].startswith(f"{box}/{decl.FILE}:1:"), built["failures"]


def test_layers_table_is_generated_from_each_packages_own_word():
    graph = json.loads(OUT.read_text())
    text = (SDK_ROOT / readme.LAYERS_FILE).read_text()
    moved = json.loads(json.dumps(graph))
    moved["packages"][0]["layer"] = "outer"
    assert f'"{moved["packages"][0]["id"]}": "outer"' in readme.render_layers(text, moved)
    assert readme.render_layers(readme.render_layers(text, graph), graph) == readme.render_layers(text, graph)  # idempotent
    bare = '"""doc"""\nLAYERS = {\n    "old": "leaf",\n}\n'
    assert "robot-sdk:layers begin" in readme.render_layers(bare, graph) and '"old"' not in readme.render_layers(bare, graph)
