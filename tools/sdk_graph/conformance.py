"""The robot-sdk linter: does each member's repo follow the rules every robot-sdk package (or agent) shares?

    python -m tools.sdk_graph check          # prints every member's issues by rule; exit 1 on any `fail` rule

The declaration lint (declaration.py) asks one question: does robot-sdk.toml say what the code does? This asks the rest:
is the repo shaped like a robot-sdk member, so the directory, the Health page, pip and the layer rule can rely on it?
Each rule is a `Rule` below (id, severity, what, why, how to fix); the docs' Linter page lists them from graph.json's
`lint_rules`, and the Health page's Lint column shows each member's issues.

WHY (Zach, 2026-11-30, on the Health page): "Please improve the robot sdk linter to make sure all the packages are
conforming, where they are not please improve those packages. Please add a page on the Linter to the documentation
that explains the various things it checks. I guess its almost like another column?"
WHY no rule here is a style rule: every rule is something an existing robot-sdk tool or one of Zach's stated rules
already depends on (the WHY of each says which); a rule nobody relies on would only make rows red.
WHY ast, never import (like scan.py): the linter runs in CI with no install step and must not execute member code.
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib
import re
import subprocess
import tomllib

from . import declaration as decl

CATEGORIES = ("core", "dev", "deployments", "external")
SEVERITIES = ("fail", "warn")


@dataclasses.dataclass(frozen=True)
class Rule:
    id: str
    applies: tuple[str, ...]  # "package", "agent"
    severity: str  # fail: the member is not conforming · warn: worth fixing, nothing downstream breaks
    title: str
    what: str
    why: str
    fix: str


RULES = [
    Rule("declaration", ("package", "agent"), "fail", "Declares itself",
         "The repo has a robot-sdk.toml at its root: valid TOML, schema robot-sdk-declaration/1, and a role.",
         "Membership is decentralized: a package or agent joins the directory by declaring itself in its own repo, and "
         "robot_sdk keeps no facts about it (Zach, 2026-11-24: \"its decentralized\"). Without the file the directory "
         "has nothing to show, and the Declaration column cannot check it.",
         "Run `python -m tools.sdk_graph draft <package>` in robot_sdk for a first file, prune it, commit it in the "
         "package's repo. Fields: tools/sdk_graph/declaration.py's docstring."),
    Rule("ws-category", ("package", "agent"), "fail", "Says where it lives",
         "The repo has a ws.toml whose `category` is core, dev, deployments or external.",
         "bam_ws places every repo at src/<category>/<name> from its own ws.toml (tools/workspace/ws.py, Zach "
         "2026-11-29: each package \"can basically like decleare where it should live\"), and the Health page's "
         "Core / Dev filter reads the same word. Without it the workspace guesses from the folder and CI guesses dev.",
         "Add ws.toml with `category = \"core\"` (a stable sub-assembly others build on) or `\"dev\"` (everything "
         "else). Writing the category the repo already sits in moves nothing."),
    Rule("github-remote", ("package", "agent"), "fail", "Its GitHub link is its own repo",
         "The checkout has an `origin` remote, and robot-sdk.toml's [links] github is that repo.",
         "The hourly refresh clones every member from GitHub, the Tests and Repo columns ask GitHub, and every page "
         "links there. A repo with no remote cannot be scanned anywhere but this machine.",
         "Create the GitHub repo (private is fine), `git remote add origin …`, push main, and set [links] github to it."),
    Rule("import-package", ("package",), "fail", "Its import name is its repo name",
         "A Python package named after the repo (dashes as underscores) exists: src/<name>/, <name>/ or python/<name>/.",
         "graph.json keys a package by its import name, which is also its repo name (docs/graph-schema.md); the "
         "scanner, the type index and `import robot_sdk`'s layer table all read code at that path.",
         "Move the code under src/<repo name>/ (or rename the repo to the import name)."),
    Rule("readme", ("package", "agent"), "fail", "Has a README",
         "README.md at the repo root.",
         "GitHub, PyPI and the Health page's Landing check all read it; the landing page must be linked from it "
         "(Zach, 2026-11-25).",
         "Write README.md: one line on what it is, how to install and run it, and a link to its landing page."),
    Rule("license", ("package",), "warn", "Has a license file",
         "A LICENSE (or LICENSE.md / LICENSE.txt / COPYING) file at the repo root.",
         "robot-sdk is an MIT distribution published on PyPI; a member installed through it without a license file "
         "cannot be reused by anyone else, and the wheel ships no license text.",
         "Add the license text (robot_sdk's LICENSE is MIT) and `license-files = [\"LICENSE\"]` in pyproject.toml."),
    Rule("tests", ("package", "agent"), "fail", "Has tests",
         "A tests/ folder with at least one test_*.py.",
         "Proof it works is the deliverable (Zach's standing rule); the Tests column runs them in CI, and an agent's "
         "scorer is its tests.",
         "Add tests/test_<thing>.py that exercises the public API."),
    Rule("ci-tests", ("package", "agent"), "warn", "Runs its tests in CI",
         "A GitHub Actions workflow .github/workflows/test.yml (or a workflow named `test`).",
         "The Health page's Tests column is the newest run of that workflow on main; without one the column can only "
         "say none.",
         "Add .github/workflows/test.yml that runs `uv run pytest` on push to main."),
    Rule("deps-declared", ("package",), "fail", "Declares what it imports",
         "Every robot-sdk member the package's own code imports is in pyproject.toml's dependencies (or an extra).",
         "The package tree, tools/check_layers.py and pip all read pyproject.toml: an import missing there makes the "
         "graph lie about who depends on whom and breaks `pip install` of the package alone.",
         "Add the member to [project].dependencies, or to an extra when only an optional module imports it."),
    Rule("lazy-deps-declared", ("package",), "warn", "Declares what it imports lazily",
         "Every robot-sdk member imported inside a function (a lazy, optional import) is in a dependency or an extra.",
         "A lazy import keeps `import <package>` light, but the function still needs the member: an extra is how a "
         "user installs it (`pip install sim2real[bench]`), and the package tree can only draw an edge pyproject "
         "declares.",
         "Add the member to the extra that holds the code that imports it (or a new one named after it)."),
    Rule("layer-rule", ("package",), "fail", "Imports only from below",
         "pyproject.toml's dependencies obey the layer rule: a package depends only on layers below its own; leaves "
         "never depend on each other; nothing but another viewer depends on a viewer.",
         "Zach, 2026-11-12: \"the type is the API\": a leaf that needs another's behaviour declares a Protocol or takes "
         "a function, and the outer composer wires them, so each package can change without moving its siblings "
         "(tools/check_layers.py, README's Dependency rule).",
         "Drop the dependency and take the behaviour as an argument or a Protocol, or move the package up a layer "
         "(its `layer` in robot-sdk.toml)."),
    Rule("robot-msgs", ("package",), "warn", "Speaks robot_msgs",
         "A package above the vocabulary layer depends on robot-msgs.",
         "Zach, 2026-11-10: \"I want all packages going forward to depend on these\": robot_msgs is the shared "
         "vocabulary, and a package that defines its own Pose or trajectory is the interop problem it exists to end.",
         "Take and return robot_msgs types on the public API and add `robot-msgs` to dependencies; if the package "
         "truly has no robot data on its API, say so in robot-sdk.toml and accept the warning."),
    Rule("pinned-core", ("package",), "warn", "Core means pinned",
         "A package whose ws.toml says core is pinned in robot-sdk's pyproject.toml, and a pinned package says core.",
         "Core is \"a stable sub-assembly other packages build on\" (ws.toml); robot-sdk is the set of them pinned to "
         "versions that work together. A core package missing from the pins is not installed by `pip install "
         "robot-sdk`; a pinned dev package is pinned before it is stable.",
         "Pin it in robot_sdk's pyproject.toml ([project].dependencies + [tool.uv.sources]), or change its category."),
    Rule("version-semver", ("package",), "fail", "Has one static version",
         "pyproject.toml has a static `[project].version` of the form MAJOR.MINOR.PATCH (never `dynamic`).",
         "The versioning convention (versioning/1, 2026-12-12): pyproject's version is the one truth that dependents "
         "pin, the CHANGELOG's newest section names and the `v<version>` tag marks. Zach, 2026-12-12: \"we want this to "
         "be in all our robot-sdk packages, so update the robot sdk package to lint for this.\"",
         "Set `version = \"X.Y.Z\"` under [project] (drop `dynamic = [\"version\"]`); `copier update` from "
         "package_template brings the rest of the convention (`tools/release.py`, `changes/`, CHANGELOG.md)."),
    Rule("changelog", ("package",), "fail", "Keeps a changelog",
         "CHANGELOG.md at the repo root with the towncrier start marker, pyproject.toml's [tool.towncrier] directory "
         "= \"changes\", and a changes/ folder for pending fragments.",
         "Each change lands with a `changes/<slug>.<type>.md` fragment, and `tools/release.py` turns them into the "
         "next CHANGELOG section and the version bump (SemVer + Keep a Changelog, towncrier as pip and pytest use it), "
         "so a dependent can read what moved before it bumps a pin. Zach, 2026-12-12: \"we want this to be in all our "
         "robot-sdk packages, so update the robot sdk package to lint for this.\"",
         "`copier update` from package_template (adds CHANGELOG.md, changes/README.md, [tool.towncrier] and "
         "`tools/release.py`); an existing hand-written changelog keeps its sections below the start marker."),
    Rule("changelog-current", ("package",), "fail", "Its changelog names its version",
         "CHANGELOG.md's newest `## X.Y.Z` section is pyproject.toml's version.",
         "A version with no changelog section was bumped by hand, around `tools/release.py`: the changelog then lies "
         "about what that version contains. Zach, 2026-12-12: \"we want this to be in all our robot-sdk packages, so "
         "update the robot sdk package to lint for this.\"",
         "Release through `python tools/release.py` (it sets the version and writes the section from `changes/` "
         "together); a repo adopting the convention seeds `## <version> — <date>` / `- First versioned release; "
         "earlier history is in git.`"),
    Rule("version-tagged", ("package",), "warn", "Its version is tagged",
         "A git tag `v<version>` exists for pyproject.toml's version (local tags; `check --online` also asks origin).",
         "Dependents pin our packages by tag ([tool.uv.sources] `tag = \"vX.Y.Z\"`), and `tools/release.py`'s API "
         "check diffs against `v<current>`: an untagged version can be neither pinned nor checked. Zach, 2026-12-12: "
         "\"we want this to be in all our robot-sdk packages, so update the robot sdk package to lint for this.\"",
         "Release through `python tools/release.py --push` (it commits and tags `vX.Y.Z`), or tag the release commit: "
         "`git tag -a vX.Y.Z -m \"Release X.Y.Z\"` and push the tag."),
    Rule("changelog-docs", ("package",), "warn", "Its docs show the changelog",
         "When the repo has mkdocs.yml, its nav lists a changelog page (docs/changelog.md including CHANGELOG.md).",
         "The docs site is where a reader of the package looks for what changed; the page includes the root file, so "
         "it is never a second copy to keep in sync. Zach, 2026-12-12: \"we want this to be in all our robot-sdk "
         "packages, so update the robot sdk package to lint for this.\"",
         "`copier update` from package_template adds docs/changelog.md (`--8<-- \"CHANGELOG.md\"`) and its nav "
         "entry \"Changelog\"."),
    Rule("pinned-sources", ("package",), "warn", "Pins members by tag, not branch",
         "No [tool.uv.sources] entry for a robot-sdk member uses `branch =`.",
         "A `branch = \"main\"` source moves under the dependent on every lock: the declared range says one thing and "
         "the code another. Pin `tag = \"vX.Y.Z\"` (or `rev = \"<sha>\"` until a tag exists); uv.lock records the sha. "
         "Zach, 2026-12-12: \"we want this to be in all our robot-sdk packages, so update the robot sdk package to "
         "lint for this.\"",
         "Replace `branch = \"main\"` with `tag = \"vX.Y.Z\"` of a released version (see the member's CHANGELOG.md; "
         "it releases with `tools/release.py`) and declare a range in [project].dependencies, e.g. "
         "`robot-components>=0.2,<0.3`."),
    Rule("agent-format", ("agent",), "warn", "Has the black-box agent files",
         "README.md, OBJECTIVES.md, AGENTS.md, PROGRESS.md and status.json at the repo root.",
         "Every agent keeps the standard format (README's agents section; /home/bam/blackbox_agent): the outside "
         "view, the progress log and the status the directory shows are those files.",
         "Add the missing files; `blackbox check` in the agent's repo names them."),
]
BY_ID = {rule.id: rule for rule in RULES}
AGENT_FILES = ("README.md", "OBJECTIVES.md", "AGENTS.md", "PROGRESS.md", "status.json")
LICENSES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
CHANGELOG_START = "<!-- towncrier release notes start -->"
CHANGELOG_HEADING = re.compile(r"^##\s+\[?v?(\d+\.\d+\.\d+)\]?(?:\s|$)", re.MULTILINE)


def rule_rows() -> list[dict]:
    return [dataclasses.asdict(rule) | {"applies": list(rule.applies)} for rule in RULES]


def issue(rule: str, message: str) -> dict:
    return {"rule": rule, "severity": BY_ID[rule].severity, "message": message}


def state_of(issues: list[dict]) -> str:
    return "fail" if any(i["severity"] == "fail" for i in issues) else "warn" if issues else "pass"


# --- reading a repo -------------------------------------------------------------------------------------------------------


def toml(path: pathlib.Path) -> dict | None:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None


def origin(repo: pathlib.Path) -> str | None:
    done = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True,
                          check=False)  # fmt: skip
    url = done.stdout.strip()
    if done.returncode or not url:
        return None
    match = re.match(r"(?:git@github\.com:|https://github\.com/|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{match.group(1)}" if match else url


def has_tag(repo: pathlib.Path, tag: str, online: bool = False) -> bool:
    """A local tag, or with `online` one on origin (`git ls-remote`). WHY local by default: `check` runs offline and
    hourly; a shallow CI clone without tags only warns, and `check --online` asks the remote."""
    done = subprocess.run(["git", "-C", str(repo), "tag", "-l", tag], capture_output=True, text=True, check=False)
    if done.returncode == 0 and done.stdout.strip():
        return True
    if not online:
        return False
    try:
        done = subprocess.run(["git", "-C", str(repo), "ls-remote", "--tags", "origin", f"refs/tags/{tag}"],
                              capture_output=True, text=True, check=False, timeout=30)  # fmt: skip
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0 and bool(done.stdout.strip())


def mkdocs_has_changelog(path: pathlib.Path) -> bool:
    """mkdocs.yml's nav names a changelog page (stdlib only, so a line match: a nav entry `changelog.md` or a
    `Changelog:` title; mkdocs.yml's `!!python/name` tags make a YAML parse unsafe anyway)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    nav = text.split("\nnav:", 1)
    return len(nav) == 2 and bool(re.search(r"changelog(\.md)?\b", nav[1], re.IGNORECASE))


