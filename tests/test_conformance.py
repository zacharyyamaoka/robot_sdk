"""tools/sdk_graph/conformance.py: the linter's rules each pass on a conforming repo and go red when that one thing breaks.

WHY one mutation per rule (a gate's first test is that it can fail): a toy repo that follows every rule is linted clean,
then each test removes or breaks exactly the thing one rule checks and expects that rule, and only that rule, to fire.
No sibling checkouts needed: the toy repo is built in a temp folder, so this runs in CI too.
"""

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

SDK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK))

from tools.sdk_graph import conformance  # noqa: E402
from tools.sdk_graph import declaration as decl  # noqa: E402

DECLARATION = """schema = "robot-sdk-declaration/1"
role = "library"
layer = "leaf"
one_line = "A toy"

[links]
github = "https://github.com/zacharyyamaoka/toy_pkg"
pypi = "https://pypi.org/project/toy-pkg/"
"""


PYPROJECT = """[project]
name = "{name}"
version = "0.2.0"
dependencies = ["robot-msgs>=0.37,<0.38"]

[tool.uv.sources]
robot-msgs = {{ git = "https://github.com/zacharyyamaoka/robot_msgs", tag = "v0.37.0" }}
numpy = {{ git = "https://github.com/numpy/numpy", branch = "main" }}

[tool.towncrier]
directory = "changes"
filename = "CHANGELOG.md"
start_string = "<!-- towncrier release notes start -->\\n"
"""

CHANGELOG = """# Changelog

Pending changes are fragments in changes/ (see changes/README.md).

<!-- towncrier release notes start -->

## 0.2.0 — 2026-12-12

### Added

- The toy.

## 0.1.0 — 2026-11-01

- First versioned release; earlier history is in git.
"""

MKDOCS = """site_name: toy
markdown_extensions:
  - pymdownx.snippets
nav:
  - Home: index.md
  - Changelog: changelog.md
"""


def make_repo(tmp_path: pathlib.Path, name: str = "toy_pkg") -> pathlib.Path:
    repo = tmp_path / name
    (repo / "src" / name).mkdir(parents=True)
    (repo / "src" / name / "__init__.py").write_text("import robot_msgs\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_toy.py").write_text("def test_toy():\n    assert True\n")
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "test.yml").write_text("name: test\non: push\n")
    (repo / "README.md").write_text("# toy\n")
    (repo / "LICENSE").write_text("MIT\n")
    (repo / "ws.toml").write_text('category = "core"\n')
    (repo / decl.FILE).write_text(DECLARATION)
    # the versioning convention (versioning/1, 2026-12-12): static semver, towncrier changelog, docs page, a v-tag
    (repo / "pyproject.toml").write_text(PYPROJECT.format(name=name.replace("_", "-")))
    (repo / "CHANGELOG.md").write_text(CHANGELOG)
    (repo / "changes").mkdir()
    (repo / "changes" / "README.md").write_text("One fragment per change: changes/<slug>.<type>.md\n")
    (repo / "mkdocs.yml").write_text(MKDOCS)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", f"git@github.com:zacharyyamaoka/{name}.git"],
                   check=True)  # fmt: skip
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "Release 0.2.0"], check=True)
    subprocess.run([*git, "tag", "v0.2.0"], check=True)
    return repo


def row(**over) -> dict:
    base = {"id": "toy_pkg", "layer": "leaf", "category": "core", "pinned": True,
            "links": {"github": "https://github.com/zacharyyamaoka/toy_pkg"},
            "deps": {"required": ["robot_msgs"], "extras": {}}}  # fmt: skip
    return base | over


ROWS = {
    "robot_msgs": {"id": "robot_msgs", "layer": "vocabulary", "deps": {"required": [], "extras": {}}},
    "robot_controllers": {"id": "robot_controllers", "layer": "leaf", "deps": {"required": ["robot_msgs"], "extras": {}}},
    "traj_compare": {"id": "traj_compare", "layer": "viewers", "deps": {"required": ["robot_msgs"], "extras": {}}},
}


def lint(repo, **over):
    r = row(**over)
    return conformance.package_issues(repo, r, ROWS | {r["id"]: r})


def rules(issues):
    return sorted({i["rule"] for i in issues})


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


def test_a_conforming_repo_is_clean(repo):
    assert lint(repo) == []


