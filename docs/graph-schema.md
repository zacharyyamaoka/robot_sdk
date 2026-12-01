# robot-sdk graph: `site/data/graph.json` (schema `robot-sdk-graph/1`)

Frozen 2026-11-24. Everything that draws robot-sdk's relationships (the landing site, robot_msgs' "used by" sections,
README tables) reads this one file. `tools/sdk_graph` generates it from the code; nothing hand-edits it.

**WHY (Zach, 2026-11-24, Daily Note "Back to UR?"):** "autogenerate the package dependency graph and also even more
specifically the datatype dependency graph... are those types on the public API and are they being consumed or
produced... each package perhaps can have like a little .robot-sdk file... or even better like if there is some linter
that verifies it's true." An edge exists only where code makes it true (no invented relationships).

```jsonc
{
  "schema": "robot-sdk-graph/1",
  "generated": "2026-11-24T21:00:00-07:00",
  "sources": {"robot_msgs": "cf3709b", "...": "sha, '-dirty' when the tree had uncommitted changes"},

  "packages": [{
    "id": "robot_trajectories",            // import name; also the repo name
    "pypi": "robot-trajectories",
    "repo_url": "https://github.com/zacharyyamaoka/robot_trajectories",
    "role": "library",                     // library | viewer
    "layer": "leaf",                       // vocabulary | models | leaf | comms | outer | checks | viewers
    "one_line": "Trajectory kinds from limits and tasks, one JointTrajectory out",
    "version": "0.1.0",
    "deps": {"required": ["robot_msgs"], "extras": {"viz": []}},   // robot-sdk packages only, from pyproject
    "declaration": "robot-sdk.toml",       // the package's own declaration file, or null when it has none
    "lint": "pass"                         // pass | fail | undeclared — does the declaration match the code?
  }],

  "types": [{
    "id": "robot_msgs.trajectory.JointTrajectory",
    "name": "JointTrajectory",
    "package": "robot_msgs",               // robot_msgs, or another package that defines a shared type
    "module": "robot_msgs.trajectory",
    "what": "Timed joint positions/velocities; the join type",
    "docs_url": "https://robotmsgs.com/…"  // or null
  }],

  "uses": [{
    "package": "robot_controllers",
    "type": "robot_msgs.trajectory.JointTrajectory",
    "kind": "consumes",                    // consumes (a public parameter) | produces (a public return) | imports (used, not on the public API)
    "symbol": "robot_controllers.core.Controller.tick",
    "where": "src/robot_controllers/core.py:62",
    "public": true,                        // reachable from the package's public API (__all__ / non-underscore names)
    "declared": true,                      // also listed in the package's robot-sdk.toml
    "verified": true                       // found in the code by the scanner (declared-but-not-found → false, a lint failure)
  }],

  "agents": [{
    "id": "trajectory_tracking_agent",
    "name": "Trajectory Tracking Agent",
    "repo_url": "https://github.com/zacharyyamaoka/trajectory_tracking_agent",
    "objective": "Lowest tool tracking error on a given trajectory, inside its gates (UR5e first)",
    "builds_on": ["robot_msgs", "robot_controllers"],
    "status": {}                           // the agent's status.json (ai-team-status/1), verbatim, or null
  }]
}
```

Rules: `uses` holds one row per (package, type, kind, symbol); an agent imports packages, a package never imports an
agent; ids are stable (they key URLs and node ids in every view).

## How it is made (2026-11-24)

- `python -m tools.sdk_graph` rewrites the file; `python -m tools.sdk_graph check` lints every package's `robot-sdk.toml`
  and exits 1 naming file:line (also `tests/test_sdk_graph.py`, with mutation tests that prove it goes red).
  `python -m tools.sdk_graph draft <package>` prints a first declaration from the scan.
- The scan reads code with `ast`, never imports it. Public = no underscore in the module path, and the module's
  `__all__` when it has one (a package `__init__` re-exporting out of a private module makes the name public there).
  Parameters consume, returns produce; a dataclass field follows its class (a class only ever returned is an output);
  a `Protocol` the package does not itself implement flips (the package hands the implementer its parameters and takes
  back its return). `Any` or duck-typed signatures name no type, so they make no edge; the type then shows as `imports`.
- `robot-sdk.toml` format: `declaration.py`'s docstring. `declared` is per symbol: the declaration names that symbol.
- `sources`: `-dirty` means an uncommitted change in what the scan reads (`src/`, `pyproject.toml`, `robot-sdk.toml`,
  `status.json`, `README.md`, and since 2026-11-25 `cpp/`, `python/`, `rust/`, `Cargo.toml`, `tests/*parity*` for
  `languages`); a dirty lockfile or report elsewhere in a checkout doesn't count.

## Additive fields (2026-11-24, still `robot-sdk-graph/1`)