def import_dir(repo: pathlib.Path, name: str) -> pathlib.Path | None:
    for candidate in (repo / "src" / name, repo / name, repo / "python" / "src" / name, repo / "python" / name):
        if (candidate / "__init__.py").is_file():
            return candidate
    return None


def imported_roots(folder: pathlib.Path) -> tuple[set[str], set[str]]:
    """(top-level module names the package's code imports at module level, those it imports only inside a function).
    An `if TYPE_CHECKING:` block is skipped (types only, never run); relative imports and syntax errors are skipped."""
    eager: set[str] = set()
    lazy: set[str] = set()

    def visit(node: ast.AST, in_function: bool) -> None:
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            for child in node.orelse:
                visit(child, in_function)
            return
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [node.module.split(".")[0]]
        (lazy if in_function else eager).update(names)
        inside = in_function or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        for child in ast.iter_child_nodes(node):
            visit(child, inside)

    for path in folder.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        try:
            visit(ast.parse(path.read_text(encoding="utf-8", errors="replace")), False)
        except (SyntaxError, ValueError, RecursionError):
            continue
    return eager, lazy - eager


def has_test_workflow(repo: pathlib.Path) -> bool:
    flows = repo / ".github" / "workflows"
    if (flows / "test.yml").is_file() or (flows / "test.yaml").is_file():
        return True
    paths = [*flows.glob("*.yml"), *flows.glob("*.yaml")] if flows.is_dir() else []
    return any(workflow_name(path) == "test" for path in paths)


