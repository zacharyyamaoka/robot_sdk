"""Every robot-sdk package on this machine is in the directory Zach reads: the README's package table, the skill's index
table, and the site's data (graph.json feeds the Directory page and the docs sidebar; health.json the Health page).

WHY (Zach, 2026-11-30, on robotsdk.dev/docs/#/health; vault vibetracks/feedback fb-d3f37dab and fb-43c91172): "I feel we
have way more packages now that are not in robot SDK ... please add them" and "I was hoping to see the robot_models_viz
package but I don't see it there?" (he means robot_model_viz). The page listed 16 packages while 24 had declared
themselves; d5d688d added them, but nothing had gone red while they were missing. This file is that gate.

WHY its own oracle, not tools/sdk_graph's membership code (graph.sdk_packages / declared_packages): the hub aggregates and
this test verifies. It walks the workspace folders itself and reads each checkout's own robot-sdk.toml, so a bug in the
hub's discovery shows up as a red test instead of agreeing with itself (decentralized self-description, 2026-11-24).

Run it alone: python -m pytest tests/test_directory_complete.py   (-m network adds the live robotsdk.dev check)
"""

from __future__ import annotations

import dataclasses
import json
import pathlib
import re
import subprocess
import tomllib
import urllib.request

import pytest

SDK = pathlib.Path(__file__).resolve().parents[1]
CATEGORIES = ("core", "dev", "deployments", "external")  # bam_ws/src/<category>/<repo>, each repo's own ws.toml
ROLES = ("library", "viewer")  # robot-sdk.toml roles that make a repo a package (an "agent" is listed apart)
REGRESSION = "robot_model_viz"  # fb-43c91172: the package Zach looked for and did not find
LIVE = "https://robotsdk.dev/data"
FIX = ("rebuild the directory the repo's way: python -m tools.sdk_graph build && python -m tools.sdk_graph readme && "
       "python -m tools.sdk_graph health  (never hand-edit a generated block)")  # fmt: skip


