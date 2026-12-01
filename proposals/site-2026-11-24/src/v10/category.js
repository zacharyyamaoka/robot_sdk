// The Core / Dev filter (2026-11-30, Zach: "Please add a filter between core and dev packages"), shared by the sidebar's
// Packages list and the Health board, so picking Dev in one shows Dev in the other. WHY localStorage, not the URL:
// a view preference, like the sidebar's width (feedback_prototype_switch_in_app: remember the pick, never a URL flag).
import { useSyncExternalStore } from "react";

const KEY = "robot-sdk-category";
const EVENT = "robot-sdk-category";
const VALID = ["all", "core", "dev"];

function read() {
  try { const v = localStorage.getItem(KEY); return VALID.includes(v) ? v : "all"; } catch { return "all"; }
}
export function setCategory(v) {
  try { localStorage.setItem(KEY, v); } catch { /* private window: the pick lasts this page */ }
  current = VALID.includes(v) ? v : "all";
  window.dispatchEvent(new Event(EVENT));
}
let current = typeof window !== "undefined" ? read() : "all";
const subscribe = (cb) => { window.addEventListener(EVENT, cb); return () => window.removeEventListener(EVENT, cb); };

export function useCategory() {
  const cat = useSyncExternalStore(subscribe, () => current, () => "all");
  return [cat, setCategory];
}
