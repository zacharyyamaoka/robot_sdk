"""How current is the published directory? Compare every member's live main (one `git ls-remote` each) with the commit
the published graph recorded for it, and write data/freshness.json for the site. Solution 1 of the robot-sdk agent
(github.com/zacharyyamaoka/robot_sdk_agent, solutions/s1).

    python3 tools/refresh/freshness.py              # check the published graph (origin/gh-pages) against live mains
    python3 tools/refresh/freshness.py --act        # ... and, in CI: dispatch a full refresh when a member moved,
                                                    #     else publish freshness.json alone when it is due (heartbeat)
    python3 tools/refresh/freshness.py --act --loop # CI: check every 2 min for ~50 min, then dispatch the next loop

Run by .github/workflows/detect-member-pushes.yml as a self-chaining loop; tools/refresh/refresh.py calls `freshness()`
too, so every full refresh publishes a freshness.json checked against the graph it is publishing.

WHY a loop and not a 10-minute cron (measured 2026-11-30): GitHub ran s0's "hourly" `17 * * * *` only 15 times in 5
days (gaps of 6 to 15 hours), and a new `*/10` schedule did not fire once in its first 25 minutes. GitHub's scheduler
drops runs under load; a workflow_dispatch from the job token is not dropped. So one job checks every 2 minutes for
~50 minutes and then dispatches its own successor; the cron stays only to restart a broken chain.

WHY a detector and not only the hourly refresh (Zach, 2026-11-30: "one thing we want is for the website to never be
stale"): a full refresh clones ~30 repos and takes ~90 s of runner time; `git ls-remote` of the same repos takes ~3 s
and needs no secret. So the cheap check runs often and the expensive rebuild runs only when something moved; the hourly
refresh stays as the backstop. Without a token in each member repo (Zach's step, docs/freshness.md) a push cannot
notify robot_sdk itself, so the loop's 2 minutes (+ ~2 min rebuild) is the floor this file can reach.
WHY freshness.json is its own file: graph.json keeps its old bytes (and `generated`) when nothing changed, so
`generated` says when the facts last changed, not when they were last confirmed. The site shows both.
WHY "unreachable" is its own state (truthful rendering): a private member cannot be cloned or ls-remoted with the job
token, so its row is a snapshot that cannot refresh; the site must say so, never show it as current.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SDK = Path(__file__).resolve().parents[2]
OWNER = "zacharyyamaoka"
BRANCH = "gh-pages"
SCHEMA = "robot-sdk-freshness/1"
CHECK_MINUTES = 2  # the loop's interval
LOOP_MINUTES = 50  # one job's budget, then it dispatches its successor (job timeout 60)
BACKSTOP_MINUTES = 60  # refresh-directory.yml's hourly cron
CEILING_MINUTES = 120  # data older than this triggers a refresh even when no member moved (the backstop missed)
HEARTBEAT_MINUTES = 30  # publish freshness.json alone at most this often when nothing changed
WORKFLOW = "refresh-directory.yml"
# WHY retries (run 46797226718, 2026-12-02): one HTTP 500 from GitHub's dispatch API turned the job red and, since the
# loop dispatches its own successor, ended the chain until the flaky */30 cron happened to restart it.
DISPATCH_ATTEMPTS = 3
DISPATCH_BACKOFF_S = 30


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def age_minutes(stamp: str | None, at: str) -> float | None:
    try:
        return (dt.datetime.fromisoformat(at) - dt.datetime.fromisoformat(stamp)).total_seconds() / 60
    except (TypeError, ValueError):
        return None


def members(graph: dict) -> list[dict]:
    """robot_sdk itself, every package and every agent the graph lists, with the GitHub repo each one lives in (a
    package's repo may have another name: cad2robot lives in cad-exporter)."""
    rows = [{"id": "robot_sdk", "kind": "directory", "repo": "robot_sdk", "upstream_missing": False}]
    for kind, items in (("package", graph.get("packages", [])), ("agent", graph.get("agents", []))):
        for item in items:
            url = (item.get("repo_url") or "").rstrip("/")
            repo = url.rsplit("/", 1)[-1] if url.startswith(f"https://github.com/{OWNER}/") else item["id"]
            rows.append({"id": item["id"], "kind": kind, "repo": repo, "upstream_missing": item.get("upstream") == "missing"})
    return rows


def live_head(repo: str) -> str | None:
    """main's head (else the default branch's) as the world sees it, or None when the repo can't be read without a
    token: private, or not pushed yet. WHY outside any checkout: actions/checkout leaves the job token in the
    workspace's git config; the answer must be what an anonymous reader gets."""
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", f"https://github.com/{OWNER}/{repo}.git",
                               "refs/heads/main", "HEAD"], cwd=empty, capture_output=True, text=True, timeout=60,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"})  # fmt: skip
    if done.returncode:
        return None
    refs = dict(reversed(line.split("\t")) for line in done.stdout.splitlines() if "\t" in line)
    return refs.get("refs/heads/main") or refs.get("HEAD")