No field above changed; readers that ignore unknown keys keep working. Every value is copied from the member's own
`robot-sdk.toml`, so robot_sdk keeps no facts about a package or an agent itself (Zach, 2026-11-24: "robot-sdk doesn't
need to maintain that information itself… its decentralized").

```jsonc
"packages": [{
  // … the fields above, plus:
  "summary": "2-4 sentences for drill-down, or null",            // robot-sdk.toml `summary` (the skill's "What it is")
  "use_when": "when an agent should reach for it, or null",       // robot-sdk.toml `use_when` (the skill's "Reach for it when")
  "links": {                                                      // robot-sdk.toml [links], verbatim, in file order
    "github": "https://github.com/zacharyyamaoka/robot_metrics",  // required; equals repo_url (lint)
    "pypi": "https://pypi.org/project/robot-metrics/",            // required; names pyproject's [project].name (lint)
    "site": "https://zacharyyamaoka.github.io/robot_metrics/",    // optional: its own landing page
    "docs": "…", "changelog": "…"                                 // optional; any other key a package wants
  }
}],
"agents": [{
  // … the fields above, plus (an agent is found by role = "agent" in a sibling repo's robot-sdk.toml):
  "one_line": "…", "summary": "… or null",
  "links": {"github": "…", "site": "…"},                          // github required
  "declaration": "robot-sdk.toml",
  "lint": "pass"                                                  // pass | fail: builds_on matches its pyproject, links valid
}]
```

- `name`, `objective` and `builds_on` of an agent now come from its declaration (before: robot_sdk's README table);
  `builds_on` stays the robot-sdk packages its pyproject imports, and the lint fails when the declaration disagrees.
- Links are lint-checked offline (present, `https://`, github/pypi are the repo's own). `python -m tools.sdk_graph check
  --online` (and `pytest -m network`) fetches each one: any non-200 fails, except a PyPI 404, reported `unpublished`
  (the package is not released yet). PyPI is probed through `https://pypi.org/pypi/<name>/json`, because the project
  page answers 200 with a bot challenge for any name.
- README.md's layers and agents tables and skill/SKILL.md's packages table are generated from this file between
  `<!-- robot-sdk:… begin/end -->` markers (`python -m tools.sdk_graph readme`); a test fails when they are stale.
- `upstream` (per package, optional, added 2026-11-24 by the refresh workflow): `"missing"` when the package is pinned in
  robot_sdk but its GitHub repo is not reachable (e.g. not yet public). The package is then kept from the last good graph.
  Absent means the repo was cloned and scanned.

## Additive field: `languages` (2026-11-25, still `robot-sdk-graph/1`)

**WHY (Zach, 2026-11-25, Daily Note):** "In the robot SDK landing page now on each package you can also like support
lanuagues, py, cpp". Like every edge, a language is listed only where the code makes it true: `tools/sdk_graph/languages.py`
reads each package repo's own files; no declaration names a language. Additive under the rule above (no field changed;
readers that ignore unknown keys keep working), so the schema stays `/1`. A graph from before 2026-11-25 (an older
snapshot in `versions.json`) has no `languages`; readers show nothing for it, never a guess.

```jsonc
"packages": [{
  // … the fields above, plus:
  "languages": [                                   // display order python, cpp, rust; an absent language is not listed
    {"id": "python", "status": "full",    "where": "src/robot_controllers", "evidence": "54 modules"},
    {"id": "cpp",    "status": "partial", "where": "src/robot_controllers/controllers/cpp",
     "evidence": "1 controller: joint_trajectory_controller · parity test tests/test_cpp_parity.py"}
  ]
}]
```

- `id`: `python | cpp | rust`. `status`: `full | partial | planned`. `where`: repo-relative folder. `evidence`: one short
  line for a tooltip, made from file names only.
- **python**: the package's Python source, `src/<pkg>` (else `python/src/<pkg>` or `python/<pkg>`, mjbots moteus's
  `cpp/` · `python/` · `rust/` layout, which robot_sdk_cpp_agent ports to). Always `full`: the reference implementation.
- **cpp**: a top-level `cpp/` with at least one header, else C++ files under `src/` or `python/` (`where` = their common
  folder; `.h` alone is C and proves nothing). `partial` unless the full-parity proof below holds.
- **rust**: a `Cargo.toml` (`partial` unless proved), else `rust/README.md` alone → `planned`.
- Only files the repo owns count: `git ls-files -co --exclude-standard` in a checkout (so like_keras's gitignored `build/`,
  which holds dora's `Cargo.toml`, is not Rust), and build output, virtualenvs and `node_modules` are skipped everywhere.
  Tests and benchmarks (`tests/cpp`, `kpi/`) are not the package.
- **full** (the hook; nothing earns it today): a module under `tests/` assigns `CPP_PARITY` (or `RUST_PARITY`) a literal
  list of public symbols it pins against the Python. `full` when that list covers every public definition the scanner
  finds (any of its public paths, re-exports included; an empty API never counts), and a listed symbol counts only if
  the test's own code names it. Otherwise the evidence says how far it got: `1 of 12 public symbols parity-tested`.
- README.md's layers table and skill/SKILL.md's packages table carry it as a Languages column (`Py, C++ · partial`).

## Additive fields: `places` and `boxes` (2026-11-30, still `robot-sdk-graph/1`)

**WHY (Zach, 2026-11-30, Daily Note "System diagram"):** "From the outside we see Sensors, Mind, Actuators; inside the
mind we see Perception, World Model, Policy, Controllers ... all the black boxes, and you can tag each black box by
what package it lives in. We don't show wiring ... each deployment is just some subsection of it." The docs site's
**Black boxes** page (`#/boxes`, beside Packages) draws exactly these two lists.

```jsonc
"places": [{                                   // robot_sdk's own hierarchy, in display order (tools/sdk_graph/places.py)
  "id": "mind.controllers",                    // dotted; the parent is everything before the last dot
  "label": "Controllers",
  "parent": "mind",                            // or null at the top (sensors, mind, interface, actuators)
  "what": "Achieve the target: the fast feedback loops with actuators and sensors.",
  "holds_boxes": true                          // false = a pure group (mind): its children hold the boxes
}],
"boxes": [{                                    // one per [[boxes]] entry of a package's own robot-sdk.toml
  "package": "robot_controllers",
  "place": "mind.controllers",                 // one of places[].id with holds_boxes
  "name": "Joint trajectory controller",
  "symbol": "robot_controllers.controllers.joint_trajectory.JointTrajectoryController",
  "where": "src/robot_controllers/controllers/joint_trajectory.py:196",   // or null when not found
  "verified": true                             // the symbol is a public module, class, function or constant of that package
}]
```

- **Who owns what** (Zach, 2026-11-24: "its decentralized"): robot_sdk owns the places and keeps no fact about a
  member. A package says which of its public symbols is a box and where it sits:

      [[boxes]]
      place = "mind.controllers"
      name = "Joint trajectory controller"
      symbol = "robot_controllers.controllers.joint_trajectory.JointTrajectoryController"

- **The lint** (`python -m tools.sdk_graph check`, a package's `lint` state): the entry has exactly `place`, `name`,
  `symbol`; the place is one of robot_sdk's and not a group; the symbol starts with the package's own name and is a
  public path in its code (a module without an underscore, or a name bound at the top of one, honouring `__all__`;
  read with `ast`, never imported). A miss fails the package's lint naming `robot-sdk.toml:<line>` and the row is kept
  with `verified: false`. It is one-way: no scanner can tell which code is a black box, so a box nobody declared is
  absent, and a place nobody declared a box for is drawn empty ("No package declares a box here yet").
- **A box in two places** repeats the entry (trajectory generation is policy post-processing; a controller that
  retimes online would declare its own box under controllers). Order inside a place: pin order, then the package's own.
- **Only pinned packages** reach the public graph: the hourly refresh clones the pins from GitHub. A neighbour that is
  not pinned (or not public) cannot declare a box on the page yet.
- Agents declare no boxes (a box lives in a package). `tests/test_sdk_graph.py` has the mutation tests.

## Additive, same day: a box's kind, path, part-of and note; `slots`; agents; the local run; the layer table

**WHY (Zach, 2026-11-30, on the first Black boxes page):** "each package in robot sdk ... should in the spirit of the
other things have the information itself. so it can tell you what layer it lives in, it can also declare the
components/systems it has perhaps? and where they live in those major areas of perception, world_model, policy,
sensors, actuators ... that way we can always autogenerate that overview view."

```jsonc
"boxes": [{
  // … package, place, name, where, verified as above, and now always all of:
  "symbol": "robot_bt.lk.components.BtExecutor",   // or null when the box is given by a path
  "path": null,                                    // "subtrees/Bringup.xml": a file or folder of the member's repo
  "kind": "component",       // what the code is: module | class | function | constant | component | system | file | folder
  "implements": null,        // the symbol of another declared box this one is a make of (a part of a part type)
  "note": null               // one line the owner wants read beside it
}],
"slots": [{                  // planned boxes: named in the outline, written by nobody yet
  "place": "mind.perception", "name": "Stereo depth model", "what": "…",
  "owner": "robot_sdk"       // the hub that owns the slot; never a package
}]
```

- **`kind` is read from the code** and always present. A member may also state it (`kind = "component"`), and then the
  lint fails when the code disagrees. `component` and `system` mean a class that derives from `like_keras.Component` or
  `like_keras.System`, directly or through the member's own classes (read with `ast`; a System is also a Component, so
  it reads as `system`). Stating `class` is accepted for either.
- **`path`** is for a box that is not a Python symbol: a behaviour-tree XML, a C++ library, a solution file inside an
  agent box. Exactly one of `symbol` and `path`. A path must exist inside the repo; its kind is `file` or `folder`.
- **`implements`** must name a box some member declared, in the same place. The page draws the part inside its type.
- **`package`** may now be an agent's id: code that lives only inside an agent box is that box's own fact until it
  moves into a package. (The earlier "an agent declares no boxes" rule is gone.)
- **Slots are the hub's**, not a member's fact (nobody can declare code that does not exist): `tools/sdk_graph/places.py`
  `SLOTS`. The page draws them dashed and labelled planned.
- **The local run** (`python -m tools.sdk_graph boxes --root DIR … [--slots FILE.toml] [--out FILE]`,
  `tools/sdk_graph/local.py`) builds the same map over any folders on a machine, private ones included: every
  `robot-sdk.toml` under a root is a member (its id is its folder's name), a symbol may sit in any import package of
  that folder, and a `--slots` file adds planned boxes owned by another hub. It writes `robot-sdk-boxes/1`
  (`places`, `slots`, `members`, `boxes`, `failures`) and is never published: the public graph holds the pins only.
- **A member's layer is its own word.** `layer` in a package's `robot-sdk.toml` is the fact; `LAYERS` in
  `src/robot_sdk/__init__.py` is now a generated copy (`python -m tools.sdk_graph readme`, stale = a failing test), and
  the old lint failure "layer disagrees with robot_sdk's LAYERS" is gone. What holds a layer true is the dependency
  rule (`tools/check_layers.py`): a package cannot claim a layer its own imports contradict. The layer names, their
  order and that rule stay robot_sdk's.

## Additive fields: membership by declaration, `category`, `pinned`, `conformance`, `lint_rules` (2026-11-30, still `robot-sdk-graph/1`)

**WHY (Zach, 2026-11-30, on the Health page):** "I feel we have way more packages now that are not in robot SDK.
please add them." · "Please add a filter between core and dev packages." · "Please improve the robot sdk linter to make
sure all the packages are conforming ... Please add a page on the Linter to the documentation that explains the various
things it checks. I guess its almost like another column?"

```jsonc
"packages": [{
  // … the fields above, plus:
  "category": "core",          // the package's own ws.toml `category` (core | dev | deployments | external); else the bam_ws
                               // folder it sits in; else dev (bam_ws tools/workspace/ws.py's rule)
  "pinned": true,              // robot-sdk's pyproject pins it (the installable set); false = it joined by its declaration alone
  "conformance": {             // the linter (tools/sdk_graph/conformance.py) over the member's repo
    "state": "warn",           // pass | warn | fail: the worst severity among its issues
    "issues": [{"rule": "ci-tests", "severity": "warn", "message": "no .github/workflows/test.yml (…)"}]
  }
}],
"agents": [{ /* … plus */ "category": "dev", "conformance": {"state": "pass", "issues": []} }],
"lint_rules": [{               // robot_sdk's own rules, like `places` (the docs' Linter page renders them)
  "id": "ws-category", "applies": ["package", "agent"], "severity": "fail",
  "title": "Says where it lives", "what": "…", "why": "…", "fix": "…"
}]
```

- **Members** are robot-sdk's pins, in pin order, then every sibling checkout whose own `robot-sdk.toml` says
  `role = "library"` or `"viewer"` and that robot-sdk does not pin (`pinned: false`), by folder name. A second checkout of
  a pinned package (an alias link, another branch's folder) shares its PyPI name or folder and is not a second member.
  Agents are found the same way (`role = "agent"`). Under bam_ws the siblings are every category folder
  (`src/core`, `src/dev`, …; ws.py's compat links such as `src/dev/robot_msgs -> ../core/robot_msgs` are skipped); a
  flat clone (CI) reads its own folder. `graph.checkouts()`.
- `src/robot_sdk/__init__.py`'s `LAYERS` stays the pinned packages only (the installable set); README's table lists
  every member with a Category column (`dev, not pinned` for a member that joined by its declaration).
- `conformance` and `lint_rules` are the live directory's only: a release graph (versions.py, `git archive` trees with
  no remote) carries neither, and its health has no Lint column. A release graph's `category` is read from the live
  checkout.
- The hourly refresh (`tools/refresh/refresh.py`) now also clones every public repo declaring role library/viewer, and
  tries every package main's committed graph.json lists: one it cannot clone (private, or no GitHub repo yet) is kept from
  that graph marked `upstream: "missing"`, exactly as a pinned one was.
- A flat layout (`<repo>/<package>/__init__.py`, no `src/`) is now scanned, and a repo named with dashes
  (`gripper-collision-tuner`) is scanned under its import name (`gripper_collision_tuner`).
