"""tools/check_windows_names.py: every path in a git tree must be a path Windows can check out.

Each rule is proved on made-up paths (pure functions, no git), then the command is run end to end on a real scratch
repo built in the test's temp folder (Linux can create every one of these names), linted by ref with no checkout.

WHY by tree and not by working copy: a repo whose tree holds one bad name cannot be checked out on Windows at all, and
robot_sdk lints other packages at the commit it pins, so the check has to read `git ls-tree`, never the disk.
"""

import json
import os
import pathlib
import subprocess
import sys

import pytest

SDK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK / "tools"))

import check_windows_names as names  # noqa: E402

TOOL = SDK / "tools" / "check_windows_names.py"


def entries(*paths: str, symlinks: tuple[str, ...] = ()) -> list:
    return [names.Entry(path, "100644") for path in paths] + [names.Entry(path, "120000") for path in symlinks]


def rules_found(found) -> list[tuple[str, str, str]]:
    return sorted((problem.severity, problem.rule, problem.path) for problem in found)


def errors_of(*paths: str, **options) -> list[tuple[str, str]]:
    return sorted((p.rule, p.path) for p in names.problems(entries(*paths), **options) if p.severity == "error")


# ------------------------------------------------------------------------------------------------ one test per rule


@pytest.mark.parametrize("character", list('<>:"\\|?*'))
def test_each_reserved_character_is_an_error(character):
    assert errors_of(f"docs/report{character}draft.md") == [("reserved-character", f"docs/report{character}draft.md")]


@pytest.mark.parametrize("code", [0, 1, 9, 31])
def test_control_characters_are_errors(code):
    path = f"data/run{chr(code)}one.csv"
    assert errors_of(path) == [("reserved-character", path)]


def test_a_reserved_character_in_a_folder_is_reported_once_at_the_folder():
    assert errors_of("logs/12:30/a.txt", "logs/12:30/b.txt") == [("reserved-character", "logs/12:30")]


def test_a_name_ending_in_a_space_is_an_error():
    assert errors_of("notes/plan .md ") == [("trailing-dot-or-space", "notes/plan .md ")]


def test_a_trailing_dot_in_the_middle_of_a_path_is_an_error():
    assert errors_of("src/widgets./button.py") == [("trailing-dot-or-space", "src/widgets.")]


def test_dot_names_in_the_middle_are_fine():
    assert errors_of(".github/workflows/ci.yml", "src/v1.2/a.py", "a/..b/c.txt") == []


@pytest.mark.parametrize("path", ["aux.txt", "nul.tar.gz", "CON", "src/Prn/a.py", "com1.log", "LPT9", "com¹.txt"])
def test_reserved_device_names_with_or_without_an_extension_in_any_case(path):
    found = errors_of(path)
    assert [rule for rule, _ in found] == ["reserved-name"]


# WHY these: Git for Windows' is_valid_win32_path() (compat/mingw.c) refuses them, and one refused name aborts the
# whole checkout. LPT takes any digit (isdigit), so LPT0 is refused; CONIN$ and CONOUT$ are console devices.
@pytest.mark.parametrize("path", ["lpt0", "LPT0.txt", "CONIN$", "conin$.log", "CONOUT$", "conout$.tar.gz"])
def test_device_names_git_for_windows_refuses(path):
    found = errors_of(path)
    assert [rule for rule, _ in found] == ["reserved-name"]


# WHY: mingw.c skips spaces after a device name before it looks for the extension, so 'con .txt' is the device.
@pytest.mark.parametrize("path", ["con .txt", "aux .x", "NUL   .tar.gz", "src/com1 .log/a.py"])
def test_a_device_name_then_spaces_then_an_extension_is_the_device(path):
    found = errors_of(path)
    assert [rule for rule, _ in found] == ["reserved-name"]


def test_the_detail_names_the_device_without_its_spaces():
    (problem,) = names.problems(entries("con .txt"))
    assert problem.detail == "CON is a Windows device"


@pytest.mark.parametrize("path", ["auxiliary.txt", "console.py", "com10.txt", "nul_test.py", "my_aux.txt",
                                  "com0", "COM0.txt", "conin.txt", "conout.txt", "coninx$", "con x.txt", "aux_.x"])
def test_names_that_only_start_like_a_device_are_fine(path):
    # WHY com0 is fine: Git for Windows checks COM for 1-9 only (compat/mingw.c), so COM0 does not abort a checkout.
    assert errors_of(path) == []


