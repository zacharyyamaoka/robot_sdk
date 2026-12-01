"""Fail if any path in a git tree is one Windows cannot check out.

    python tools/check_windows_names.py                      # the repo you are in, at HEAD
    python tools/check_windows_names.py ../robot_msgs --ref origin/main
    python tools/check_windows_names.py --packages           # robot_sdk + every pinned package, at its pinned commit
    python tools/check_windows_names.py --json --max-path 180 --symlinks error ...

Reads the tree with `git ls-tree -r -z <ref>`, so it needs no checkout: it works on a repo Windows cannot check out,
and on a package at the commit robot_sdk pins. Exit 0 clean (warnings allowed), 1 on any error, 2 on bad usage (a bad
flag, a folder that is not a git repo, a ref that does not exist). Standard library only.

Rules, on every component of every path (a folder is reported once, at the folder):
- reserved-character: < > : " \\ | ? * or a control character (0 to 31). One such name and git aborts the WHOLE
  checkout on Windows, not just that file.
- trailing-dot-or-space: a component ending in "." or " " (Windows strips them, so the name it writes is not git's).
- reserved-name: CON PRN AUX NUL CONIN$ CONOUT$ COM1-9 LPT0-9, any case, with or without an extension, and with
  spaces before the extension: aux.txt, nul.tar.gz and "con .txt" are all the device. This is the list Git for
  Windows refuses at checkout (is_valid_win32_path() in compat/mingw.c): LPT takes any digit (isdigit), COM only 1-9,
  so LPT0 is an error and COM0 is not. The superscript COM¹²³ LPT¹²³ are flagged too, as pre-commit-hooks' regex
  does; Windows reserves them but Git for Windows does not refuse them, so they are a harmless extra.
- case-conflict: two names in one folder that differ only by case (files or folders); Windows keeps one of them.
- path-too-long: a path over --max-path (default 200) UTF-16 units. WHY 200: Windows' limit is 260 with the checkout
  folder in front of the path, and UTF-16 units because that is what Windows counts.
- symlink (git mode 120000): a WARNING by default (--symlinks error|warn|ignore). WHY a warning: git on Windows checks a
  symlink out as a small text file holding the target unless Developer Mode is on; it does not stop the checkout, and
  replacing a deliberate link is a design decision, not a rename.

Stock parts first. What each rule has off the shelf, and why this is still a small tool of its own:

| Rule | Stock part | Missing |
|---|---|---|
| reserved-character | pre-commit-hooks `check-illegal-windows-names` (a filename regex, `language: fail`) | runs on the files pre-commit passes from a working tree; cannot read a tree by ref |
| trailing-dot-or-space | the same regex | the same |
| reserved-name | the same regex | the same |
| case-conflict | pre-commit-hooks `check-case-conflict` | reads `git ls-files` (the index of a checkout), not a tree by ref |
| path-too-long | none (git's `core.longpaths` only lifts the limit on the Windows machine) | the whole rule |
| symlink | pre-commit-hooks `check-symlinks` (broken links on disk) and `destroyed-symlinks` (links turned into files) | neither flags a link as such, both need a checkout |
| (all) | git's `core.protectNTFS` | in Git for Windows it turns on the whole name check at checkout (`is_valid_win32_path()` in `compat/mingw.c`: reserved and control characters, a trailing dot or space, device names; `verify_path` in `read-cache.c` also refuses a backslash); on Linux it does none of that, so it is the abort on the Windows machine, not a lint you can run before checkout or on a tree by ref |

The deciding constraint is that the check has to run on a git TREE without a checkout (a repo Windows cannot check out,
a package at its pinned commit) and over many repos in one command; the hooks need a working tree and the pre-commit
framework, so they cannot. This tool keeps check-case-conflict's folder-aware comparison and the regex's characters
and trailing dot or space, but takes its device names from what aborts a real Git for Windows checkout rather than
from the regex: it adds CONIN$, CONOUT$ and "con .txt" (which the regex passes) and leaves COM0 clean (which the regex
flags). It reads everything from `git ls-tree` instead of a working tree.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass

SDK = pathlib.Path(__file__).resolve().parents[1]
GRAPH = SDK / "site" / "data" / "graph.json"
SCHEMA = "windows-names/1"
SYMLINK_MODE = "120000"
DEFAULT_MAX_PATH = 200

RESERVED_CHARACTERS = set('<>:"\\|?*') | {chr(code) for code in range(32)}
# WHY this list: it is what Git for Windows refuses at checkout (is_valid_win32_path() in compat/mingw.c), and one
# refused name aborts the whole checkout. There LPT takes isdigit (LPT0-9) but COM only '1'-'9', so COM0 is NOT a
# device to git and stays clean (pre-commit-hooks' regex flags it). CONIN$/CONOUT$ are console devices, and mingw.c
# skips spaces after the name before the extension, so "con .txt" is CON. The superscripts COM¹²³ LPT¹²³ are reserved
# by Windows and flagged by the hooks' regex, but git does not refuse them: kept as a harmless extra.
RESERVED_NAME = re.compile(r"(CONIN\$|CONOUT\$|CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[0-9¹²³]) *(\..*)?", re.IGNORECASE)


class UsageError(Exception):
    """A folder that is not a git repo or a ref that does not exist: exit 2, like a bad flag."""


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str


@dataclass(frozen=True)
class Problem:
    severity: str  # "error" or "warning"
    rule: str
    path: str
    detail: str


@dataclass(frozen=True)
class RepoReport:
    repo: str
    ref: str
    commit: str
    paths: int
    problems: list[Problem]


def parse_ls_tree(raw: bytes) -> list[Entry]:
    """`git ls-tree -r -z` output: `<mode> <type> <object>\\t<path>` records ended by NUL; a path may hold tabs."""
    found = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        header, path = record.split(b"\t", 1)
        mode = header.split(b" ", 1)[0].decode("ascii")
        found.append(Entry(path.decode("utf-8", "surrogateescape"), mode))
    return found


def folders_of(path: str) -> list[str]:
    parts = path.split("/")
    return ["/".join(parts[:depth]) for depth in range(1, len(parts))]


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def shown(text: str) -> str:
    """A path with its control characters escaped, so a printed line stays one line."""
    return "".join(f"\\x{ord(character):02x}" if ord(character) < 32 else character for character in text)


def component_problems(path: str) -> list[Problem]:
    name = path.rsplit("/", 1)[-1]
    found = []
    if bad := sorted(set(name) & RESERVED_CHARACTERS):
        found.append(Problem("error", "reserved-character", path, "holds " + " ".join(shown(c) for c in bad)))
    if name.endswith((".", " ")):
        found.append(Problem("error", "trailing-dot-or-space", path, f"ends in {name[-1]!r}"))
    if device := RESERVED_NAME.fullmatch(name):
        found.append(Problem("error", "reserved-name", path, f"{device.group(1).upper()} is a Windows device"))
    return found


def case_problems(every_path: set[str]) -> list[Problem]:
    """Names in the same folder that differ only by case. Compared per folder, so two clashing folders are reported
    once, at the folders, and not again for every file under them."""
    groups: dict[tuple[str, str], set[str]] = {}
    for path in every_path:
        folder, _, name = path.rpartition("/")
        groups.setdefault((folder, name.lower()), set()).add(path)
    found = []
    for members in groups.values():
        if len(members) > 1:
            for path in sorted(members):
                others = ", ".join(sorted(members - {path}))
                found.append(Problem("error", "case-conflict", path, f"same name on Windows as {others}"))
    return found


def problems(entries: list[Entry], max_path: int = DEFAULT_MAX_PATH, symlinks: str = "warn") -> list[Problem]:
    files = {entry.path for entry in entries}
    every_path = files | {folder for path in files for folder in folders_of(path)}
    found = []
    for path in sorted(every_path):
        found += component_problems(path)
    found += case_problems(every_path)
    for entry in entries:
        if (length := utf16_length(entry.path)) > max_path:
            found.append(Problem("error", "path-too-long", entry.path, f"{length} > {max_path} characters"))
        if entry.mode == SYMLINK_MODE and symlinks != "ignore":
            severity = "error" if symlinks == "error" else "warning"
            found.append(Problem(severity, "symlink", entry.path,
                                 "checked out as a text file on Windows unless Developer Mode is on"))
    return sorted(found, key=lambda problem: (problem.severity != "error", problem.rule, problem.path))


def git(repo: pathlib.Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if done.returncode:
        raise UsageError(f"{repo}: git {' '.join(args)}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def lint_repo(repo: pathlib.Path, ref: str = "HEAD", max_path: int = DEFAULT_MAX_PATH,
              symlinks: str = "warn") -> RepoReport:
    if not pathlib.Path(repo).is_dir():
        raise UsageError(f"{repo}: no such folder")
    commit = git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").decode().strip()
    entries = parse_ls_tree(git(repo, "ls-tree", "-r", "-z", "--full-tree", commit))
    return RepoReport(str(repo), ref, commit, len(entries), problems(entries, max_path, symlinks))


def pinned_packages() -> list[tuple[str, str | None]]:
    """Every pinned package and the commit the published directory was built from (site/data/graph.json `sources`).
    WHY: the same registry as the directory refresh (pyproject's [tool.uv.sources]), never a second list."""
    sys.path.insert(0, str(SDK / "tools" / "refresh"))
    from refresh import pinned_repos

    try:
        commits = json.loads(GRAPH.read_text(encoding="utf-8")).get("sources", {})
    except (OSError, json.JSONDecodeError):
        commits = {}
    return [(name, commits.get(name)) for name in pinned_repos()]


def has_commit(repo: pathlib.Path, commit: str) -> bool:
    try:
        git(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
        return True
    except UsageError:
        return False


def targets(arguments: argparse.Namespace) -> tuple[list[tuple[pathlib.Path, str]], list[str]]:
    """(repo, ref) pairs to lint, and notes about what was skipped or substituted."""
    chosen = [(pathlib.Path(repo), arguments.ref or "HEAD") for repo in arguments.repos]
    notes = []
    if arguments.packages:
        if not arguments.repos:
            chosen.append((SDK, arguments.ref or "HEAD"))
        for name, pinned in pinned_packages():
            repo = SDK.parent / name
            if not (repo / ".git").exists():
                notes.append(f"{name}: skipped, no checkout at {repo}")
            elif arguments.ref:
                chosen.append((repo, arguments.ref))
            elif pinned and has_commit(repo, pinned):
                chosen.append((repo, pinned))
            else:
                notes.append(f"{name}: pinned commit {pinned or '(none)'} not in the local clone; linted HEAD")
                chosen.append((repo, "HEAD"))
    elif not arguments.repos:
        chosen.append((pathlib.Path("."), arguments.ref or "HEAD"))
    return chosen, notes


def as_json(report: RepoReport) -> dict:
    def rows(severity: str) -> list[dict]:
        return [{"rule": p.rule, "path": p.path, "detail": p.detail} for p in report.problems if p.severity == severity]

    return {"repo": report.repo, "ref": report.ref, "commit": report.commit, "paths": report.paths,
            "errors": rows("error"), "warnings": rows("warning")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("repos", nargs="*", help="git repos to lint (default: this one)")
    parser.add_argument("--ref", help="the commit, branch or tag to lint (default HEAD; with --packages, each pin)")
    parser.add_argument("--packages", action="store_true", help="also lint every pinned package's sibling checkout")
    parser.add_argument("--max-path", type=int, default=DEFAULT_MAX_PATH, help="longest relative path allowed")
    parser.add_argument("--symlinks", choices=("error", "warn", "ignore"), default="warn")
    parser.add_argument("--json", action="store_true", help="one JSON document instead of lines")
    arguments = parser.parse_args(argv)

    chosen, notes = targets(arguments)
    try:
        reports = [lint_repo(repo, ref, arguments.max_path, arguments.symlinks) for repo, ref in chosen]
    except UsageError as error:
        print(error, file=sys.stderr)
        return 2
    errors = sum(p.severity == "error" for report in reports for p in report.problems)
    warnings = sum(p.severity == "warning" for report in reports for p in report.problems)
    if arguments.json:
        print(json.dumps({"schema": SCHEMA, "settings": {"max_path": arguments.max_path, "symlinks": arguments.symlinks},
                          "errors": errors, "warnings": warnings, "notes": notes,
                          "repos": [as_json(report) for report in reports]}, indent=1, ensure_ascii=False))
    else:
        for report in reports:
            counts = [sum(p.severity == s for p in report.problems) for s in ("error", "warning")]
            print(f"{report.repo} @ {report.ref} ({report.commit[:9]}): {report.paths} paths, "
                  f"{counts[0]} errors, {counts[1]} warnings")
            for problem in report.problems:
                label = "ERROR" if problem.severity == "error" else "warn "
                print(f"  {label} {problem.rule:<22} {shown(problem.path)}  ({problem.detail})")
        for note in notes:
            print(f"note: {note}")
        print("windows names OK" if not errors else f"{errors} path(s) Windows cannot check out")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