def workflow_name(path: pathlib.Path) -> str | None:
    """A workflow's top-level `name:` (stdlib only, so a line match, not a YAML parser)."""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"name:\s*['\"]?([^'\"#]+?)['\"]?\s*(#.*)?$", line)
            if match:
                return match.group(1).strip().lower()
    except (OSError, UnicodeDecodeError):
        return None
    return None


# --- the rules -------------------------------------------------------------------------------------------------------------


def common(repo: pathlib.Path, row: dict) -> list[dict]:
    """The rules a package and an agent share."""
    out = []
    data = toml(repo / decl.FILE)
    if not (repo / decl.FILE).is_file():
        out.append(issue("declaration", f"no {decl.FILE} at the repo root"))
    elif data is None:
        out.append(issue("declaration", f"{decl.FILE} is not valid TOML"))
    elif data.get("schema") != decl.SCHEMA or data.get("role") not in decl.ROLES:
        out.append(issue("declaration", f"{decl.FILE} needs schema = {decl.SCHEMA!r} and a role in {decl.ROLES}"))
    ws = toml(repo / "ws.toml")
    if ws is None:
        out.append(issue("ws-category", "no ws.toml (or not valid TOML): category unknown, read as "
                                        f"{row.get('category') or 'dev'}"))  # fmt: skip
    elif ws.get("category") not in CATEGORIES:
        out.append(issue("ws-category", f"ws.toml category is {ws.get('category')!r}, not one of {CATEGORIES}"))
    remote = origin(repo)
    github = (row.get("links") or {}).get("github", "")
    if remote is None:
        out.append(issue("github-remote", "no `origin` remote: the repo is only on this machine"))
    elif github and remote.rstrip("/").lower() != github.rstrip("/").lower():
        out.append(issue("github-remote", f"[links] github is {github}, but origin is {remote}"))
    elif not github:
        out.append(issue("github-remote", f"[links] github is missing; origin is {remote}"))
    if not (repo / "README.md").is_file():
        out.append(issue("readme", "no README.md"))
    tests = repo / "tests"
    if not (tests.is_dir() and any(tests.rglob("test_*.py"))):
        out.append(issue("tests", "no tests/test_*.py"))
    if not has_test_workflow(repo):
        out.append(issue("ci-tests", "no .github/workflows/test.yml (the Tests column has nothing to read)"))
    return out


