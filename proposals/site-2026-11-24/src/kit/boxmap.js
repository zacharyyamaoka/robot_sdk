// The Black boxes map: every black box in a robot, in the place it sits, tagged with the package it lives in.
// One pure function, no React and no DOM: renderBoxMap(data) returns an HTML string. WHY pure (2026-11-30): the docs
// page draws graph.json's public boxes with it, and a private report draws the same map with more rows; both must be
// the same picture, so both call this file. Styles: boxmap.css beside it.
//
//   places  graph.json `places`: [{ id, label, parent, what, holds_boxes }] in display order (robot_sdk owns these)
//   boxes   graph.json `boxes`:  [{ package, place, name, symbol, where, verified }] (each package declares its own)
//           optional per box, used only by richer callers: tier, visibility, source ("declared" | "hand"), note,
//           nocode (true = nothing implements it yet), home (text shown instead of a package id), parts [{ name, note }]
//   layout  "body" | "stack" | "table"
//   pkgHref(box) / srcHref(box)  -> a URL or null
// Nothing here knows a package or invents a box: an empty place says so.

export const BOX_LAYOUTS = [
  { id: "body", label: "Body plan", what: "Sensors, mind, actuators side by side; the mind opened up" },
  { id: "stack", label: "Stack", what: "One band per place, top to bottom in the order data flows" },
  { id: "table", label: "Table", what: "One row per black box" },
];

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cls = (id) => "bx-p-" + String(id).replace(/[^a-z0-9]+/gi, "-");

function tree(places) {
  const kids = new Map();
  for (const p of places) { const k = p.parent ?? ""; if (!kids.has(k)) kids.set(k, []); kids.get(k).push(p); }
  return (id) => kids.get(id ?? "") || [];
}

function tags(box) {
  const out = [];
  if (box.tier) out.push(`<span class="bx-tag bx-tier-${esc(String(box.tier).replace(/\s+/g, "-"))}">${esc(box.tier)}</span>`);
  if (box.visibility === "private") out.push('<span class="bx-tag bx-private">private</span>');
  if (box.source === "hand") out.push('<span class="bx-tag bx-hand" title="Placed by hand: no package declares this box yet">hand-placed</span>');
  if (box.verified === false) out.push('<span class="bx-tag bx-bad" title="The declared symbol is not in the package\'s public code">not found in code</span>');
  return out.join("");
}

function boxHtml(box, opt) {
  const pkg = box.home || box.package || "";
  const href = opt.pkgHref ? opt.pkgHref(box) : null;
  const src = opt.srcHref ? opt.srcHref(box) : null;
  const home = box.nocode ? '<span class="bx-pkg bx-none">no code yet</span>'
    : href ? `<a class="bx-pkg" href="${esc(href)}">${esc(pkg)}</a>` : `<span class="bx-pkg">${esc(pkg)}</span>`;
  const parts = (box.parts || []).length
    ? `<ul class="bx-parts">${box.parts.map((p) => `<li><span>${esc(p.name)}</span>${p.note ? `<em>${esc(p.note)}</em>` : ""}</li>`).join("")}</ul>`
    : box.parts ? '<p class="bx-noparts">no manufactured part implemented</p>' : "";
  const symbol = box.symbol ? (src ? `<a class="bx-sym" href="${esc(src)}" title="Open the source">${esc(box.symbol)}</a>` : `<span class="bx-sym">${esc(box.symbol)}</span>`) : "";
  return `<div class="bx-box${box.nocode ? " bx-nocode" : ""}" data-package="${esc(box.package || "")}">
    <div class="bx-name">${esc(box.name)}</div>
    <div class="bx-meta">${home}${tags(box)}</div>${symbol}
    ${box.note ? `<div class="bx-note">${esc(box.note)}</div>` : ""}${parts}</div>`;
}

function count(place, kidsOf, by) {
  return (by.get(place.id) || []).length + kidsOf(place.id).reduce((n, k) => n + count(k, kidsOf, by), 0);
}