def test_every_rule_has_what_why_and_fix():
    ids = [r.id for r in conformance.RULES]
    assert len(ids) == len(set(ids))
    for r in conformance.RULES:
        assert r.severity in conformance.SEVERITIES and r.applies and r.title and r.what and r.why and r.fix
    assert json.loads(json.dumps(conformance.rule_rows()))[0]["id"] == ids[0]


def test_no_declaration_goes_red(repo):
    (repo / decl.FILE).unlink()
    assert rules(lint(repo)) == ["declaration"]


def test_declaration_without_a_role_goes_red(repo):
    (repo / decl.FILE).write_text(DECLARATION.replace('role = "library"\n', ""))
    assert rules(lint(repo)) == ["declaration"]


def test_no_ws_toml_goes_red(repo):
    (repo / "ws.toml").unlink()
    assert rules(lint(repo)) == ["ws-category"]


def test_unknown_category_goes_red(repo):
    (repo / "ws.toml").write_text('category = "misc"\n')
    assert rules(lint(repo)) == ["ws-category"]


def test_no_remote_goes_red(repo):
    subprocess.run(["git", "-C", str(repo), "remote", "remove", "origin"], check=True)
    assert rules(lint(repo)) == ["github-remote"]


def test_github_link_to_another_repo_goes_red(repo):
    issues = lint(repo, links={"github": "https://github.com/zacharyyamaoka/other"})
    assert rules(issues) == ["github-remote"] and "origin is https://github.com/zacharyyamaoka/toy_pkg" in issues[0]["message"]


def test_no_import_package_goes_red(repo):
    (repo / "src" / "toy_pkg" / "__init__.py").rename(repo / "src" / "toy_pkg" / "main.py")
    assert rules(lint(repo)) == ["import-package"]


def test_flat_layout_and_dashed_repo_name_conform(tmp_path):
    repo = make_repo(tmp_path, "toy-pkg")
    (repo / "src").rename(repo / "src_old")
    (repo / "toy_pkg").mkdir()
    (repo / "toy_pkg" / "__init__.py").write_text("import robot_msgs\n")
    assert lint(repo, id="toy-pkg", links={"github": "https://github.com/zacharyyamaoka/toy-pkg"}) == []


def test_no_readme_goes_red(repo):
    (repo / "README.md").unlink()
    assert rules(lint(repo)) == ["readme"]


def test_no_license_warns(repo):
    (repo / "LICENSE").unlink()
    issues = lint(repo)
    assert rules(issues) == ["license"] and issues[0]["severity"] == "warn"


def test_no_tests_goes_red(repo):
    (repo / "tests" / "test_toy.py").unlink()
    assert rules(lint(repo)) == ["tests"]


def test_no_test_workflow_warns(repo):
    (repo / ".github" / "workflows" / "test.yml").rename(repo / ".github" / "workflows" / "pages.yml")
    (repo / ".github" / "workflows" / "pages.yml").write_text("name: pages\n")
    assert rules(lint(repo)) == ["ci-tests"]


def test_a_workflow_named_test_counts(repo):
    (repo / ".github" / "workflows" / "test.yml").rename(repo / ".github" / "workflows" / "ci.yml")
    assert lint(repo) == []


def test_undeclared_module_level_import_goes_red(repo):
    (repo / "src" / "toy_pkg" / "__init__.py").write_text("import robot_msgs\nfrom robot_controllers import core\n")
    issues = lint(repo)
    assert rules(issues) == ["deps-declared"] and "robot_controllers" in issues[0]["message"]


def test_undeclared_lazy_import_warns_and_type_checking_is_ignored(repo):
    (repo / "src" / "toy_pkg" / "__init__.py").write_text(
        "from typing import TYPE_CHECKING\nimport robot_msgs\nif TYPE_CHECKING:\n    import traj_compare\n"
        "def f():\n    import robot_controllers\n")  # fmt: skip
    issues = lint(repo)
    assert rules(issues) == ["lazy-deps-declared"] and "robot_controllers" in issues[0]["message"]
    assert lint(repo, deps={"required": ["robot_msgs"], "extras": {"ctl": ["robot_controllers"]}}) == []


def test_no_robot_msgs_dependency_warns(repo):
    (repo / "src" / "toy_pkg" / "__init__.py").write_text("x = 1\n")
    assert rules(lint(repo, deps={"required": [], "extras": {}})) == ["robot-msgs"]