def check(graph: dict) -> list[dict]:
    """Each member: recorded (the graph's sources), live (main now), and a state:
    current | stale (main moved past the recorded commit, or the graph marks a now-public repo missing) |
    unreachable (can't refresh: private repo, or not public yet; the row is the last snapshot)."""
    rows = members(graph)
    sources = graph.get("sources", {})
    with ThreadPoolExecutor(16) as pool:
        heads = list(pool.map(lambda r: live_head(r["repo"]), rows))
    out = []
    for row, head in zip(rows, heads):
        recorded = sources.get(row["id"])
        base = (recorded or "").removesuffix("-dirty")
        if head is None:
            state, detail = "unreachable", (f"can't refresh: private repo (github.com/{OWNER}/{row['repo']} is not public); "
                                            + (f"showing the last snapshot @ {recorded}" if recorded else "no snapshot recorded"))
        elif recorded and recorded.endswith("-dirty"):
            state, detail = "stale", f"recorded from an uncommitted checkout ({recorded}); main is {head[:7]}"
        elif not recorded:
            state, detail = "stale", f"no commit recorded; main is {head[:7]}"
        elif not head.startswith(base):
            state, detail = "stale", f"recorded {base[:7]}, main is {head[:7]}"
        elif row["upstream_missing"]:
            state, detail = "stale", f"public now ({head[:7]}), still marked missing upstream"
        else:
            state, detail = "current", f"main is {head[:7]}"
        out.append({"id": row["id"], "kind": row["kind"], "repo": row["repo"], "recorded": recorded,
                    "live": head[:7] if head else None, "state": state, "detail": detail})
    return out


def freshness(graph: dict, refreshed: str | None, refresh_run: str | None, checked_rows: list[dict] | None = None) -> dict:
    """The freshness.json document. `refreshed` = when a full refresh last rebuilt graph.json from fresh clones (the
    data is as of then); `checked` = when the members' mains were last compared with it (now)."""
    rows = check(graph) if checked_rows is None else checked_rows
    counts = {s: sum(r["state"] == s for r in rows) for s in ("current", "stale", "unreachable")}
    return {
        "schema": SCHEMA,
        "refreshed": refreshed,
        "refresh_run": refresh_run,
        "checked": now(),
        "check_run": run_url(),
        "graph_generated": graph.get("generated"),
        "cadence": {"check_minutes": CHECK_MINUTES, "heartbeat_minutes": HEARTBEAT_MINUTES, "backstop_minutes": BACKSTOP_MINUTES,
                    "ceiling_minutes": CEILING_MINUTES},
        "summary": counts,
        "members": rows,
    }


def run_url() -> str | None:
    server, repo, run_id = (os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    return f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else None


def git(*args: str, env: dict | None = None, check_ok: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", *args], cwd=SDK, capture_output=True, text=True, env=env)
    if check_ok and done.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done


def fetch_published() -> None:
    git("fetch", "--quiet", "--depth", "1", "origin", f"+{BRANCH}:refs/remotes/origin/{BRANCH}", check_ok=False)


def published(path: str) -> dict | None:
    done = git("show", f"origin/{BRANCH}:{path}", check_ok=False)
    try:
        return json.loads(done.stdout) if done.returncode == 0 else None
    except json.JSONDecodeError:
        return None


def publish_alone(doc: dict, attempts: int = 3) -> str:
    """Commit data/freshness.json onto gh-pages' current tree, nothing else changed. A rejected push (the full refresh
    published in the same moment) re-reads the new tip and tries again; never a force push."""
    body = (json.dumps(doc, indent=1) + "\n").encode()
    for attempt in range(1, attempts + 1):
        with tempfile.TemporaryDirectory() as scratch:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
            git("read-tree", f"origin/{BRANCH}", env=env)
            blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=SDK, input=body, capture_output=True,
                                  check=True).stdout.decode().strip()  # fmt: skip
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},data/freshness.json", env=env)
            tree = git("write-tree", env=env).stdout.strip()
        parent = git("rev-parse", f"origin/{BRANCH}").stdout.strip()
        commit = git("commit-tree", tree, "-p", parent, "-m", "site: data/freshness.json, members checked (tools/refresh/freshness.py)").stdout.strip()
        if git("push", "origin", f"{commit}:refs/heads/{BRANCH}", check_ok=False).returncode == 0:
            return f"published freshness.json alone: {BRANCH} -> {commit[:9]}" + (f" on attempt {attempt}" if attempt > 1 else "")
        fetch_published()
    raise SystemExit(f"git push of freshness.json to {BRANCH} rejected {attempts} times")


def refresh_pending() -> bool:
    """A refresh run already queued or running catches whatever moved; don't queue another."""
    for status in ("queued", "in_progress"):
        done = subprocess.run(["gh", "run", "list", "--workflow", WORKFLOW, "--status", status, "--json", "databaseId"],
                              cwd=SDK, capture_output=True, text=True)  # fmt: skip
        if done.returncode == 0 and json.loads(done.stdout or "[]"):
            return True
    return False


