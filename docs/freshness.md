# How robotsdk.dev stays current

WHY (Zach, 2026-11-30): "one thing we want is for the website to never be stale". Solution `s1` of the robot-sdk
agent (github.com/zacharyyamaoka/robot_sdk_agent, `solutions/s1`).

## The three triggers

| Trigger | Workflow | Latency after a member push | Secret |
|---|---|---|---|
| Change detector, a loop checking every 2 min | `.github/workflows/detect-member-pushes.yml` → `tools/refresh/freshness.py --act --loop` | ≤ ~2 min + ~2 min rebuild | none |
| "Hourly" backstop, and every robot_sdk push | `.github/workflows/refresh-directory.yml` → `tools/refresh/refresh.py --publish` | hours: GitHub drops most of its cron runs | none |
| A member's own push (ready, not rolled out) | `.github/workflows/notify-robot-sdk.yml` (reusable), called from each member | ~2 min | `ROBOT_SDK_DISPATCH_TOKEN` in each member |

The detector runs `git ls-remote` on every member (~2 s for ~30 repos) and compares main's head with the commit the
published `graph.json` recorded (`sources`). It dispatches the full refresh when a member moved, when a member the graph
marks "missing upstream" has become public, or when the data is older than 2 h (the backstop missed). Otherwise it
publishes `data/freshness.json` alone, at most every 30 min, so the site's "members checked" time stays honest.

WHY a loop (measured 2026-11-30): GitHub ran refresh-directory's `17 * * * *` only 15 times in 5 days (gaps of 6-15 h),
and a new `*/10` schedule did not fire once in 25 minutes. So one job checks every 2 minutes for ~50 minutes and then
dispatches its own successor (a workflow_dispatch from the job token, which GitHub does not drop); a `*/30` cron only
restarts the chain if it breaks. Each loop also re-enables both scheduled workflows (GitHub disables a public repo's
schedules after 60 days without activity; enabling an enabled workflow resets that clock). Public repo: the runner
minutes are free.

## What the site shows (`data/freshness.json`, `robot-sdk-freshness/1`)

- **Data as of** `refreshed`: when a full refresh last rebuilt `graph.json` from fresh clones. (`graph.json`'s own
  `generated` keeps its old value when nothing changed, so it says when the facts last *changed*.)
- **Members checked** `checked`: when every member's main was last compared with the graph.
- Each member: `current`, `stale` (main moved past the recorded commit; a refresh is on its way) or `unreachable`
  (**can't refresh: private repo**: CI's token can't clone it, so its row is the last snapshot a local lane committed).
  The Health page lists every member that is not current; package and agent pages carry the same marker; the footer
  carries the line on every page.

## Run outcomes

A red `refresh-directory` or `detect-member-pushes` run means the refresh, the check or the publish broke. A lint
failure is published data (graph.json, the Health page) and shows as a warning annotation on a green run.

## The one-time step for push-speed updates (Zach)

1. github.com → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token.
   - Name: `robot-sdk-dispatch`. Expiration: the longest you accept (a year; put the renewal in the calendar).
   - Resource owner: `zacharyyamaoka`. Repository access: **Only select repositories → `robot_sdk`**.
   - Repository permissions: **Actions: Read and write** (Metadata: Read-only is added automatically). Nothing else.
     It can start and cancel robot_sdk's workflows; it cannot read or push code.
2. Copy the token, then run once (the token goes in on stdin, never as an argument):

   ```bash
   python3 /home/bam/robot_sdk/tools/refresh/install_push_hook.py --apply
   ```

   paste the token, press Enter, then Ctrl-D. A personal account has no account-wide Actions secrets, so the script sets
   `ROBOT_SDK_DISPATCH_TOKEN` in every public member repo and commits the six-line caller
   `.github/workflows/notify-robot-sdk.yml` to each main. Without `--apply` it is a dry run that lists the repos.
   Private members are skipped: robot_sdk's CI can't clone them, so their push could not refresh their row.

Until then the detector loop is the floor (~2 min check + ~2 min rebuild): no member needs the token, and the caller workflow is a green no-op without it.

## Private members

robot_bt, robot_fleet, robot_model_viz and cad2robot (repo cad-exporter) are private. CI keeps their last snapshot (from
the graph a local lane committed on main) and the site marks them "can't refresh: private repo". Making them current
needs either the repo public or a read token for them in robot_sdk (both Zach's call); nothing here changes visibility.
