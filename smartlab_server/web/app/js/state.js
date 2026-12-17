// Shared app state: who is signed in, and cached lists that live events keep fresh.
import { get, live } from "./api.js";

export const state = { me: null, projects: [], notebooks: [], runtimes: [], accelerators: [], colabAccelerators: [], server: "", active: 0 };
const subs = new Set();
export const onChange = (fn) => { subs.add(fn); return () => subs.delete(fn); };
const changed = (what) => subs.forEach((fn) => fn(what));

export async function loadProjects() {
  const [p, n] = await Promise.all([get("/projects"), get("/notebooks")]);
  state.projects = p.projects; state.notebooks = n.notebooks;
  changed("projects");
}
export async function loadRuntimes() {
  const r = await get("/runtimes");
  state.runtimes = r.runtimes; state.accelerators = r.accelerators; state.colabAccelerators = r.colab_accelerators || []; state.server = r.server;
  changed("runtimes");
}
export async function loadActive() {
  const r = await get("/runs?status=active&limit=50");
  state.active = r.runs.length;
  changed("active");
}
export const isOwner = () => state.me?.role === "owner";
export const canWrite = () => !!state.me && state.me.scope !== "read";
export const rt = (id) => state.runtimes.find((r) => r.id === id || r.slug === id);

let wired = false;
export function wire() {
  if (wired) return;
  wired = true;
  const later = (fn, ms = 250) => () => { clearTimeout(fn.t); fn.t = setTimeout(fn, ms); };
  const proj = later(() => loadProjects().catch(() => {}));
  const rts = later(() => loadRuntimes().catch(() => {}), 400);
  const act = later(() => loadActive().catch(() => {}), 300);
  live.on("projects", proj); live.on("notebooks", proj); live.on("notebook", proj);
  live.on("runtimes", rts); live.on("session", rts);
  live.on("run", () => { act(); proj(); });
  live.on("run_deleted", act);
  live.on("stats", (e) => {
    const r = state.runtimes.find((x) => x.id === e.runtime);
    if (r) { r.stats = e.stats; changed("stats"); }
  });
  live.on("connected", () => { proj(); rts(); act(); });
}