def test_a_leaf_depending_on_a_leaf_goes_red(repo):
    issues = lint(repo, deps={"required": ["robot_msgs", "robot_controllers"], "extras": {}})
    assert rules(issues) == ["layer-rule"] and "robot_controllers (leaf)" in issues[0]["message"]


def test_a_library_depending_on_a_viewer_goes_red(repo):
    assert rules(lint(repo, deps={"required": ["robot_msgs", "traj_compare"], "extras": {}})) == ["layer-rule"]


def test_core_but_not_pinned_warns_and_pinned_dev_warns(repo):
    assert rules(lint(repo, pinned=False)) == ["pinned-core"]
    assert rules(lint(repo, category="dev")) == ["pinned-core"]
    assert lint(repo, category="dev", pinned=False) == []


def test_agent_needs_the_black_box_files(tmp_path):
    repo = make_repo(tmp_path, "toy_agent")
    (repo / decl.FILE).write_text(DECLARATION.replace('role = "library"', 'role = "agent"'))
    agent = {"id": "toy_agent", "category": "dev", "links": {"github": "https://github.com/zacharyyamaoka/toy_agent"}}
    issues = conformance.agent_issues(repo, agent)
    assert rules(issues) == ["agent-format"] and "OBJECTIVES.md" in issues[0]["message"]
    for name in conformance.AGENT_FILES:
        (repo / name).write_text("x\n")
    assert conformance.agent_issues(repo, agent) == []


def test_state_is_the_worst_severity():
    assert conformance.state_of([]) == "pass"
    assert conformance.state_of([conformance.issue("license", "x")]) == "warn"
    assert conformance.state_of([conformance.issue("license", "x"), conformance.issue("tests", "y")]) == "fail"


# ------------------------------------------------------------------------------------------------ membership (2026-11-30)


