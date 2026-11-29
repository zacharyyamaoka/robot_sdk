// The headline view's page: one zoom level shared by the 3D pane (viser, driven by serve.py) and the block pane (here).
// Every level is data (data/hierarchy.json, from hierarchy.py); nothing below knows a level by name.
"use strict";

const FLIGHT_MS = 1100; // serve.py FLIGHT_S: both panes move together
const ROLES = [["sense", "Sense"], ["decide", "Decide"], ["act", "Act"]];
const ROLE_VAR = { sense: "--sense", decide: "--decide", act: "--act" };
const state = { levels: [], index: 0, busy: false };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};

async function boot() {
  const [config, headline] = await Promise.all([
    fetch("/api/config").then((r) => r.json()),
    fetch("/data/hierarchy.json").then((r) => r.json()),
  ]);
  state.levels = headline.levels;
  $("viewer").src = config.viewer;
  const start = Math.max(0, state.levels.findIndex((l) => l.id === (new URLSearchParams(location.search).get("level") || state.levels[0].id)));
  state.index = start;
  const layer = renderLevel(state.levels[start]);
  $("stage").append(layer);
  drawWires(layer);
  chrome();
  post(state.levels[start].id);
  setupDivider();
  setupInput();
  window.__headline = { go, next, prev, levels: state.levels.map((l) => l.id), get index() { return state.index; }, get busy() { return state.busy; } };
}

function post(level) {
  fetch("/api/level", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ level }) }).catch(() => {});
}

// ------------------------------------------------------------ chrome: breadcrumb, step, lead sentence, provenance
function chrome() {
  const level = state.levels[state.index];
  const crumbs = $("crumbs");
  crumbs.replaceChildren();
  state.levels.slice(0, state.index + 1).forEach((l, i) => {
    if (i) crumbs.append(el("span", "sep", "›"));
    const b = el("button", i === state.index ? "here" : "", l.title);
    b.onclick = () => go(i);
    crumbs.append(b);
  });
  $("step").textContent = `${state.index + 1} of ${state.levels.length}`;
  $("kind").textContent = level.kind_label;
  $("sentence").textContent = level.sentence;
  const prov = $("prov");
  prov.replaceChildren(el("span", "", "From: "), el("span", "real", level.provenance));
}

// ------------------------------------------------------------ one level -> one layer of DOM
function renderLevel(level) {
  const layer = el("div", "layer");
  layer.dataset.level = level.id;
  const frame = el("div", "frame");
  const head = el("div", "frame-head");
  head.append(el("span", "frame-title", level.container.title));
  if (level.container.code_id) head.append(el("span", "code-id", level.container.code_id));
  head.append(el("span", "chip", level.composition));
  const body = el("div", "body");
  if (level.code) body.append(...codeView(level));
  else if (level.fields.length) body.append(...componentView(level));
  else body.append(...blocksView(level));
  frame.append(head, portRow("in", level.container.inputs), body, portRow("out", level.container.outputs));
  layer.append(frame);
  return layer;
}

function portRow(side, ports) {
  const col = el("div", `ports ${side}`);
  if (ports.length) col.append(el("span", "lbl", side === "in" ? "In" : "Out"));
  ports.forEach((p) => {
    const port = el("span", "port", p.type ? `${p.name}: ${p.type}` : p.name);
    port.dataset.port = p.name;
    col.append(port);
  });
  return col;
}

function blockNode(block, level) {
  const node = el("div", `block ${block.kind === "component" ? "" : "system"}`);
  node.dataset.id = block.id;
  node.dataset.role = block.role;
  if (block.count > 1) { node.classList.add("count"); node.dataset.count = `×${block.count}`; }
  if (block.id === level.zoom) { node.classList.add("zoom"); node.title = "Zoom in"; node.onclick = () => next(); }
  const t = el("div", "t", block.title);
  if (block.health && block.health !== "ok") {
    const dot = el("span", `health ${block.health}`);
    dot.title = `RobotDx (recorded): ${block.health} · ${block.health_note}`;
    t.append(dot);
  }
  node.append(t);
  if (block.note) node.append(el("div", "n", block.note));
  if (block.code_id) node.append(el("div", "c", block.code_id));
  if (block.inputs.length || block.outputs.length) {
    const io = el("div", "io");
    block.inputs.forEach((p) => io.append(el("span", "", p.name)));
    block.outputs.forEach((p) => io.append(el("span", "o", `${p.name} →`)));
    node.append(io);
  }
  return node;
}

function blocksView(level) {
  const out = [];
  const byRole = (r) => level.children.filter((c) => c.role === r);
  if (ROLES.some(([r]) => byRole(r).length)) {
    const band = el("div", "band");
    ROLES.forEach(([role, label]) => {
      const lane = el("div", "lane");
      const h = el("div", "lane-head");
      const dot = el("i");
      dot.style.background = `var(${ROLE_VAR[role]})`;
      h.append(dot, document.createTextNode(label));
      lane.append(h);
      byRole(role).forEach((b) => lane.append(blockNode(b, level)));
      band.append(lane);
    });
    out.push(band);
  }
  const rest = level.children.filter((c) => !ROLES.some(([r]) => r === c.role));
  if (rest.length) {
    out.push(el("div", "parts-head", level.children.some((c) => c.role === "scene") ? "Scene and robot" : "Parts"));
    const parts = el("div", "parts");
    rest.forEach((b) => parts.append(blockNode(b, level)));
    out.push(parts);
  }
  return out;
}

