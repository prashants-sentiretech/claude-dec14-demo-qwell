// Shared helpers: API calls, formatting, escaping, icons, toasts and the app's data version.

export async function api(path, { method = "GET", body } = {}) {
  const r = await fetch(`/api${path}`, { method, headers: body ? { "content-type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  const json = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(json.error || `Request failed (${r.status})`), { status: r.status, code: json.code });
  return json;
}

// Everything rendered with innerHTML goes through esc().
export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export const usd = (n, d = 0) => (n == null ? "—" : Number(n).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: d, minimumFractionDigits: d }));
export const num = (n, d = 0) => (n == null ? "—" : Number(n).toLocaleString("en-US", { maximumFractionDigits: d }));
export const pct = (n, d = 1) => (n == null ? "—" : `${Number(n).toFixed(d)}%`);

export function day(iso, { year, weekday } = {}) {
  if (!iso) return "—";
  const dateOnly = iso.length === 10;
  const d = new Date(dateOnly ? `${iso}T12:00:00Z` : iso);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", ...(year ? { year: "numeric" } : {}), ...(weekday ? { weekday: "short" } : {}), timeZone: dateOnly ? "UTC" : "America/Chicago" });
}

export function dateTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" });
}

export const initials = (name = "") => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
const TINTS = ["var(--lavender)", "var(--rose)", "var(--blush)", "var(--peach)"];
export const tint = (id = "") => TINTS[[...id].reduce((s, c) => s + c.charCodeAt(0), 0) % TINTS.length];

// QWELL's leads by name. Clayton is named in the briefs; the others are placeholder names to replace with the real team.
export const ROLE = { CEO: "Clayton Gibson", CRO: "Maya Torres", CMO: "Jordan Lee", CFO: "Priya Shah", CTO: "Sam Rivera" };

export const VERDICT = {
  ready: { label: "Ready for follow-up", cls: "pink" },
  qualified: { label: "Qualified", cls: "ok" },
  needs_person: { label: "Needs a person", cls: "warn" },
  waiting: { label: "Check back later", cls: "" },
  nurture: { label: "Weak evidence", cls: "" },
  suppressed: { label: "Do not contact", cls: "bad" },
  closed: { label: "Closed", cls: "outline" },
  merged: { label: "Merged duplicate", cls: "outline" },
  no_evidence: { label: "No usable evidence", cls: "outline" },
};
export const GOAL = { on_track: ["On track", "ok"], at_risk: ["At risk", "warn"], off_track: ["Off track", "bad"] };

// Icons: a few inline SVG paths (Lucide shapes), so no icon library is needed.
const P = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  megaphone: '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
  calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  chart: '<path d="M3 3v18h18"/><path d="M18 17V9M13 17V5M8 17v-3"/>',
  heart: '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
  history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5M12 7v5l4 2"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4M12 17h.01"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  pen: '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  shieldOff: '<path d="m2 2 20 20M5 5a1 1 0 0 0-1 1v7c0 5 3.5 7.5 7.67 8.94a1 1 0 0 0 .67.01c2.35-.82 4.48-1.97 5.9-3.71M9.3 3.53A10 10 0 0 0 11.24 2.28a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1v7a9.8 9.8 0 0 1-.08 1.26"/>',
  reset: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  dollar: '<path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  mic: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  keyboard: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M18 13h.01M8 17h8"/>',
  volume: '<path d="M11 5 6 9H2v6h4l5 4V5zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
};
// Icons8 icons (fetched by tools/fetch_icons.py) when present; the built-in open-source set otherwise.
// They're drawn as a CSS mask, so they take the text colour like the built-in ones.
let I8 = null;
export async function loadIcons() {
  try { const r = await fetch("/icons8/manifest.json"); if (r.ok) I8 = (await r.json()).icons; } catch { I8 = null; }
  return Boolean(I8 && Object.keys(I8).length);
}
export const icon = (name, size = 18, extra = "") => (I8?.[name]
  ? `<span class="i8 ${(extra.match(/class="([^"]*)"/) || [])[1] || ""}" style="--src:url(/icons8/${I8[name]});width:${size}px;height:${size}px" aria-hidden="true"></span>`
  : svgIcon(name, size, extra));
const svgIcon = (name, size = 18, extra = "") => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${P[name] || ""}</svg>`;

export function toast(text, bad = false) {
  const el = document.createElement("div");
  el.className = `toast ${bad ? "bad" : ""}`;
  el.textContent = text;
  document.getElementById("toasts").append(el);
  setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 300); }, 3600);
}

// App-wide state. bump() tells the shell to refresh the current page and counters.
export const app = { state: null, listeners: new Set() };
export function bump() { for (const fn of app.listeners) fn(); }

// Small router: path for the page, ?r=<id> for the record panel.
export function go(path) {
  history.pushState(null, "", path);
  dispatchEvent(new Event("route"));
}
export function openRecord(id) {
  const p = new URLSearchParams(location.search);
  p.set("r", id);
  history.pushState(null, "", `${location.pathname}?${p}`);
  dispatchEvent(new Event("route"));
}
export function closeRecord() {
  const p = new URLSearchParams(location.search);
  p.delete("r");
  history.pushState(null, "", `${location.pathname}${p.toString() ? `?${p}` : ""}`);
  dispatchEvent(new Event("route"));
}

// Busy-guard a button while an async action runs.
export async function withBusy(btn, fn) {
  if (btn) btn.disabled = true;
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { if (btn) btn.disabled = false; }
}