function placeHtml(place, kidsOf, by, opt, depth) {
  const own = by.get(place.id) || [];
  const kids = kidsOf(place.id);
  const n = count(place, kidsOf, by);
  const empty = place.holds_boxes !== false && !own.length && !kids.length
    ? `<p class="bx-empty">${esc(opt.emptyText || "No package declares a box here yet.")}</p>` : "";
  const tag = depth === 0 ? "h3" : "h4";
  return `<section class="bx-place bx-d${depth} ${cls(place.id)}${n ? "" : " bx-is-empty"}" data-place="${esc(place.id)}">
    <header class="bx-head"><${tag}>${esc(place.label)}</${tag}><span class="bx-count" title="black boxes here">${n}</span>
      <p class="bx-what">${esc(place.what)}</p></header>
    ${own.length ? `<div class="bx-boxes">${own.map((b) => boxHtml(b, opt)).join("")}</div>` : ""}${empty}
    ${kids.length ? `<div class="bx-kids">${kids.map((k) => placeHtml(k, kidsOf, by, opt, depth + 1)).join("")}</div>` : ""}
  </section>`;
}

function tableHtml(places, by, opt) {
  const label = new Map(places.map((p) => [p.id, p]));
  const path = (p) => (p.parent && label.get(p.parent) ? path(label.get(p.parent)) + " › " : "") + p.label;
  const rows = [];
  for (const p of places) {
    const own = by.get(p.id) || [];
    if (!own.length) {
      if (p.holds_boxes !== false && !places.some((k) => k.parent === p.id))
        rows.push(`<tr class="bx-row-empty"><td>${esc(path(p))}</td><td colspan="3">${esc(opt.emptyText || "No package declares a box here yet.")}</td></tr>`);
      continue;
    }
    own.forEach((b, i) => {
      const href = opt.pkgHref ? opt.pkgHref(b) : null, src = opt.srcHref ? opt.srcHref(b) : null;
      const pkg = b.nocode ? '<span class="bx-none">no code yet</span>' : href ? `<a href="${esc(href)}"><code>${esc(b.home || b.package)}</code></a>` : `<code>${esc(b.home || b.package || "")}</code>`;
      const sym = b.symbol ? (src ? `<a href="${esc(src)}"><code>${esc(b.symbol)}</code></a>` : `<code>${esc(b.symbol)}</code>`) : esc(b.note || "");
      rows.push(`<tr>${i === 0 ? `<td rowspan="${own.length}" class="bx-td-place">${esc(path(p))}</td>` : ""}<td>${esc(b.name)}${
        (b.parts || []).length ? `<div class="bx-td-parts">${b.parts.map((x) => esc(x.name)).join(" · ")}</div>` : ""}</td><td>${pkg} ${tags(b)}</td><td class="bx-td-sym">${sym}</td></tr>`);
    });
  }
  return `<div class="bx-tablewrap"><table class="bx-table"><thead><tr><th>Place</th><th>Black box</th><th>Lives in</th><th>${esc(opt.symbolHead || "Public symbol")}</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
}

export function renderBoxMap({ places = [], boxes = [], layout = "body", pkgHref = null, srcHref = null, emptyText = "", symbolHead = "" }) {
  if (!places.length) return '<p class="bx-empty">This version of the graph has no places: it was built before packages could declare black boxes.</p>';
  const by = new Map();
  for (const b of boxes) { if (!by.has(b.place)) by.set(b.place, []); by.get(b.place).push(b); }
  const opt = { pkgHref, srcHref, emptyText, symbolHead };
  const which = BOX_LAYOUTS.some((l) => l.id === layout) ? layout : "body";
  if (which === "table") return `<div class="bx-map bx-layout-table">${tableHtml(places, by, opt)}</div>`;
  const kidsOf = tree(places);
  return `<div class="bx-map bx-layout-${which}">${kidsOf(null).map((p) => placeHtml(p, kidsOf, by, opt, 0)).join("")}</div>`;
}