def keep_schedules_alive() -> list[str]:
    """WHY (GitHub: a public repo's scheduled workflows are disabled after 60 days without repository activity): an
    `enable` call on an enabled workflow is a no-op that resets that clock. Once per loop (about hourly)."""
    out = []
    for workflow in (WORKFLOW, "detect-member-pushes.yml"):
        done = subprocess.run(["gh", "workflow", "enable", workflow], cwd=SDK, capture_output=True, text=True)
        out.append(f"keepalive {workflow}: " + ("ok" if done.returncode == 0 else (done.stderr.strip() or "failed")))
    return out


def dispatch(workflow: str) -> str:
    """`gh workflow run <workflow>` on main, retried on failure: "" when it went out, else the last error."""
    error = ""
    for attempt in range(DISPATCH_ATTEMPTS):
        if attempt:
            time.sleep(DISPATCH_BACKOFF_S * attempt)
        done = subprocess.run(["gh", "workflow", "run", workflow, "--ref", "main"], cwd=SDK, capture_output=True, text=True)
        if done.returncode == 0:
            return ""
        error = done.stderr.strip() or f"exit {done.returncode}"
    return error


def decide(previous: dict | None, rows: list[dict], at: str) -> tuple[bool, str]:
    """(refresh?, why). A member moved, the data is older than the ceiling, or there is no record yet."""
    moved = [r for r in rows if r["state"] == "stale"]
    if moved:
        return True, "moved: " + ", ".join(f"{r['id']} ({r['detail']})" for r in moved)
    if previous is None:
        return True, "no freshness.json published yet"
    age = age_minutes(previous.get("refreshed"), at)
    if age is None or age > CEILING_MINUTES:
        return True, f"data is {'of unknown age' if age is None else f'{age:.0f} min old'} (ceiling {CEILING_MINUTES} min)"
    return False, f"nothing moved; data {age:.0f} min old"


def once(argv: list[str]) -> list[str]:
    fetch_published()
    graph = published("data/graph.json")
    if graph is None:
        raise SystemExit(f"no data/graph.json on origin/{BRANCH}")
    previous = published("data/freshness.json")
    at = now()
    rows = check(graph)
    refresh, why = decide(previous, rows, at)
    lines = [f"checked {len(rows)} members at {at}: " + ", ".join(f"{s} {sum(r['state'] == s for r in rows)}" for s in ("current", "stale", "unreachable")),
             f"decision: {'refresh' if refresh else 'no refresh'} ({why})"]
    lines += [f"- {r['id']}: {r['state']} ({r['detail']})" for r in rows if r["state"] != "current"]
    if "--act" in argv:
        if refresh:
            if refresh_pending():
                lines.append(f"a {WORKFLOW} run is already queued or running: not dispatching another")
            else:
                error = dispatch(WORKFLOW)
                if error:
                    raise SystemExit(f"could not dispatch {WORKFLOW}: {error}")
                lines.append(f"dispatched {WORKFLOW}")
        else:
            states = lambda doc: {r["id"]: r["state"] for r in (doc or {}).get("members", [])}  # noqa: E731
            last = age_minutes((previous or {}).get("checked"), at)
            if states(previous) != {r["id"]: r["state"] for r in rows} or last is None or last >= HEARTBEAT_MINUTES:
                doc = freshness(graph, previous.get("refreshed"), previous.get("refresh_run"), rows)
                lines.append(publish_alone(doc))
            else:
                lines.append(f"freshness.json checked {last:.0f} min ago and unchanged: heartbeat not due ({HEARTBEAT_MINUTES} min)")
    return lines


def main(argv: list[str]) -> int:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if "--loop" not in argv:
        lines = once(argv)
        print("\n".join(lines))
        if summary:
            Path(summary).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 0
    log = keep_schedules_alive() if "--act" in argv else []
    print("\n".join(log), flush=True)
    start = time.monotonic()
    failed = []
    while True:
        try:
            lines = once(argv)
        except SystemExit as broke:  # WHY: a broken check or publish keeps the run red, but never ends the chain
            lines = [str(broke)]
            failed.append(lines[0])
        print("\n".join(lines), flush=True)
        if any(not line.startswith(("- ", "checked ")) for line in lines):
            log += [line for line in lines if not line.startswith("- ")]
        if time.monotonic() - start + CHECK_MINUTES * 60 > LOOP_MINUTES * 60:
            break
        time.sleep(CHECK_MINUTES * 60)
    if "--act" in argv:
        error = dispatch("detect-member-pushes.yml")
        log.append("dispatched the next loop" if not error else f"could not dispatch the next loop: {error}")
        print(log[-1])
    if summary:
        Path(summary).write_text("\n".join(log) + "\n", encoding="utf-8")
    if failed:
        print(f"{len(failed)} check(s) broke this loop; the last: {failed[-1]}")
    return 0 if "--act" not in argv or (log[-1] == "dispatched the next loop" and not failed) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
