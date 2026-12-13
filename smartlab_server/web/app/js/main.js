// App shell: sign-in, top bar, hash router, ⌘K palette.
import { api, get, post, live } from "./api.js";
import { h, icon, clear, menu, toast, fail, $ } from "./ui.js";
import { state, onChange, loadProjects, loadRuntimes, loadActive, wire } from "./state.js";
import * as lab from "./pages/lab.js";
import * as runs from "./pages/runs.js";
import * as models from "./pages/models.js";
import * as runtimes from "./pages/runtimes.js";
import * as settings from "./pages/settings.js";

const app = document.getElementById("app");
let cleanup = null;

const ROUTES = [
  [/^\/?$/, (m) => lab.home(m)],
  [/^\/nb\/([^/?]+)/, (m, p) => lab.notebook(m, decodeURIComponent(p[1]))],
  [/^\/project\/([^/?]+)/, (m, p) => lab.home(m, decodeURIComponent(p[1]))],
  [/^\/runs\/?$/, (m, _p, q) => runs.list(m, q)],
  [/^\/run\/(\d+)/, (m, p, q) => runs.detail(m, +p[1], q)],
  [/^\/compare/, (m, _p, q) => runs.compare(m, q)],
  [/^\/models\/?$/, (m) => models.list(m)],
  [/^\/model\/([^/?]+)/, (m, p) => models.detail(m, decodeURIComponent(p[1]))],
  [/^\/runtimes\/?$/, (m) => runtimes.page(m)],
  [/^\/settings\/?(\w*)/, (m, p) => settings.page(m, p[1] || "account")],
];

function parse() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = raw.split("?");
  return { path, q: new URLSearchParams(qs || "") };
}
export const go = (hash) => { if (location.hash !== hash) location.hash = hash; else route(); };

async function route() {
  const { path, q } = parse();
  if (path === "/login" || path === "/setup") return authPage();
  if (!state.me || !$("#main")) return boot();
  document.querySelector(".menu")?.remove();
  document.querySelectorAll(".scrim").forEach((s) => s.remove());
  cleanup?.(); cleanup = null;
  const main = clear($("#main"));
  navOn(path);
  for (const [re, fn] of ROUTES) {
    const m = path.match(re);
    if (m) {
      try { cleanup = (await fn(main, m, q)) || null; } catch (e) { main.append(h("div.page", h("div.empty", h("b", "That didn't load"), e.message))); }
      return;
    }
  }
  main.append(h("div.page", h("div.empty", h("b", "Nothing here"), h("a", { href: "#/" }, "Back to the lab"))));
}

// ---------------------------------------------------------------- sign in
async function authPage() {
  cleanup?.(); cleanup = null; live.stop();
  const st = await get("/auth/state").catch(() => ({}));
  const setup = !!st.needs_owner;
  const email = h("input.text", { type: "email", autocomplete: "username", required: true });
  const pass = h("input.text", { type: "password", autocomplete: setup ? "new-password" : "current-password", required: true, minlength: setup ? 10 : undefined });
  const name = h("input.text", { autocomplete: "name" });
  const err = h("div.err");
  const submit = h("button.btn.primary", { type: "submit", style: { width: "100%", justifyContent: "center", padding: "8px" } }, setup ? "Create the owner account" : "Sign in");
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault(); err.textContent = ""; submit.disabled = true;
    try {
      const body = { email: email.value.trim(), password: pass.value };
      if (setup) body.name = name.value.trim();
      await post(setup ? "/auth/register" : "/auth/login", setup ? body : { ...body, device: "web" });
      state.me = null;
      location.hash = "#/";
    } catch (x) { err.textContent = x.message; } finally { submit.disabled = false; }
  } },
    setup ? h("label.field", h("span", "Your name"), name) : null,
    h("label.field", h("span", "Email"), email),
    h("label.field", h("span", "Password"), pass),
    setup ? h("div.hint", { style: { marginTop: "-6px", marginBottom: "10px" } }, "At least 10 characters. This first account owns the lab.") : null,
    err, submit);
  clear(app).append(h("div.auth", h("div.box.stagger",
    h("div.logo", h("img", { src: "/app/icon-256.png", alt: "" }), h("div", h("h1", setup ? "Set up Smart Lab" : "Smart Lab"), h("div.slogan", "Notebooks that run anywhere. Results that come home."))),
    h("div.card", { style: { padding: "20px" } }, form))));
  setTimeout(() => (setup ? name : email).focus(), 30);
}

// ---------------------------------------------------------------- shell
let booting = null;
function boot() {
  booting = booting || doBoot().finally(() => { booting = null; });
  return booting;
}
async function doBoot() {
  try {
    state.me = (await api("/auth/me")).user;
  } catch { state.me = null; if (!location.hash.startsWith("#/login")) location.hash = "#/login"; return authPage(); }
  await Promise.all([loadProjects(), loadRuntimes(), loadActive()]).catch(fail);
  if (!$("#main")) shell();
  wire();
  live.start();
  setTimeout(route);
}

function navOn(path) {
  const sect = /^\/(runs?|compare)(\/|$)/.test(path) ? "runs" : /^\/models?/.test(path) ? "models" : path.startsWith("/runtimes") ? "runtimes" : path.startsWith("/settings") ? "" : "lab";
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on", a.dataset.s === sect));
}