def versioning_issues(repo: pathlib.Path, rows: dict[str, dict], online: bool = False) -> list[dict]:
    """The versioning convention (versioning/1, Zach 2026-12-12): one static semver, a towncrier changelog that names
    it, a `v<version>` tag, the changelog in the docs, and members pinned by tag rather than branch."""
    out = []
    # WHY both pyprojects (package_template versioning/1): a multi-language ("lanes") package keeps its version and
    # [tool.towncrier] in python/pyproject.toml while CHANGELOG.md and changes/ stay at the repo root.
    metas = [m for m in (toml(repo / "pyproject.toml"), toml(repo / "python" / "pyproject.toml")) if m]
    project = next((m["project"] for m in metas if m.get("project")), {})
    version = project.get("version")
    if "version" in (project.get("dynamic") or []):
        out.append(issue("version-semver", "pyproject.toml's version is dynamic; set a static [project].version"))
        version = None
    elif not isinstance(version, str) or not SEMVER.match(version):
        out.append(issue("version-semver", f"pyproject.toml's [project].version is {version!r}, not MAJOR.MINOR.PATCH"))
        version = None
    changelog = repo / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8", errors="replace") if changelog.is_file() else None
    towncrier = next((m["tool"]["towncrier"] for m in metas if (m.get("tool") or {}).get("towncrier")), {})
    missing = [what for what, ok in (
        ("CHANGELOG.md", text is not None),
        (f"its start marker {CHANGELOG_START}", text is None or CHANGELOG_START in text),
        ('[tool.towncrier] directory = "changes"', towncrier.get("directory") == "changes"),
        ("a changes/ folder", (repo / "changes").is_dir()),
    ) if not ok]  # fmt: skip
    if missing:
        out.append(issue("changelog", "missing " + ", ".join(missing)))
    if text is not None and version:
        newest = CHANGELOG_HEADING.search(text)
        if newest is None:
            out.append(issue("changelog-current", f"CHANGELOG.md has no `## X.Y.Z` section; pyproject says {version}"))
        elif newest.group(1) != version:
            out.append(issue("changelog-current", f"CHANGELOG.md's newest section is {newest.group(1)}, but pyproject "
                                                  f"says {version}"))  # fmt: skip
    if version and not has_tag(repo, f"v{version}", online):
        where = "" if online else " (local tags; check --online asks origin)"
        out.append(issue("version-tagged", f"no git tag v{version}{where}"))
    if (repo / "mkdocs.yml").is_file() and not mkdocs_has_changelog(repo / "mkdocs.yml"):
        out.append(issue("changelog-docs", "mkdocs.yml's nav has no changelog page"))
    members = {re.sub(r"[-_.]+", "_", name.lower()) for r in rows.values() for name in (r["id"], r.get("pypi") or "")}
    sources = [(name, source) for m in metas for name, source in
               (((m.get("tool") or {}).get("uv") or {}).get("sources") or {}).items()]  # fmt: skip
    for name, source in sorted(sources, key=lambda pair: pair[0]):
        entries = source if isinstance(source, list) else [source]
        if re.sub(r"[-_.]+", "_", name.lower()) in members and any(isinstance(e, dict) and "branch" in e for e in entries):
            out.append(issue("pinned-sources", f"[tool.uv.sources] {name} follows a branch; pin tag = \"vX.Y.Z\""))
    return out


