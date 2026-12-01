"""Drive the built docs site headlessly and measure the 2026-11-30 Health changes: the Core / Dev filter changes the row
count (board and sidebar), the Lint column renders and opens its issue list, and the Linter page lists every rule.

    python3 /home/bam/robot_sdk/site/publish_dashboard.py
    uv run --with playwright python /home/bam/robot_sdk/docs/verify_health_lint.py

Serves site/_build on a free 127.0.0.1 port for the run only, writes screenshots to reports/media/ and the measurements
to reports/media/health-lint-verify.json, and exits 1 when a measurement contradicts the data files.
"""

from __future__ import annotations

import functools
import http.server
import json
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

SDK = pathlib.Path(__file__).resolve().parents[1]
BUILD = SDK / "site" / "_build"
MEDIA = SDK / "reports" / "media"


def serve() -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(BUILD))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def main() -> int:
    MEDIA.mkdir(parents=True, exist_ok=True)
    health = json.loads((BUILD / "data" / "health.json").read_text())
    graph = json.loads((BUILD / "data" / "graph.json").read_text())
    want = {
        "all": len(health["members"]),
        "core": sum(m.get("category") == "core" for m in health["members"]),
        "dev": sum(m.get("category") != "core" for m in health["members"]),
    }
    server, base = serve()
    out: dict = {"expected_rows": want, "errors": []}
    try:
        with sync_playwright() as pw:
            # WHY an existing headless shell when the matching one is missing: playwright's pip version moves faster
            # than this machine's browser cache; any recent headless Chromium renders the same page.
            shells = sorted(pathlib.Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
            try:
                browser = pw.chromium.launch()
            except Exception:  # noqa: BLE001
                browser = pw.chromium.launch(executable_path=str(shells[-1]))
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, color_scheme="light")
            page.on("console", lambda m: m.type == "error" and out["errors"].append(m.text))
            page.on("pageerror", lambda e: out["errors"].append(str(e)))
            page.goto(f"{base}/docs/#/health")
            page.wait_for_selector("[data-testid=health-board] tr[data-testid^=health-row-]")
            rows = lambda: page.locator("tr[data-testid^=health-row-]").count()  # noqa: E731
            sidebar = lambda: page.locator("[data-testid=d-sidebar] a[data-testid^='d-sb-packages-']").count()  # noqa: E731
            out["lint_header"] = page.locator(".k-hb-table thead th", has_text="Lint").count()
            out["rows"], out["sidebar_packages"] = {}, {}
            for cat in ("all", "core", "dev"):
                page.click(f"[data-testid=health-cat-{cat}]")
                page.wait_for_timeout(150)
                out["rows"][cat] = rows()
                out["sidebar_packages"][cat] = sidebar()
                page.screenshot(path=str(MEDIA / f"health-{cat}.png"), full_page=False)
            page.click("[data-testid=health-cat-all]")
            # the Lint column: one cell per member, and a click opens the issue list
            out["lint_cells"] = page.locator("[data-testid$='-conform']").count()
            target = next(m["id"] for m in health["members"] if m["checks"].get("conform", {}).get("state") == "fail")
            page.click(f"[data-testid=health-cell-{target}-conform]")
            detail = page.locator(f"[data-testid=health-detail-{target}-conform]")
            detail.wait_for()
            out["lint_detail"] = {"member": target, "issues_listed": detail.locator("li").count(),
                                  "rules_link": page.locator("[data-testid=health-lint-rules-link]").count()}
            box = detail.bounding_box()
            out["lint_detail"]["box"] = box
            page.screenshot(path=str(MEDIA / "health-lint-detail.png"),
                            clip={"x": 0, "y": max(0, box["y"] - 260), "width": 1440, "height": min(1000, box["height"] + 420)})
            out["checks_linter_link"] = page.locator("[data-testid=d-checks-linter-link]").count()
            # the Linter page
            page.goto(f"{base}/docs/#/lint")
            page.wait_for_selector("[data-testid=d-lint-page]")
            out["lint_rules_shown"] = page.locator("[data-testid^=d-lint-rule-]").count()
            out["lint_rules_in_graph"] = len(graph["lint_rules"])
            out["nav_linter"] = page.locator("a", has_text="Linter").count()
            page.screenshot(path=str(MEDIA / "linter-page.png"), full_page=False)
            page.screenshot(path=str(MEDIA / "linter-page-full.png"), full_page=True)
            # robot_model_viz has its own page now
            page.goto(f"{base}/docs/#/packages/robot_model_viz")
            page.wait_for_selector("[data-testid=d-page-package]")
            out["robot_model_viz_page"] = page.locator("h1", has_text="robot_model_viz").count()
            page.screenshot(path=str(MEDIA / "robot-model-viz-page.png"), full_page=False)
            # phone width: the board scrolls inside itself, the page does not
            phone = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
            phone.goto(f"{base}/docs/#/health")
            phone.wait_for_selector("tr[data-testid^=health-row-]")
            out["phone_overflow_px"] = phone.evaluate("document.documentElement.scrollWidth - innerWidth")
            phone.screenshot(path=str(MEDIA / "health-phone-dark.png"), full_page=False)
            browser.close()
    finally:
        server.shutdown()
    problems = []
    if out["rows"] != want:
        problems.append(f"rows {out['rows']} != health.json {want}")
    if not (out["rows"]["core"] < out["rows"]["all"] and out["rows"]["dev"] < out["rows"]["all"]):
        problems.append("the filter did not change the row count")
    if out["sidebar_packages"]["dev"] >= out["sidebar_packages"]["all"]:
        problems.append("the sidebar filter did not change the package list")
    if out["lint_header"] != 1 or out["lint_cells"] != want["all"]:
        problems.append(f"Lint column: header {out['lint_header']}, cells {out['lint_cells']}")
    if out["lint_detail"]["issues_listed"] < 1 or out["lint_detail"]["rules_link"] != 1:
        problems.append(f"Lint detail: {out['lint_detail']}")
    if out["lint_rules_shown"] != out["lint_rules_in_graph"]:
        problems.append(f"Linter page shows {out['lint_rules_shown']} of {out['lint_rules_in_graph']} rules")
    if out["robot_model_viz_page"] != 1:
        problems.append("no robot_model_viz page")
    if out["phone_overflow_px"] > 0:
        problems.append(f"phone width scrolls sideways by {out['phone_overflow_px']} px")
    out["problems"] = problems
    (MEDIA / "health-lint-verify.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