function componentView(level) {
  const c = level.container;
  const out = [el("div", "doc", c.note)];
  const grid = el("div", "comp");
  level.fields.forEach(([title, rows]) => {
    const box = el("div", "fields");
    box.append(el("h4", "", title));
    const table = el("table");
    rows.forEach(([name, type, value]) => {
      const tr = el("tr");
      tr.append(el("td", "", name), el("td", "", type), el("td", "", value.length > 18 ? Number(value).toPrecision(4) : value));
      table.append(tr);
    });
    box.append(table);
    grid.append(box);
  });
  out.push(grid, el("div", "parts-head", "Callbacks: one per input"));
  const parts = el("div", "parts");
  level.children.forEach((b) => parts.append(blockNode(b, level)));
  out.push(parts);
  return out;
}

function codeView(level) {
  const code = level.code;
  const pre = el("div", "code");
  code.lines.forEach((spans, i) => {
    const ln = el("div", "ln");
    ln.append(el("span", "num-col", String(code.start_line + i)));
    const body = el("span");
    spans.forEach(([cls, text]) => body.append(cls ? el("span", cls, text) : document.createTextNode(text)));
    ln.append(body);
    pre.append(ln);
  });
  return [el("div", "code-file", `${code.file}:${code.start_line}  ·  ${code.qualname}`), pre];
}

// ------------------------------------------------------------ wires between blocks (drawn after layout)
function drawWires(layer) {
  const level = state.levels.find((l) => l.id === layer.dataset.level);
  const frame = layer.querySelector(".frame");
  if (!level || !level.edges.length || !frame) return;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("wires");
  const base = frame.getBoundingClientRect();
  const scale = base.width / frame.offsetWidth || 1; // the layer may be mid-zoom
  const rect = (node) => {
    const r = node.getBoundingClientRect();
    return { x: (r.left - base.left) / scale, y: (r.top - base.top) / scale, w: r.width / scale, h: r.height / scale };
  };
  const find = (id, port, side) => {
    if (!id) {
      const p = frame.querySelector(`.ports.${side} .port[data-port="${CSS.escape(port)}"]`);
      return p ? rect(p) : null;
    }
    const b = frame.querySelector(`.block[data-id="${CSS.escape(id)}"]`);
    return b ? rect(b) : null;
  };
  const seen = new Set();
  level.edges.forEach((e) => {
    const a = find(e.src, e.src_port, "in"), b = find(e.dst, e.dst_port, "out");
    if (!a || !b) return;
    const key = e.src && e.dst ? `${e.src}>${e.dst}` : `${e.src}.${e.src_port}>${e.dst}.${e.dst_port}`;
    if (seen.has(key)) return; // one wire per pair of blocks: calm
    seen.add(key);
    const back = seen.has(`${e.dst}>${e.src}`) ? 7 : 0; // a loop's return wire runs beside its outgoing one
    let x1, y1, x2, y2, d;
    const horizontal = Math.abs((b.x + b.w / 2) - (a.x + a.w / 2)) > Math.abs((b.y + b.h / 2) - (a.y + a.h / 2)) * 0.6;
    if (horizontal) {
      const right = b.x > a.x;
      x1 = right ? a.x + a.w : a.x; y1 = a.y + a.h / 2 + back;
      x2 = right ? b.x : b.x + b.w; y2 = b.y + b.h / 2 + back;
      const k = Math.max(30, Math.abs(x2 - x1) / 2) * (right ? 1 : -1);
      d = `M${x1},${y1} C${x1 + k},${y1} ${x2 - k},${y2} ${x2},${y2}`;
    } else {
      const down = b.y > a.y;
      x1 = a.x + a.w / 2 + back; y1 = down ? a.y + a.h : a.y;
      x2 = b.x + b.w / 2 + back; y2 = down ? b.y : b.y + b.h;
      const k = Math.max(20, Math.abs(y2 - y1) / 2) * (down ? 1 : -1);
      d = `M${x1},${y1} C${x1},${y1 + k} ${x2},${y2 - k} ${x2},${y2}`;
    }
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    svg.append(path);
  });
  frame.prepend(svg);
}

// ------------------------------------------------------------ the zoom: both layers move so the child becomes the frame
function zoomTransforms(stage, child) {
  const s = stage.getBoundingClientRect(), r = child.getBoundingClientRect();
  const W = s.width, H = s.height;
  const rx = r.left - s.left, ry = r.top - s.top, rw = r.width, rh = r.height;
  const k = Math.min(W / rw, H / rh);
  const into = `translate(${W / 2 - k * (rx + rw / 2)}px, ${H / 2 - k * (ry + rh / 2)}px) scale(${k})`; // old layer, child fills
  const from = `translate(${rx + rw / 2 - W / (2 * k)}px, ${ry + rh / 2 - H / (2 * k)}px) scale(${1 / k})`; // new layer, starts as the child
  return { into, from };
}

