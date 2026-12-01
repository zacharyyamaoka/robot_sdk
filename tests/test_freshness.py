"""tools/refresh/freshness.py: the 10-minute member check (s1 of the robot-sdk agent). Each verdict is tested both ways,
so a check that always says "current" (or always "refresh") fails here."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SDK = Path(__file__).resolve().parents[1]


def load():
    sys.path.insert(0, str(SDK / "tools" / "refresh"))
    spec = importlib.util.spec_from_file_location("freshness_under_test", SDK / "tools" / "refresh" / "freshness.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GRAPH = {
    "generated": "2026-12-01T00:00:00+00:00",
    "sources": {"robot_sdk": "aaaaaaa", "robot_msgs": "1111111", "cad2robot": "2222222", "robot_bt": "3333333-dirty", "pidtuna": "4444444"},
    "packages": [
        {"id": "robot_msgs", "repo_url": "https://github.com/zacharyyamaoka/robot_msgs"},
        {"id": "cad2robot", "repo_url": "https://github.com/zacharyyamaoka/cad-exporter", "upstream": "missing"},
        {"id": "robot_bt", "repo_url": "https://github.com/zacharyyamaoka/robot_bt", "upstream": "missing"},
        {"id": "pidtuna", "repo_url": "https://github.com/zacharyyamaoka/pidtuna", "upstream": "missing"},
    ],
    "agents": [{"id": "robot_sdk_agent", "repo_url": "https://github.com/zacharyyamaoka/robot_sdk_agent"}],
}



def test_check_names_each_state(monkeypatch):
    fresh = load()
    heads = {"robot_sdk": "aaaaaaa" + "0" * 33, "robot_msgs": "9999999" + "0" * 33, "cad-exporter": None, "robot_bt": None,
             "pidtuna": "4444444" + "0" * 33, "robot_sdk_agent": None}
    monkeypatch.setattr(fresh, "live_head", lambda repo: heads[repo])  # keyed by REPO: cad2robot lives in cad-exporter
    rows = {r["id"]: r for r in fresh.check(GRAPH)}
    assert rows["robot_sdk"]["state"] == "current"
    assert rows["robot_msgs"]["state"] == "stale" and "9999999" in rows["robot_msgs"]["detail"]
    assert rows["cad2robot"]["state"] == "unreachable" and "private repo" in rows["cad2robot"]["detail"]
    assert rows["robot_bt"]["state"] == "unreachable" and "3333333-dirty" in rows["robot_bt"]["detail"]
    assert rows["pidtuna"]["state"] == "stale"  # public now, the graph still says missing upstream: refresh it
    assert rows["robot_sdk_agent"]["state"] == "unreachable" and "no snapshot" in rows["robot_sdk_agent"]["detail"]
    heads["robot_msgs"] = "1111111" + "0" * 33
    assert {r["id"]: r["state"] for r in fresh.check(GRAPH)}["robot_msgs"] == "current"


def test_decide_refreshes_only_when_something_moved_or_the_data_is_old():
    fresh = load()
    at = "2026-12-01T03:00:00+00:00"
    current = [{"id": "a", "state": "current", "detail": ""}, {"id": "b", "state": "unreachable", "detail": ""}]
    young = {"refreshed": "2026-12-01T02:30:00+00:00"}
    assert fresh.decide(young, current, at)[0] is False  # an unreachable member alone never loops the refresh
    assert fresh.decide(young, current + [{"id": "c", "state": "stale", "detail": "x"}], at)[0] is True
    assert fresh.decide(None, current, at)[0] is True
    assert fresh.decide({"refreshed": "2026-12-01T00:30:00+00:00"}, current, at)[0] is True  # past the ceiling
    assert fresh.decide({"refreshed": None}, current, at)[0] is True


def test_live_head_reads_a_real_public_repo_and_refuses_a_missing_one():
    fresh = load()
    try:
        head = fresh.live_head("robot_sdk")
    except subprocess.TimeoutExpired:
        pytest.skip("github.com unreachable")
    if head is None:
        pytest.skip("github.com unreachable")
    assert len(head) == 40
    assert fresh.live_head("this-repo-does-not-exist-robot-sdk-freshness-test") is None


def test_publish_alone_changes_only_freshness_json_and_survives_a_rival(tmp_path, monkeypatch):
    fresh = load()
    origin, ours, rival = tmp_path / "origin.git", tmp_path / "ours", tmp_path / "rival"
    sh = lambda cwd, *a: subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    sh(tmp_path, "init", "-q", "--bare", str(origin))
    for clone in (ours, rival):
        sh(tmp_path, "clone", "-q", str(origin), str(clone))
        sh(clone, "config", "user.email", "t@t"), sh(clone, "config", "user.name", "t")
    sh(rival, "checkout", "-q", "--orphan", "gh-pages")
    (rival / "data").mkdir()
    (rival / "index.html").write_text("page")
    (rival / "data" / "graph.json").write_text("{}")
    sh(rival, "add", "."), sh(rival, "commit", "-qm", "first"), sh(rival, "push", "-q", "origin", "gh-pages")
    monkeypatch.setattr(fresh, "SDK", ours)
    fresh.fetch_published()
    (rival / "index.html").write_text("rival")  # a full refresh publishes in the same moment
    sh(rival, "commit", "-qam", "rival"), sh(rival, "push", "-q", "origin", "gh-pages")
    rival_tip = sh(rival, "rev-parse", "HEAD")
    line = fresh.publish_alone({"schema": fresh.SCHEMA, "checked": "now"})
    assert "on attempt 2" in line
    tip = sh(origin, "rev-parse", "gh-pages")
    assert sh(origin, "rev-parse", f"{tip}^") == rival_tip  # on top of the rival, nothing force-pushed
    assert sh(origin, "show", f"{tip}:index.html") == "rival"  # the rival's page kept
    assert json.loads(sh(origin, "show", f"{tip}:data/freshness.json"))["checked"] == "now"
    assert sh(origin, "diff", "--name-only", rival_tip, tip) == "data/freshness.json"


def test_refresh_exit_is_green_on_lint_failure_only():
    # WHY: s0 turned every run with a lint failure red, hiding real publish breakage; the source must say 0 for lint.
    text = (SDK / "tools" / "refresh" / "refresh.py").read_text()
    tail = text[text.index("def main("):text.index("def publish(")]
    assert "return lint.returncode" not in tail and "return 0" in tail