def package_issues(repo: pathlib.Path, row: dict, rows: dict[str, dict], online: bool = False) -> list[dict]:
    out = common(repo, row)
    name = row["id"].replace("-", "_")
    folder = import_dir(repo, name)
    if folder is None:
        out.append(issue("import-package", f"no Python package {name}/ under src/, the repo root or python/"))
    if not any((repo / f).is_file() for f in LICENSES):
        out.append(issue("license", "no LICENSE file"))
    deps = row.get("deps") or {"required": [], "extras": {}}
    declared = set(deps["required"]) | {d for extra in deps["extras"].values() for d in extra}
    if folder is not None:
        imports_of = {other["id"].replace("-", "_"): other["id"] for other in rows.values()}
        eager, lazy = imported_roots(folder)
        members = lambda roots: {imports_of[r] for r in roots if r in imports_of} - {row["id"]}  # noqa: E731
        for missing in sorted(members(eager) - declared):
            out.append(issue("deps-declared", f"the code imports {missing} at module level, which pyproject.toml "
                                              "does not declare"))  # fmt: skip
        for missing in sorted(members(lazy) - declared - members(eager)):
            out.append(issue("lazy-deps-declared", f"a function imports {missing}, which no dependency or extra "
                                                   "declares"))  # fmt: skip
    if row.get("layer") != "vocabulary" and "robot_msgs" not in declared and "robot_msgs" in rows:
        out.append(issue("robot-msgs", "pyproject.toml does not depend on robot-msgs"))
    for problem in layer_violations(row, rows):
        out.append(issue("layer-rule", problem))
    core, pinned = row.get("category") == "core", row.get("pinned", True)
    if core and not pinned:
        out.append(issue("pinned-core", "ws.toml says core, but robot-sdk does not pin it"))
    elif pinned and not core:
        out.append(issue("pinned-core", f"robot-sdk pins it, but its category is {row.get('category')}"))
    out += versioning_issues(repo, rows, online)
    return out