def test_the_stock_part_table_states_what_protectntfs_does():
    # protectNTFS turns on Git for Windows' whole name check (is_valid_win32_path), not only NTFS tricks on .git.
    for text in (names.__doc__, (SDK / "README.md").read_text(encoding="utf-8")):
        assert "refuses only NTFS tricks" not in text
    assert "is_valid_win32_path" in names.__doc__
    assert "keeps the hooks' rules (the regex's device names" not in names.__doc__


def test_two_files_differing_only_by_case_are_an_error():
    found = errors_of("docs/Readme.md", "docs/README.md")
    assert found == [("case-conflict", "docs/README.md"), ("case-conflict", "docs/Readme.md")]


def test_two_folders_differing_only_by_case_are_an_error_reported_at_the_folders():
    found = errors_of("Assets/logo.png", "assets/icon.png", "assets/more/x.png")
    assert found == [("case-conflict", "Assets"), ("case-conflict", "assets")]


def test_a_file_and_a_folder_differing_only_by_case_are_an_error():
    assert errors_of("build", "Build/out.txt") == [("case-conflict", "Build"), ("case-conflict", "build")]


def test_a_path_over_the_limit_is_an_error_and_at_the_limit_is_fine():
    at_limit = "a/" + "b" * 198
    over = "a/" + "b" * 199
    assert len(at_limit) == 200 and len(over) == 201
    assert errors_of(at_limit) == []
    assert errors_of(over) == [("path-too-long", over)]


def test_the_length_limit_is_a_setting():
    path = "x" * 50
    assert errors_of(path, max_path=49) == [("path-too-long", path)]
    assert errors_of(path, max_path=50) == []


def test_length_counts_what_windows_counts_utf16_units():
    # WHY: Windows' 260 is UTF-16 code units; an emoji is two of them though Python counts it as one character.
    path = "a/" + "😀" * 99
    assert len(path) == 101
    assert errors_of(path, max_path=199) == [("path-too-long", path)]
    assert errors_of(path, max_path=200) == []


def test_a_clean_tree_has_no_problems():
    assert names.problems(entries("README.md", "src/pkg/__init__.py", "docs/a-b_c.v2.md")) == []


# ------------------------------------------------------------------------------------------------ symlinks


def test_a_symlink_is_a_warning_by_default():
    found = names.problems(entries("README.md", symlinks=("src/external/lib",)))
    assert rules_found(found) == [("warning", "symlink", "src/external/lib")]


def test_symlinks_can_be_errors():
    found = names.problems(entries(symlinks=("lib",)), symlinks="error")
    assert rules_found(found) == [("error", "symlink", "lib")]


def test_symlinks_can_be_ignored():
    assert names.problems(entries(symlinks=("lib",)), symlinks="ignore") == []


def test_a_symlinks_own_name_is_still_checked():
    found = names.problems(entries(symlinks=("con",)), symlinks="ignore")
    assert rules_found(found) == [("error", "reserved-name", "con")]


# ------------------------------------------------------------------------------------------------ ls-tree parsing


def test_parse_ls_tree_reads_nul_separated_records_with_tabs_and_newlines_in_names():
    raw = (b"100644 blob " + b"a" * 40 + b"\tsrc/odd\tname.py\0"
           b"120000 blob " + b"b" * 40 + b"\tlink\0"
           b"160000 commit " + b"c" * 40 + b"\tvendor/sub\0"
           b"100755 blob " + b"d" * 40 + b"\tline\nbreak.sh\0")
    assert names.parse_ls_tree(raw) == [
        names.Entry("src/odd\tname.py", "100644"),
        names.Entry("link", "120000"),
        names.Entry("vendor/sub", "160000"),
        names.Entry("line\nbreak.sh", "100755"),
    ]


def git(repo: pathlib.Path, *args: str) -> str:
    environment = {**os.environ, "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.com",
                   "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.com"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=environment).stdout


@pytest.fixture
def scratch_repo(tmp_path):
    """A real repo whose first commit is clean and whose second adds a colon name, a case pair and a symlink."""
    repo = tmp_path / "example_repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("hello\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "clean")
    git(repo, "tag", "clean")
    (repo / "logs").mkdir()
    (repo / "logs" / "run 10:42.txt").write_text("x\n")
    (repo / "Notes.md").write_text("a\n")
    (repo / "notes.md").write_text("b\n")
    os.symlink("README.md", repo / "readme_link")
    git(repo, "add", "logs", "Notes.md", "notes.md", "readme_link")
    git(repo, "commit", "-q", "-m", "windows-hostile")
    return repo


def run_tool(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)