def normalize(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(".", "_")


# ------------------------------------------------------------------------------------------------ the oracle


@dataclasses.dataclass(frozen=True)
class Package:
    folder: pathlib.Path
    pypi: str  # [project].name from its own pyproject.toml ("" when it has none)
    role: str

    @property
    def key(self) -> str:
        return normalize(self.pypi or self.folder.name)

    @property
    def names(self) -> set[str]:
        """Every name a surface may list it under: its PyPI name or its folder (cad-exporter is listed as cad2robot)."""
        return {normalize(self.folder.name)} | ({normalize(self.pypi)} if self.pypi else set())


def workspace_folders(sdk: pathlib.Path = SDK) -> list[pathlib.Path]:
    """The folders that hold robot_sdk's sibling checkouts on this machine: the folder around robot_sdk's *main* checkout
    (found through git, so a worktree elsewhere, such as ~/robot_sdk-worktrees/<lane>, still reads the real workspace)
    and, when that is a bam_ws category folder, every category folder beside it."""
    try:
        common = subprocess.run(["git", "-C", str(sdk), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
        main = pathlib.Path(common).parent if pathlib.Path(common).name == ".git" else sdk
    except (OSError, subprocess.CalledProcessError):
        main = sdk
    around = main.parent
    if around.name in CATEGORIES:
        return [around.parent / c for c in CATEGORIES if (around.parent / c).is_dir()]
    return [around]


def is_worktree(folder: pathlib.Path) -> bool:
    """A linked git worktree has a `.git` *file* pointing into the main checkout's .git/worktrees/."""
    dot_git = folder / ".git"
    return dot_git.is_file() and "/worktrees/" in dot_git.read_text(encoding="utf-8", errors="replace")


def is_built_copy(folder: pathlib.Path) -> bool:
    """An unpacked wheel, a build/dist tree or an installed site-packages copy: a package's output, not its source."""
    if re.search(r"\.(whl|dist-info|egg-info)$", folder.name) or folder.name in {"build", "dist", "site-packages"}:
        return True
    return any(folder.glob("*.dist-info"))


def classify(folder: pathlib.Path) -> tuple[Package | None, str]:
    """(the package, "") when `folder` is a robot-sdk package by its own declaration, else (None, why it is not)."""
    # WHY worktrees are excluded: a worktree is one lane's in-flight branch of a package whose main checkout is already
    # the member (this machine has ~25: robot_msgs_wt_*, like_keras_wt_*, cad-exporter-*-wt, robot_collision-scene).
    # Counting it would ask the directory for the same package twice, or for a branch nobody has landed.
    if is_worktree(folder):
        return None, "worktree (a second checkout of a member, one lane's branch)"
    # WHY wheels are excluded: a built copy carries the same robot-sdk.toml as its source; the source checkout is the member.
    if is_built_copy(folder):
        return None, "built copy (wheel / dist-info / build tree)"
    declaration = folder / "robot-sdk.toml"
    if not declaration.is_file():
        return None, "no robot-sdk.toml (has not declared itself)"
    try:
        role = tomllib.loads(declaration.read_text(encoding="utf-8")).get("role")
    except tomllib.TOMLDecodeError as error:
        return None, f"robot-sdk.toml does not parse: {error}"
    # WHY *_agent boxes are excluded: a black-box agent repo (blackbox_agent format) owns a goal and a ruler and *builds on*
    # packages; nobody installs it. With role = "agent" it is listed in README's Agents table; without a role, its
    # robot-sdk.toml only places its solution code in the robot outline ([[boxes]]). Neither makes it a package.
    if folder.name.endswith("_agent") or role == "agent":
        return None, "agent box (listed as an agent, never as a package)"
    if role not in ROLES:
        return None, "box-only robot-sdk.toml (no role: places boxes, is not a package)"
    pypi = ""
    if (folder / "pyproject.toml").is_file():
        pypi = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8")).get("project", {}).get("name", "")
    return Package(folder, pypi, role), ""


def workspace_packages(folders: list[pathlib.Path]) -> tuple[dict[str, Package], dict[str, str]]:
    """(packages by normalized PyPI name, every other folder → why it is not one). A link (core/cad2robot ->
    ../dev/cad-exporter, ws.py's compat links in dev/) is the checkout it points at, counted once."""
    packages: dict[str, Package] = {}
    skipped: dict[str, str] = {}
    seen: set[pathlib.Path] = set()
    for category in folders:
        for entry in sorted(category.iterdir()):
            folder = entry.resolve()
            if not folder.is_dir() or folder in seen:
                continue
            seen.add(folder)
            package, why = classify(folder)
            if package is None:
                skipped[str(entry)] = why
            else:
                packages.setdefault(package.key, package)  # two checkouts with one PyPI name are one package
    return packages, skipped


# ------------------------------------------------------------------------------------------------ the surfaces


def block(text: str, name: str) -> list[str]:
    """The table rows of a generated `<!-- robot-sdk:<name> begin … end -->` block (header and rule dropped)."""
    found = re.search(rf"<!-- robot-sdk:{name} begin[^>]*-->\n(.*?)<!-- robot-sdk:{name} end -->", text, re.S)
    assert found, f"no robot-sdk:{name} block"
    return [row for row in found.group(1).splitlines()[2:] if row.startswith("|")]


def cells(row: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", row)[1:-1]]


def readme_names(text: str, graph: dict) -> set[str]:
    """README.md's package table: the `pypi` and `../repo` cells."""
    out = set()
    for row in block(text, "packages"):
        pypi, repo = cells(row)[1:3]
        out |= {normalize(pypi.strip("`")), normalize(repo.strip("`").removeprefix("../"))}
    return out


def skill_names(text: str, graph: dict) -> set[str]:
    """skill/SKILL.md's index table: **repo** and, when it differs, (PyPI `name`)."""
    out = set()
    for row in block(text, "packages"):
        first = cells(row)[0]
        out |= {normalize(n) for n in re.findall(r"\*\*([^*]+)\*\*", first) + re.findall(r"PyPI `([^`]+)`", first)}
    return out


def graph_names(text: str, graph: dict) -> set[str]:
    """graph.json's packages: what the Directory page and the docs sidebar draw."""
    return {normalize(n) for p in json.loads(text)["packages"] for n in (p["id"], p["pypi"])}


def health_names(text: str, graph: dict) -> set[str]:
    """health.json's package rows: the Health page Zach was on. Ids only, so graph.json adds each id's PyPI name."""
    pypi_of = {p["id"]: p["pypi"] for p in graph.get("packages", [])}
    rows = [m["id"] for m in json.loads(text)["members"] if m.get("kind") == "package"]
    return {normalize(n) for member in rows for n in (member, pypi_of.get(member, member))}


SURFACES = {  # surface → (file in robot_sdk, reader)
    "README.md package table": ("README.md", readme_names),
    "skill/SKILL.md index table": ("skill/SKILL.md", skill_names),
    "site/data/graph.json (Directory page, sidebar)": ("site/data/graph.json", graph_names),
    "site/data/health.json (Health page)": ("site/data/health.json", health_names),
}


def missing_from_directory(packages: dict[str, Package], texts: dict[str, str]) -> dict[str, list[str]]:
    """Surface → the packages it does not list. `texts` maps each SURFACES file to its contents."""
    graph = json.loads(texts["site/data/graph.json"])
    gaps = {}
    for surface, (file, reader) in SURFACES.items():
        listed = reader(texts[file], graph)
        absent = sorted(p.folder.name for p in packages.values() if not p.names & listed)
        if absent:
            gaps[surface] = absent
    return gaps


def read_surfaces(sdk: pathlib.Path) -> dict[str, str]:
    return {file: (sdk / file).read_text(encoding="utf-8") for file, _ in SURFACES.values()}


def assert_directory_complete(packages: dict[str, Package], texts: dict[str, str]) -> None:
    gaps = missing_from_directory(packages, texts)
    assert not gaps, "packages that declare themselves in their own robot-sdk.toml but are not in the directory:\n" + \
        "\n".join(f"  {surface}: {', '.join(names)}" for surface, names in gaps.items()) + f"\n{FIX}"  # fmt: skip


# ------------------------------------------------------------------------------------------------ the tests


@pytest.fixture(scope="module")
def workspace():
    packages, skipped = workspace_packages(workspace_folders())
    if not packages:
        pytest.skip("no sibling checkout declares itself a package here (a lone clone, CI)")
    return packages, skipped


def test_every_workspace_package_is_in_the_directory(workspace):
    packages, _ = workspace
    assert_directory_complete(packages, read_surfaces(SDK))


def test_robot_model_viz_is_a_package_and_in_the_directory(workspace):
    # fb-43c91172 (2026-11-30): Zach looked for it on the Health page and it was not there.
    packages, skipped = workspace
    folders = [f for f in workspace_folders() if (f / REGRESSION).exists()]
    if not folders:
        pytest.skip(f"no {REGRESSION} checkout in this workspace")
    assert REGRESSION in packages, f"{REGRESSION} is here but not a package: {skipped.get(str(folders[0] / REGRESSION))}"
    assert packages[REGRESSION].role == "viewer"
    assert missing_from_directory({REGRESSION: packages[REGRESSION]}, read_surfaces(SDK)) == {}


def drop(texts: dict[str, str], surface: str, package: str) -> dict[str, str]:
    """A copy of the surfaces with `package` taken out of one of them (the real files are never touched)."""
    texts = dict(texts)
    file = SURFACES[surface][0]
    if file.endswith(".md"):
        token = f"`../{package}`" if file == "README.md" else f"**{package}**"
        assert token in texts[file]
        texts[file] = "\n".join(line for line in texts[file].splitlines() if token not in line) + "\n"
    else:
        doc = json.loads(texts[file])
        key = "packages" if "graph" in file else "members"
        assert any(row["id"] == package for row in doc[key])
        doc[key] = [row for row in doc[key] if row["id"] != package]
        texts[file] = json.dumps(doc)
    return texts


@pytest.mark.parametrize("surface", list(SURFACES))
def test_the_gate_goes_red_when_robot_model_viz_drops_off_a_surface(surface, workspace):
    # A gate that cannot fail proves nothing: take robot_model_viz out of one surface's temp copy, expect red naming it there.
    packages, _ = workspace
    if REGRESSION not in packages:
        pytest.skip(f"no {REGRESSION} checkout in this workspace")
    broken = drop(read_surfaces(SDK), surface, REGRESSION)
    assert missing_from_directory(packages, broken) == {surface: [REGRESSION]}
    with pytest.raises(AssertionError, match=rf"{re.escape(surface)}: {REGRESSION}"):
        assert_directory_complete(packages, broken)


def test_the_oracle_finds_a_new_package_and_excludes_worktrees_wheels_and_agents(tmp_path):
    # A toy workspace: one new self-declared package plus every look-alike the oracle must not count.
    def repo(path: pathlib.Path, declaration: str | None, pypi: str | None = None, git: str = "dir") -> None:
        path.mkdir(parents=True)
        if declaration is not None:
            (path / "robot-sdk.toml").write_text(declaration)
        if pypi:
            (path / "pyproject.toml").write_text(f'[project]\nname = "{pypi}"\n')
        if git == "dir":
            (path / ".git").mkdir()
        elif git == "worktree":
            (path / ".git").write_text(f"gitdir: {tmp_path}/core/robot_toy_viz/.git/worktrees/{path.name}\n")

    core, dev = tmp_path / "core", tmp_path / "dev"
    repo(core / "robot_toy_viz", 'role = "viewer"\n', "robot-toy-viz")
    repo(core / "robot_toy_viz_wt_lane", 'role = "viewer"\n', "robot-toy-viz", git="worktree")
    repo(core / "robot_toy_wheel", 'role = "library"\n', "robot-toy-wheel")
    (core / "robot_toy_wheel" / "robot_toy_wheel-0.1.0.dist-info").mkdir()
    repo(dev / "toy_agent", 'role = "agent"\n', "toy-agent")
    repo(dev / "toy_box_agent", 'schema = "robot-sdk-declaration/1"\n[[boxes]]\nplace = "sensors"\n')
    repo(dev / "toy_boxes", 'schema = "robot-sdk-declaration/1"\n[[boxes]]\nplace = "sensors"\n', "toy-boxes")
    repo(dev / "toy_undeclared", None, "toy-undeclared")
    (dev / "robot_toy_viz").symlink_to(core / "robot_toy_viz")  # a compat link: the same checkout again

    packages, skipped = workspace_packages([core, dev])
    assert list(packages) == ["robot_toy_viz"]
    reasons = {pathlib.Path(path).name: why for path, why in skipped.items()}
    assert reasons["robot_toy_viz_wt_lane"].startswith("worktree")
    assert reasons["robot_toy_wheel"].startswith("built copy")
    assert reasons["toy_agent"].startswith("agent") and reasons["toy_box_agent"].startswith("agent")
    assert reasons["toy_boxes"].startswith("box-only") and reasons["toy_undeclared"].startswith("no robot-sdk.toml")
    # …and the real directory does not list it yet, so the gate names it on all four surfaces.
    assert missing_from_directory(packages, read_surfaces(SDK)) == {surface: ["robot_toy_viz"] for surface in SURFACES}


@pytest.mark.network
def test_the_live_site_lists_every_workspace_package(workspace):
    # What Zach actually opens: robotsdk.dev's published graph.json / health.json (the hourly refresh writes them).
    packages, _ = workspace
    texts = read_surfaces(SDK)
    for file in ("site/data/graph.json", "site/data/health.json"):
        # WHY a User-Agent: Cloudflare answers Python-urllib's default with 403 (the repo's fetchers name themselves too)
        url = f"{LIVE}/{file.rsplit('/', 1)[-1]}"
        request = urllib.request.Request(url, headers={"User-Agent": "robot-sdk-directory-check/1"})
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            texts[file] = response.read().decode("utf-8")
    assert_directory_complete(packages, texts)