def layer_violations(row: dict, rows: dict[str, dict]) -> list[str]:
    """tools/check_layers.py's rule, for this one package, over the graph's layers and pyproject deps."""
    from .. import check_layers  # tools/check_layers.py: the rule and its ranks live there, once
    layers = {pid: r["layer"] for pid, r in rows.items() if r.get("layer") in check_layers.RANK}
    if row["id"] not in layers:
        return []
    deps = {pid: list(r.get("deps", {}).get("required", [])) for pid, r in rows.items()}
    found = check_layers.violations(layers, lambda pkg: deps.get(pkg, []) if pkg == row["id"] else [])
    return [f for f in found if f.startswith(f"{row['id']} (")]


def agent_issues(repo: pathlib.Path, row: dict) -> list[dict]:
    out = common(repo, row)
    missing = [f for f in AGENT_FILES if not (repo / f).is_file()]
    if missing:
        out.append(issue("agent-format", "missing " + ", ".join(missing)))
    return out


def annotate(packages: list[dict], agents: list[dict], repo_of, online: bool = False) -> None:
    """Add `conformance` = {state, issues} to every package and agent row of a live graph."""
    rows = {p["id"]: p for p in packages}
    for row in packages:
        issues = package_issues(repo_of(row["id"]), row, rows, online)
        row["conformance"] = {"state": state_of(issues), "issues": issues}
    for row in agents:
        issues = agent_issues(repo_of(row["id"]), row)
        row["conformance"] = {"state": state_of(issues), "issues": issues}


def lines(row: dict) -> list[str]:
    """`rule-id: message` per issue, for the terminal and the Health cell."""
    return [f"{i['rule']}: {i['message']}" for i in (row.get("conformance") or {}).get("issues", [])]