function transition(toIndex, direction) {
  if (state.busy || toIndex < 0 || toIndex >= state.levels.length || toIndex === state.index) return;
  state.busy = true;
  const stage = $("stage");
  const oldLayer = stage.querySelector(".layer");
  const newLayer = renderLevel(state.levels[toIndex]);
  const finish = () => {
    oldLayer.remove();
    newLayer.classList.remove("anim");
    newLayer.style.transform = "";
    newLayer.style.opacity = "";
    newLayer.querySelector(".wires")?.remove();
    drawWires(newLayer);
    state.busy = false;
  };
  let child = null, transforms = null;
  if (direction > 0) {
    child = oldLayer.querySelector(".block.zoom");
  }
  newLayer.style.opacity = "0";
  stage.append(newLayer);
  if (direction < 0) child = newLayer.querySelector(".block.zoom");
  if (child && Math.abs(toIndex - state.index) === 1) {
    transforms = zoomTransforms(stage, child);
    if (direction > 0) child.classList.add("pulse");
  }
  state.index = toIndex;
  chrome();
  post(state.levels[toIndex].id);
  drawWires(newLayer);
  if (!transforms) { // a jump of several levels: a plain crossfade
    newLayer.classList.add("anim"); oldLayer.classList.add("anim");
    requestAnimationFrame(() => { newLayer.style.opacity = "1"; oldLayer.style.opacity = "0"; });
    setTimeout(finish, FLIGHT_MS);
    return;
  }
  if (direction > 0) {
    newLayer.style.transform = transforms.from;
  } else {
    newLayer.style.transform = transforms.into;
  }
  void newLayer.offsetWidth;
  newLayer.classList.add("anim"); oldLayer.classList.add("anim");
  requestAnimationFrame(() => {
    if (direction > 0) oldLayer.style.transform = transforms.into;
    else oldLayer.style.transform = transforms.from;
    newLayer.style.transform = "translate(0px, 0px) scale(1)";
    newLayer.style.opacity = "1";
    oldLayer.style.opacity = "0";
  });
  setTimeout(finish, FLIGHT_MS + 30);
}

function next() { transition(state.index + 1, +1); fadeHint(); }
function prev() { transition(state.index - 1, -1); fadeHint(); }
function go(i) { transition(i, i > state.index ? +1 : -1); }
function fadeHint() { $("hint").style.opacity = "0"; }

function setupInput() {
  window.addEventListener("keydown", (e) => {
    if (["ArrowRight", "ArrowDown", "PageDown", " "].includes(e.key)) { e.preventDefault(); next(); }
    if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) { e.preventDefault(); prev(); }
  });
  let last = 0;
  $("paneBlocks").addEventListener("wheel", (e) => {
    e.preventDefault();
    const now = performance.now();
    if (now - last < FLIGHT_MS + 150 || Math.abs(e.deltaY) < 8) return;
    last = now;
    if (e.deltaY > 0) next(); else prev();
  }, { passive: false });
  window.addEventListener("resize", () => {
    const layer = $("stage").querySelector(".layer");
    if (layer && !state.busy) { layer.querySelector(".wires")?.remove(); drawWires(layer); }
  });
}

// ------------------------------------------------------------ the draggable split, remembered per viewer
function setupDivider() {
  const KEY = "headline.split";
  const split = $("split"), divider = $("divider");
  const apply = (pct) => split.style.setProperty("--left", `${pct}%`);
  try { const saved = parseFloat(localStorage.getItem(KEY)); if (saved > 10 && saved < 90) apply(saved); } catch (_) {}
  const redraw = () => { const layer = $("stage").querySelector(".layer"); if (layer) { layer.querySelector(".wires")?.remove(); drawWires(layer); } };
  divider.addEventListener("pointerdown", (e) => {
    divider.setPointerCapture(e.pointerId);
    divider.classList.add("drag"); document.body.classList.add("dragging");
    const box = split.getBoundingClientRect();
    const move = (ev) => {
      const pct = Math.min(80, Math.max(20, ((ev.clientX - box.left) / box.width) * 100));
      apply(pct);
      try { localStorage.setItem(KEY, String(pct)); } catch (_) {}
    };
    const up = () => {
      divider.removeEventListener("pointermove", move); divider.removeEventListener("pointerup", up);
      divider.classList.remove("drag"); document.body.classList.remove("dragging"); redraw();
    };
    divider.addEventListener("pointermove", move); divider.addEventListener("pointerup", up);
  });
  divider.addEventListener("dblclick", () => { apply(50); try { localStorage.removeItem(KEY); } catch (_) {} redraw(); });
}

boot();
