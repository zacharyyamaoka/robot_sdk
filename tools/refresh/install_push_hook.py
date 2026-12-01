"""Roll the member push hook out to every public member repo: set the ROBOT_SDK_DISPATCH_TOKEN secret and commit the
six-line caller workflow (.github/workflows/notify-robot-sdk.yml) to its main. Solution 1 of the robot-sdk agent.

    python3 tools/refresh/install_push_hook.py                       # dry run: which repos, what it would do
    python3 tools/refresh/install_push_hook.py --apply < token.txt  # token on stdin

Reads the token from stdin (never an argument: it would land in shell history). Needs `gh` logged in as the owner with
the `workflow` scope (a commit that adds a workflow file). Private members are skipped: robot_sdk's CI cannot clone them,
so a refresh they trigger could not update their row. Re-running is safe: an unchanged caller file is not re-committed.
WHY a script (Zach's standing rule, feedback_do_the_work_yourself): the token is his step; everything after it is one
command. Setup and the token's exact settings: docs/freshness.md.
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from freshness import OWNER, members  # noqa: E402

GRAPH_URL = f"https://{OWNER}.github.io/robot_sdk/data/graph.json"
PATH = ".github/workflows/notify-robot-sdk.yml"
CALLER = """# Tell robot_sdk this repo's main moved, so robotsdk.dev rebuilds within ~2 minutes (robot_sdk docs/freshness.md).
name: notify-robot-sdk
on: {push: {branches: [main]}}
jobs:
  notify:
    uses: zacharyyamaoka/robot_sdk/.github/workflows/notify-robot-sdk.yml@main
    secrets: inherit
"""


def gh(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True)


def public(repo: str) -> bool:
    done = gh("api", f"repos/{OWNER}/{repo}", "--jq", ".private")
    return done.returncode == 0 and done.stdout.strip() == "false"


def main(argv: list[str]) -> int:
    apply = "--apply" in argv
    token = sys.stdin.read().strip() if apply else ""
    if apply and not token.startswith(("github_pat_", "ghp_")):
        raise SystemExit("--apply reads the token on stdin (github_pat_…); got nothing usable")
    graph = json.loads(urllib.request.urlopen(GRAPH_URL, timeout=30).read())
    repos = sorted({m["repo"] for m in members(graph) if m["repo"] != "robot_sdk"})
    for repo in repos:
        if not public(repo):
            print(f"skip   {repo}: private (robot_sdk's CI can't clone it, so a push there can't refresh its row)")
            continue
        if not apply:
            print(f"would  {repo}: set secret ROBOT_SDK_DISPATCH_TOKEN, commit {PATH}")
            continue
        secret = gh("secret", "set", "ROBOT_SDK_DISPATCH_TOKEN", "-R", f"{OWNER}/{repo}", stdin=token)
        have = gh("api", f"repos/{OWNER}/{repo}/contents/{PATH}")
        sha = json.loads(have.stdout).get("sha") if have.returncode == 0 else None
        same = have.returncode == 0 and base64.b64decode(json.loads(have.stdout)["content"]).decode() == CALLER
        if same:
            wrote = "caller already current"
        else:
            body = {"message": "notify robot_sdk on push to main (robot_sdk docs/freshness.md)",
                    "content": base64.b64encode(CALLER.encode()).decode(), **({"sha": sha} if sha else {})}
            put = gh("api", "-X", "PUT", f"repos/{OWNER}/{repo}/contents/{PATH}", "--input", "-", stdin=json.dumps(body))
            wrote = "caller committed" if put.returncode == 0 else f"caller FAILED: {put.stderr.strip()}"
        print(f"{'ok' if secret.returncode == 0 else 'FAIL':6} {repo}: secret {'set' if secret.returncode == 0 else 'FAILED ' + secret.stderr.strip()}; {wrote}")
    if not apply:
        print("dry run: nothing changed. Add --apply and pipe the token on stdin (docs/freshness.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