def test_a_real_repo_is_linted_by_ref(scratch_repo):
    report = names.lint_repo(scratch_repo, "HEAD")
    assert report.paths == 5
    assert rules_found(report.problems) == [
        ("error", "case-conflict", "Notes.md"),
        ("error", "case-conflict", "notes.md"),
        ("error", "reserved-character", "logs/run 10:42.txt"),
        ("warning", "symlink", "readme_link"),
    ]
    assert report.commit == git(scratch_repo, "rev-parse", "HEAD").strip()


def test_an_older_ref_is_linted_without_a_checkout(scratch_repo):
    assert names.lint_repo(scratch_repo, "clean").problems == []


def test_exit_code_is_zero_when_clean_even_with_warnings(scratch_repo):
    assert run_tool(str(scratch_repo), "--ref", "clean").returncode == 0
    clean_with_a_link = run_tool(str(scratch_repo), "--ref", "HEAD", "--max-path", "500")
    assert clean_with_a_link.returncode == 1  # the colon and the case pair are still errors
    git(scratch_repo, "rm", "-q", "--cached", "logs/run 10:42.txt", "notes.md")
    git(scratch_repo, "commit", "-q", "-m", "fix")
    only_warnings = run_tool(str(scratch_repo))
    assert only_warnings.returncode == 0, only_warnings.stdout + only_warnings.stderr
    assert "symlink" in only_warnings.stdout


def test_exit_code_is_one_on_errors_and_the_lines_name_rule_and_path(scratch_repo):
    done = run_tool(str(scratch_repo))
    assert done.returncode == 1
    assert "reserved-character" in done.stdout and "logs/run 10:42.txt" in done.stdout
    assert "case-conflict" in done.stdout and "Notes.md" in done.stdout


def test_symlinks_error_turns_the_exit_red(scratch_repo):
    git(scratch_repo, "rm", "-q", "--cached", "logs/run 10:42.txt", "notes.md")
    git(scratch_repo, "commit", "-q", "-m", "fix")
    assert run_tool(str(scratch_repo), "--symlinks", "error").returncode == 1
    ignored = run_tool(str(scratch_repo), "--symlinks", "ignore")
    assert ignored.returncode == 0 and "0 errors, 0 warnings" in ignored.stdout


@pytest.mark.parametrize("args", [["--symlinks", "maybe"], ["--max-path", "lots"], ["--no-such-flag"]])
def test_exit_code_is_two_on_bad_usage(scratch_repo, args):
    assert run_tool(str(scratch_repo), *args).returncode == 2


def test_exit_code_is_two_on_a_ref_or_repo_that_does_not_exist(scratch_repo, tmp_path):
    assert run_tool(str(scratch_repo), "--ref", "no-such-ref").returncode == 2
    assert run_tool(str(tmp_path / "not_a_repo")).returncode == 2


def test_json_shape(scratch_repo):
    done = run_tool(str(scratch_repo), "--json")
    assert done.returncode == 1
    report = json.loads(done.stdout)
    assert report["schema"] == "windows-names/1"
    assert report["settings"] == {"max_path": 200, "symlinks": "warn"}
    assert (report["errors"], report["warnings"]) == (3, 1)
    (repo,) = report["repos"]
    assert set(repo) == {"repo", "ref", "commit", "paths", "errors", "warnings"}
    assert repo["ref"] == "HEAD" and repo["paths"] == 5 and len(repo["commit"]) == 40
    assert {"rule", "path", "detail"} <= set(repo["errors"][0])
    assert [w["rule"] for w in repo["warnings"]] == ["symlink"]


def test_several_repos_from_one_command(scratch_repo, tmp_path):
    other = tmp_path / "other_repo"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    (other / "ok.txt").write_text("ok\n")
    git(other, "add", "ok.txt")
    git(other, "commit", "-q", "-m", "ok")
    report = json.loads(run_tool(str(other), str(scratch_repo), "--json").stdout)
    assert [r["paths"] for r in report["repos"]] == [1, 5]


# ------------------------------------------------------------------------------------------------ this repo


def test_robot_sdk_itself_lints_clean():
    report = names.lint_repo(SDK, "HEAD")
    assert report.paths > 0
    assert [p for p in report.problems if p.severity == "error"] == []


def test_packages_are_the_pinned_ones():
    # The same registry the directory refresh reads (pyproject's [tool.uv.sources]), never a second list.
    sys.path.insert(0, str(SDK / "tools" / "refresh"))
    import refresh

    assert [name for name, _ in names.pinned_packages()] == refresh.pinned_repos()
