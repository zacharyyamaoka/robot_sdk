// How current is what this site shows? Reads data/freshness.json (tools/refresh/freshness.py, robot-sdk-freshness/1):
// `refreshed` = when a full refresh last rebuilt graph.json from fresh clones ("data as of"), `checked` = when every
// member's main was last compared with the commit the graph recorded ("members checked"), and one row per member:
// current | stale (main moved past the recorded commit; a refresh is on its way) | unreachable (a private repo the
// public refresh can't clone: the row is its last snapshot and can't refresh).
// WHY (Zach, 2026-11-30: "one thing we want is for the website to never be stale"; feedback_truthful_property_rendering):
// a snapshot that can't refresh is labelled as such, never shown as current; an old check says how old it is.
// WHY its own fetch and not the kit's store: freshness is about Live only (a release's graph is frozen by design), and
// the kit store is shared by every variant; one small hook here keeps that store unchanged.
import { useEffect, useState } from "react";
import { dataBase, fmtShortDate } from "@kit";

let cached = null;
export function useFreshness() {
  const [doc, setDoc] = useState(cached);
  useEffect(() => {
    if (cached || typeof location === "undefined" || !location.protocol.startsWith("http")) return;
    fetch(new URL(dataBase() + "freshness.json", location.href), { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d && String(d.schema || "").startsWith("robot-sdk-freshness/")) { cached = d; setDoc(d); } else setDoc(false); })
      .catch(() => setDoc(false));
  }, []);
  return doc; // null = loading, false = not published, else the document
}

function ago(iso) {
  const ms = Date.now() - new Date(iso).getTime();
  if (!iso || isNaN(ms)) return "";
  const m = Math.max(0, Math.round(ms / 60000));
  return m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
}

// One line: "Data as of Dec 1, 03:20 (12 min ago) · members checked 03:30 (2 min ago)". Overdue checks say so.
export function FreshnessLine({ fresh, className = "" }) {
  if (!fresh) return fresh === false ? <span className={className} data-testid="d-freshness-line">freshness.json not published yet: when this data was last confirmed is unknown</span> : null;
  // checked is republished every heartbeat_minutes when nothing changed; overdue = a heartbeat plus slack missed.
  const late = (Date.now() - new Date(fresh.checked).getTime()) / 60000 > (fresh.cadence?.heartbeat_minutes || 30) + 15;
  return (
    <span className={className} data-testid="d-freshness-line">
      Data as of <b>{fmtShortDate(fresh.refreshed)}</b> ({ago(fresh.refreshed)}) · members checked <b>{fmtShortDate(fresh.checked)}</b> ({ago(fresh.checked)}){late && <> · <span className="k-tag k-tag-warn">check overdue</span></>}
    </span>
  );
}

const STATE_TAG = {
  stale: <span className="k-tag k-tag-warn">stale</span>,
  unreachable: <span className="k-tag k-tag-bad">can't refresh: private repo</span>,
};

// The Health page's freshness panel: the line, then every member that is not current, with why.
export function FreshnessPanel({ fresh, onOpenPackage, onOpenAgent }) {
  if (fresh === null) return null;
  const rows = fresh ? (fresh.members || []).filter((m) => m.state !== "current") : [];
  const s = fresh?.summary || {};
  return (
    <div className="d-freshness" data-testid="d-freshness">
      <p className="d-small"><FreshnessLine fresh={fresh} />{fresh && <span className="d-muted"> · {s.current || 0} current, {s.stale || 0} stale, {s.unreachable || 0} can't refresh. Mains are checked every {fresh.cadence?.check_minutes || 2} min and a moved one triggers a rebuild; this record is republished every {fresh.cadence?.heartbeat_minutes || 30} min when nothing changed.</span>}</p>
      {rows.length > 0 && <div className="d-table-wrap"><table className="d-table" data-testid="d-freshness-table"><tbody>
        {rows.map((m) => (
          <tr key={m.id} data-testid={"d-freshness-" + m.id} data-state={m.state}>
            <td className="d-nowrap">{m.kind === "directory" ? <code>{m.id}</code> : <a href="#" onClick={(e) => { e.preventDefault(); (m.kind === "agent" ? onOpenAgent : onOpenPackage)?.(m.id); }}><code>{m.id}</code></a>}</td>
            <td className="d-nowrap">{STATE_TAG[m.state] || m.state}</td>
            <td className="d-small d-muted">{m.state === "stale" ? <>recorded <code>{m.recorded || "—"}</code>, main is <code>{m.live}</code>: a refresh is on its way</> : <>showing the last snapshot{m.recorded ? <> @ <code>{m.recorded}</code></> : null}; robot_sdk's public refresh can't clone <code>{m.repo}</code></>}</td>
          </tr>
        ))}
      </tbody></table></div>}
    </div>
  );
}

// The marker beside one member (package and agent pages): nothing when current.
export function FreshnessMark({ fresh, id }) {
  const m = fresh && (fresh.members || []).find((x) => x.id === id);
  if (!m || m.state === "current") return null;
  return <span data-testid="d-freshness-mark" title={m.detail}>{STATE_TAG[m.state]}</span>;
}