def test_pins_resolve_to_the_uv_source_folder_and_declared_duplicates_are_not_members(tmp_path):
    # CI clones traj_compare (the pin's folder) and, as a declared public repo, trajectory_comparison_viewer: same PyPI
    # name. The pin must stay traj_compare, and the second checkout must not become a second member.
    from tools.sdk_graph.graph import declared_packages, sdk_packages

    root = tmp_path / "root"
    sdk = root / "robot_sdk"
    sdk.mkdir(parents=True)
    (sdk / "pyproject.toml").write_text('[project]\nname = "robot-sdk"\ndependencies = ["traj-compare~=0.1.0"]\n'
                                        '[tool.uv.sources]\ntraj-compare = { path = "../traj_compare", editable = true }\n')
    for folder in ("traj_compare", "trajectory_comparison_viewer", "toy_dev"):
        (root / folder).mkdir()
        name = "toy-dev" if folder == "toy_dev" else "traj-compare"
        (root / folder / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n')
        (root / folder / decl.FILE).write_text('role = "viewer"\n')
    pinned = sdk_packages(root, sdk)
    assert pinned == ["traj_compare"]
    assert declared_packages(root, pinned) == ["toy_dev"]


# ------------------------------------------------------------------------------------------ versioning/1 (2026-12-12)


def only(issues, rule, severity):
    assert rules(issues) == [rule], issues
    assert all(i["severity"] == severity for i in issues)
    return issues[0]["message"]


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_a_non_semver_version_goes_red(repo):
    edit(repo / "pyproject.toml", 'version = "0.2.0"', 'version = "0.2"')
    assert "'0.2'" in only(lint(repo), "version-semver", "fail")


def test_a_dynamic_version_goes_red(repo):
    edit(repo / "pyproject.toml", 'version = "0.2.0"', 'dynamic = ["version"]')
    assert "dynamic" in only(lint(repo), "version-semver", "fail")


def test_no_changelog_goes_red(repo):
    (repo / "CHANGELOG.md").unlink()
    assert "CHANGELOG.md" in only(lint(repo), "changelog", "fail")


def test_changelog_without_marker_or_towncrier_or_changes_goes_red(repo):
    edit(repo / "CHANGELOG.md", "<!-- towncrier release notes start -->\n", "")
    assert "start marker" in only(lint(repo), "changelog", "fail")
    edit(repo / "CHANGELOG.md", "## 0.2.0", "<!-- towncrier release notes start -->\n\n## 0.2.0")
    edit(repo / "pyproject.toml", 'directory = "changes"', 'directory = "newsfragments"')
    assert "[tool.towncrier]" in only(lint(repo), "changelog", "fail")
    edit(repo / "pyproject.toml", 'directory = "newsfragments"', 'directory = "changes"')
    (repo / "changes" / "README.md").unlink()
    (repo / "changes").rmdir()
    assert "changes/ folder" in only(lint(repo), "changelog", "fail")


def test_a_changelog_behind_the_version_goes_red(repo):
    edit(repo / "pyproject.toml", 'version = "0.2.0"', 'version = "0.3.0"')
    subprocess.run(["git", "-C", str(repo), "tag", "v0.3.0"], check=True)
    message = only(lint(repo), "changelog-current", "fail")
    assert "0.2.0" in message and "0.3.0" in message


def test_an_untagged_version_warns(repo):
    subprocess.run(["git", "-C", str(repo), "tag", "-d", "v0.2.0"], check=True, capture_output=True)
    assert "v0.2.0" in only(lint(repo), "version-tagged", "warn")


def test_mkdocs_without_a_changelog_page_warns_and_no_mkdocs_is_fine(repo):
    edit(repo / "mkdocs.yml", "  - Changelog: changelog.md\n", "")
    only(lint(repo), "changelog-docs", "warn")
    (repo / "mkdocs.yml").unlink()
    assert lint(repo) == []


def test_a_member_source_on_a_branch_warns(repo):
    edit(repo / "pyproject.toml", 'tag = "v0.37.0"', 'branch = "main"')
    assert "robot-msgs" in only(lint(repo), "pinned-sources", "warn")


def test_the_six_versioning_rules_are_in_the_graphs_lint_rules():
    ids = {r["id"] for r in conformance.rule_rows()}
    assert {"version-semver", "changelog", "changelog-current", "version-tagged", "changelog-docs",
            "pinned-sources"} <= ids  # fmt: skip


# A package rendered from package_template (versioning/1 landed there 2026-12-12, 4055cfb) passes all six versioning
# rules: single-language (pyproject at the root) and lanes (version + [tool.towncrier] in python/pyproject.toml,
# CHANGELOG.md and changes/ at the root). Skipped where copier or a package_template checkout is missing (CI).
VERSIONING_RULES = {"version-semver", "changelog", "changelog-current", "version-tagged", "changelog-docs",
                    "pinned-sources"}  # fmt: skip
TEMPLATE = next((p for p in (SDK.parent / "package_template", pathlib.Path.home() / "package_template")
                 if (p / "copier.yml").is_file()), None)  # fmt: skip


# WHY uvx first: the template's multiselect `languages` answer needs a current copier (pipx's 9.6.0 rejects it).
COPIER = ["uvx", "copier"] if shutil.which("uvx") else ["copier"] if shutil.which("copier") else None


@pytest.mark.skipif(TEMPLATE is None or COPIER is None, reason="needs copier + a package_template checkout")
@pytest.mark.parametrize("languages", ['["python"]', '["python","js"]'])
def test_a_package_rendered_from_package_template_passes_the_versioning_rules(tmp_path, languages):
    target = tmp_path / "toy_pkg"
    # --skip-tasks: the template's tasks write the vault and GitHub's About link; none of them shape versioning.
    subprocess.run([*COPIER, "copy", "--trust", "--defaults", "--skip-tasks", "--vcs-ref=HEAD", "-d", "name=toy-pkg",
                    "-d", "one_line=toy in → toy out", "-d", f"languages={languages}", str(TEMPLATE), str(target)],
                   check=True, capture_output=True)  # fmt: skip
    lanes = "js" in languages
    assert (target / "python" / "pyproject.toml").is_file() == lanes and (target / "CHANGELOG.md").is_file()
    assert (target / ".github" / "workflows" / "changes.yml").is_file()
    git = ["git", "-C", str(target), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(target)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "Release 0.1.0"], check=True)
    subprocess.run([*git, "tag", "-a", "v0.1.0", "-m", "Release 0.1.0"], check=True)  # what tools/release.py does
    issues = lint(target)
    assert [i for i in issues if i["rule"] in VERSIONING_RULES] == []
    assert conformance.versioning_issues(target, ROWS) == []
