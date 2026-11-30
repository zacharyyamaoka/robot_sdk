// BoxMap: the Black boxes page's map, as a React wrapper around the pure renderer (boxmap.js).
// WHY a bottom-right drop-down (Zach's standing rule for variants he has not picked between yet): three layouts of the
// same data ship behind one switch that remembers the pick in this browser; once he settles, keep one and drop it.
import { useMemo } from "react";
import { renderBoxMap, withSlots, nestParts, BOX_LAYOUTS } from "./boxmap.js";
import { useStoredState } from "./directory.jsx";
import "./boxmap.css";

export const BOX_LAYOUT_KEY = "robot-sdk-boxes-layout";

// Public boxes carry only what their member declared; the page adds the package's layer (also declared) as the tag,
// draws the hub's planned slots as dashed boxes, and puts a box that implements another inside it.
export function publicBoxes(graph) {
  const layer = Object.fromEntries((graph.packages || []).map((p) => [p.id, p.layer]));
  const boxes = (graph.boxes || []).map((b) => ({ ...b, tier: layer[b.package] === "leaf" ? "" : layer[b.package] || "" }));
  return nestParts(withSlots(boxes, graph.slots));
}

export function BoxMap({ graph, pkgHref, srcHref }) {
  const [layout, setLayout] = useStoredState(BOX_LAYOUT_KEY, "body", BOX_LAYOUTS.map((l) => l.id));
  const html = useMemo(
    () => renderBoxMap({ places: graph.places || [], boxes: publicBoxes(graph), layout, pkgHref, srcHref }),
    [graph, layout, pkgHref, srcHref],
  );
  return (
    <>
      <div data-testid="bx-map" data-layout={layout} dangerouslySetInnerHTML={{ __html: html }} />
      {(graph.places || []).length > 0 && (
        <div className="bx-switch" data-testid="bx-switch">
          <span>Layout</span>
          <select aria-label="Layout of the black boxes map" value={layout} onChange={(e) => setLayout(e.target.value)}>
            {BOX_LAYOUTS.map((l) => <option key={l.id} value={l.id} title={l.what}>{l.label}</option>)}
          </select>
        </div>
      )}
    </>
  );
}
