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
    Rule("agent-format", ("agent",), "warn", "Has the black-box agent files",
         "README.md, OBJECTIVES.md, AGENTS.md, PROGRESS.md and status.json at the repo root.",
         "Every agent keeps the standard format (README's agents section; /home/bam/blackbox_agent): the outside "
         "view, the progress log and the status the directory shows are those files.",
         "Add the missing files; `blackbox check` in the agent's repo names them."),
]
BY_ID = {rule.id: rule for rule in RULES}
AGENT_FILES = ("README.md", "OBJECTIVES.md", "AGENTS.md", "PROGRESS.md", "status.json")
LICENSES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")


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


def package_issues(repo: pathlib.Path, row: dict, rows: dict[str, dict]) -> list[dict]:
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


def annotate(packages: list[dict], agents: list[dict], repo_of) -> None:
    """Add `conformance` = {state, issues} to every package and agent row of a live graph."""
    rows = {p["id"]: p for p in packages}
    for row in packages:
        issues = package_issues(repo_of(row["id"]), row, rows)
        row["conformance"] = {"state": state_of(issues), "issues": issues}
    for row in agents:
        issues = agent_issues(repo_of(row["id"]), row)
        row["conformance"] = {"state": state_of(issues), "issues": issues}


def lines(row: dict) -> list[str]:
    """`rule-id: message` per issue, for the terminal and the Health cell."""
    return [f"{i['rule']}: {i['message']}" for i in (row.get("conformance") or {}).get("issues", [])]