function shell() {
  const count = h("span.count");
  const setCount = () => { count.textContent = state.active ? String(state.active) : ""; };
  setCount();
  onChange((w) => { if (w === "active") setCount(); });
  const av = h("button.avatar", { title: state.me.email, onclick: () => menu(av, [
    { label: state.me.name, sub: state.me.email, icon: "flask", fn: () => go("#/settings/account") },
    "-",
    { label: "Settings", icon: "gear", fn: () => go("#/settings/account") },
    { label: "AI access (MCP)", icon: "key", fn: () => go("#/settings/ai") },
    { label: "Activity", icon: "history", fn: () => go("#/settings/activity") },
    { label: "API docs", icon: "link", fn: () => window.open("/api/docs", "_blank") },
    "-",
    { label: "Sign out", icon: "x", fn: async () => { await post("/auth/logout").catch(() => {}); state.me = null; go("#/login"); } },
  ]) }, (state.me.name || state.me.email)[0].toUpperCase());
  const top = h("header#top",
    h("a.brand", { href: "#/" }, h("img", { src: "/app/icon-256.png", alt: "" }), "Smart Lab"),
    h("nav.nav",
      h("a", { href: "#/", "data-s": "lab" }, "Lab"),
      h("a", { href: "#/runs", "data-s": "runs" }, "Runs", count),
      h("a", { href: "#/models", "data-s": "models" }, "Models"),
      h("a", { href: "#/runtimes", "data-s": "runtimes" }, "Runtimes")),
    h("div.spacer"),
    h("button.search-btn", { onclick: palette, title: "Search everything (⌘K)" }, icon("search", "icon"), h("span.grow", { style: { textAlign: "left" } }, "Search or jump to…"), h("span.kbd", "⌘K")),
    av);
  clear(app).append(top, h("main#main"));
  live.on("disconnected", () => toast("Lost the live connection, retrying…", { ms: 2500 }));
}

// ---------------------------------------------------------------- ⌘K palette
async function palette() {
  if (document.querySelector(".palette")) return;
  const inp = h("input", { placeholder: "Notebooks, runs, models, runtimes, actions…", "aria-label": "Search" });
  const list = h("div.list");
  const box = h("div.modal.palette", inp, list);
  const scrim = h("div.scrim", { onmousedown: (e) => { if (e.target === scrim) close(); } }, box);
  const close = () => scrim.remove();
  document.body.append(scrim);
  inp.focus();
  const base = [
    ...state.notebooks.map((n) => ({ label: n.name, sub: n.project.name, icon: "nb", k: "notebook", go: "#/nb/" + n.id })),
    ...state.projects.map((p) => ({ label: p.name, sub: `${p.notebooks} notebooks`, icon: "folder", k: "project", go: "#/project/" + p.slug })),
    ...state.runtimes.map((r) => ({ label: r.name, sub: r.state, icon: "chip", k: "runtime", go: "#/runtimes" })),
    { label: "New notebook", icon: "plus", k: "action", fn: () => lab.newNotebook() },
    { label: "Import a notebook", icon: "upload", k: "action", fn: () => lab.importNotebook() },
    { label: "Add a runtime", icon: "plus", k: "action", fn: () => { go("#/runtimes"); setTimeout(runtimes.addRuntime, 50); } },
    { label: "Compare runs", icon: "compare", k: "action", go: "#/runs" },
    { label: "Connect an AI agent (MCP)", icon: "key", k: "action", go: "#/settings/ai" },
  ];
  let extra = [], items = [], hl = 0;
  get("/runs?limit=30").then((r) => { extra = r.runs.map((x) => ({ label: `#${x.number} ${x.title || x.notebook?.name || "Session"}`, sub: `${x.status} · ${x.runtime?.name || ""}`, icon: "runs", k: "run", go: "#/run/" + x.id })); draw(); }).catch(() => {});
  get("/models").then((r) => { extra = extra.concat(r.models.map((m) => ({ label: m.name, sub: `${m.versions} versions`, icon: "model", k: "model", go: "#/model/" + encodeURIComponent(m.name) }))); draw(); }).catch(() => {});
  const pick = (it) => { close(); if (it.fn) it.fn(); else go(it.go); };
  const draw = () => {
    const q = inp.value.trim().toLowerCase();
    const all = [...base, ...extra];
    items = (q ? all.filter((i) => (i.label + " " + (i.sub || "")).toLowerCase().includes(q)) : all.filter((i) => i.k !== "run").slice(0, 12).concat(extra.filter((i) => i.k === "run").slice(0, 5))).slice(0, 40);
    hl = Math.min(hl, Math.max(0, items.length - 1));
    list.replaceChildren(...items.map((it, i) => h("div.item" + (i === hl ? ".hl" : ""), { onclick: () => pick(it), onmousemove: () => { if (hl !== i) { hl = i; draw(); } } },
      icon(it.icon, "icon"), h("span.ellipsis", it.label), it.sub ? h("span.faint.ellipsis", { style: { fontSize: "12.5px" } }, it.sub) : null, h("span.k", it.k))));
    if (!items.length) list.append(h("div.empty", { style: { padding: "20px" } }, "No matches"));
    list.querySelector(".hl")?.scrollIntoView({ block: "nearest" });
  };
  inp.addEventListener("input", () => { hl = 0; draw(); });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { hl = Math.min(items.length - 1, hl + 1); draw(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { hl = Math.max(0, hl - 1); draw(); e.preventDefault(); }
    else if (e.key === "Enter" && items[hl]) pick(items[hl]);
    else if (e.key === "Escape") close();
  });
  draw();
}

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && state.me) { e.preventDefault(); palette(); }
});
window.addEventListener("hashchange", route);
boot();
