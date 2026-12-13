// REST client and the live event stream. The web app signs in with the sls cookie, so writes carry X-SmartLab: 1.

export class ApiError extends Error {
  constructor(status, detail) { super(detail); this.status = status; }
}

export async function api(path, { method = "GET", body, raw = false, form } = {}) {
  const headers = { "X-SmartLab": "1" };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const r = await fetch("/api/v1" + path, { method, headers, body: payload, credentials: "same-origin" });
  if (r.status === 401 && !path.startsWith("/auth/")) { location.hash = "#/login"; throw new ApiError(401, "Please sign in."); }
  if (!r.ok) {
    let detail = r.statusText;
    try { const j = await r.json(); detail = typeof j.detail === "string" ? j.detail : (j.detail?.[0]?.msg || detail); } catch {}
    throw new ApiError(r.status, detail);
  }
  if (raw) return r;
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
export const get = (p) => api(p);
export const post = (p, body = {}) => api(p, { method: "POST", body });
export const put = (p, body) => api(p, { method: "PUT", body });
export const patch = (p, body) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });

// ---- live events: one EventSource for the whole app, handlers by type ("*" gets everything)
const handlers = new Map();
let es = null, alive = false;
export const live = {
  on(type, fn) {
    if (!handlers.has(type)) handlers.set(type, new Set());
    handlers.get(type).add(fn);
    return () => handlers.get(type)?.delete(fn);
  },
  start() {
    if (es) return;
    es = new EventSource("/api/v1/stream");
    es.onopen = () => { if (!alive) { alive = true; fire({ type: "connected" }); } };
    es.onerror = () => { if (alive) { alive = false; fire({ type: "disconnected" }); } };
    es.onmessage = (m) => { try { fire(JSON.parse(m.data)); } catch (e) { console.warn(e); } };
  },
  stop() { es?.close(); es = null; alive = false; },
  get connected() { return alive; },
};
function fire(e) {
  for (const k of [e.type, "*"]) for (const fn of handlers.get(k) || []) { try { fn(e); } catch (err) { console.error(err); } }
}
