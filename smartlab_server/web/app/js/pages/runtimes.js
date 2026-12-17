// Runtimes: where notebooks run. Your own machines, SSH GPU boxes, Google Colab and Kaggle.
import { get, post, patch, del } from "../api.js";
import { h, icon, btn, ibtn, clear, toast, fail, modal, menu, confirmBox, promptBox, ago, bytes, kindIcon, kindName, statusEl, copy } from "../ui.js";
import { state, onChange, loadRuntimes, isOwner } from "../state.js";
import { meter } from "../charts.js";

const PKGS = ["torch", "tensorflow", "jax", "transformers", "numpy", "pandas", "scikit-learn", "xgboost", "lightgbm", "matplotlib"];
const KINDS = [
  ["machine", "This machine or any computer", "Run the small Smart Lab worker on a laptop, desktop or the server itself. Interactive cells and jobs."],
  ["ssh", "A rented GPU box over SSH", "Smart Lab logs in with its own key and starts the worker for you. Vast, RunPod, Lambda, any Linux box."],
  ["colab", "Google Colab", "Sign in with Google once: every job gets a fresh Colab GPU, and its results come home. (Or paste a cell into Colab for interactive cells.)"],
  ["kaggle", "Kaggle", "Jobs only: the notebook runs as a private Kaggle kernel on CPU, T4 GPUs or TPU, and the results come home."],
];
export const COLAB_ACCS = { cpu: "CPU only", "gpu-t4": "T4 GPU (free)", "gpu-l4": "L4 GPU", "gpu-g4": "G4 GPU", "gpu-a100": "A100 GPU",
  "gpu-h100": "H100 GPU", "tpu-v5e1": "TPU v5e-1", "tpu-v6e1": "TPU v6e-1" };
const colabApi = (r) => r.kind === "colab" && (r.config || {}).mode === "api";
const workerCmd = (server, token) => `curl -fsSL ${server}/worker.py -o smartlab-worker.py\npython3 smartlab-worker.py --server ${server} --token ${token} --save`;

export async function page(main) {
  const pg = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, pg));
  const grid = h("div.cards");
  pg.append(h("div.page-head", h("div.grow", h("h1", "Runtimes"), h("div.muted", "Where notebooks run. Results always come home to this server.")),
    isOwner() ? btn("Add a runtime", addRuntime, "primary", "plus") : null), grid);
  const draw = () => {
    clear(grid);
    if (!state.runtimes.length) {
      grid.append(h("div.card.empty", { style: { gridColumn: "1 / -1" } }, h("b", "No runtimes yet"), "Add your laptop, a GPU box, Colab or Kaggle.", h("div", { style: { marginTop: "12px" } }, isOwner() ? btn("Add a runtime", addRuntime, "primary", "plus") : null)));
      return;
    }
    for (const r of state.runtimes) grid.append(card(r));
  };
  draw();
  const offs = [onChange((w) => { if (w === "runtimes") draw(); if (w === "stats") document.querySelectorAll("[data-rt]").forEach((el) => { const r = state.runtimes.find((x) => String(x.id) === el.dataset.rt); if (r) el.replaceWith(meters(r)); }); })];
  const tick = setInterval(() => loadRuntimes().catch(() => {}), 20000);
  return () => { offs.forEach((f) => f()); clearInterval(tick); };
}

function meters(r) {
  const s = r.stats || {};
  const el = h("div", { "data-rt": r.id });
  if (!r.online || !r.interactive) return el;
  if (s.gpu_util != null) el.append(meter("GPU", `${Math.round(s.gpu_util)}%${s.gpu_temp != null ? " · " + s.gpu_temp + "°C" : ""}`, s.gpu_util, true));
  if (s.gpu_mem_total) el.append(meter("GPU memory", `${(s.gpu_mem_used / 1024).toFixed(1)} / ${Math.round(s.gpu_mem_total / 1024)} GB`, 100 * s.gpu_mem_used / s.gpu_mem_total));
  if (s.cpu != null) el.append(meter("CPU", `${Math.round(s.cpu)}%`, s.cpu));
  if (s.ram_total) el.append(meter("RAM", `${(+s.ram_used).toFixed(1)} / ${Math.round(s.ram_total)} GB`, 100 * s.ram_used / s.ram_total));
  return el;
}

function card(r) {
  const i = r.info || {}, c = r.config || {};
  const gpus = (i.gpus || []).map((g) => g.name + (g.mem_mb ? ` · ${Math.round(g.mem_mb / 1024)} GB` : "")).join(", ");
  const pk = Object.entries(i.packages || {}).filter(([k]) => PKGS.includes(k));
  const sub = r.kind === "kaggle" ? (c.username ? `@${c.username} · default ${c.accelerator || "cpu"}` : "needs an API token")
    : colabApi(r) ? (c.google_hint ? `${c.account || "signed in"} · default ${COLAB_ACCS[c.accelerator] || c.accelerator}` : "needs Google sign-in")
    : [i.hostname, i.platform, i.python && "Python " + i.python].filter(Boolean).join(" · ") || (r.state === "waiting" ? "never connected" : "");
  const acts = [];
  if (isOwner()) {
    if (r.kind === "machine") acts.push(btn(r.online ? "Connect another way" : "Connect", () => connectMachine(r), r.online ? "sm ghost" : "sm primary", "terminal"));
    if (r.kind === "ssh") acts.push(r.state === "ready" || r.state === "busy" || r.state === "connecting" || r.state === "reconnecting"
      ? btn("Disconnect", () => act(r, "disconnect"), "sm", "x") : btn("Connect", () => act(r, "connect"), "sm primary", "link"),
      btn("Test", () => testRt(r), "sm ghost"));
    if (colabApi(r)) acts.push(r.online ? btn("Test", () => testRt(r), "sm ghost", "check") : btn("Sign in with Google", () => googleSignIn(r), "sm primary", "link"));
    else if (r.kind === "colab") acts.push(btn("Get the Colab cell", () => colabCell(r), r.online ? "sm ghost" : "sm primary", "copy"));
    if (r.kind === "kaggle") acts.push(btn("Test the token", () => testRt(r), "sm ghost", "check"));
    acts.push(btn("Settings", () => editRuntime(r), "sm ghost", "gear"));
  }
  return h("div.card.rt",
    h("div.top", h("div.kind", icon(kindIcon(r.kind))),
      h("div.grow", { style: { minWidth: 0 } }, h("div.row", h("span.name.ellipsis", r.name), h("span.grow"), statusEl(r.state)),
        h("div.muted.ellipsis", { style: { fontSize: "12.5px" } }, kindName(r.kind), sub ? " · " + sub : ""))),
    gpus ? h("div.gpu", icon("chip", "icon"), " ", gpus, i.cuda ? h("span.faint", ` · CUDA ${i.cuda}`) : null) : null,
    meters(r),
    r.error ? h("div.errbox", { style: { margin: 0, padding: "6px 10px" } }, r.error) : null,
    pk.length ? h("div.pkgs", pk.map(([k, v]) => h("span.chip", `${k} ${v}`))) : null,
    h("div.row.faint", { style: { fontSize: "12px" } }, !r.interactive ? "Jobs only" : `${r.sessions} kernel${r.sessions === 1 ? "" : "s"}`, " · ", `${r.active_runs} running`, r.interactive ? ` · seen ${ago(r.last_seen)}` : ""),
    acts.length ? h("div.acts", acts, h("span.grow"), ibtn("more", "More", (e) => menu(e.currentTarget, [
      { label: "Rename", icon: "text", fn: async () => { const v = await promptBox("Rename runtime", "Name", r.name); if (v) { await patch(`/runtimes/${r.id}`, { name: v }); loadRuntimes(); } } },
      { label: "Recent log", icon: "terminal", fn: () => showLog(r) },
      r.interactive ? { label: "New worker token", sub: "The old one stops working", icon: "key", fn: () => newToken(r) } : null,
      colabApi(r) && r.online ? { label: "Sign in with another Google account", icon: "link", fn: () => googleSignIn(r) } : null,
      colabApi(r) && r.online ? { label: "Sign out of Google", sub: "Jobs stop until you sign in again", icon: "x", fn: async () => {
        if (!(await confirmBox("Sign out of Google?", "Smart Lab forgets its Google token for this runtime. To cut it off at Google too, remove its access at myaccount.google.com/permissions.", "Sign out"))) return;
        try { await post(`/runtimes/${r.id}/google/forget`); loadRuntimes(); toast("Signed out"); } catch (e) { fail(e); }
      } } : null,
      r.kind !== "kaggle" ? { label: "Runs here", icon: "runs", fn: () => { location.hash = "#/runs?runtime=" + r.id; } } : null,
      "-",
      { label: "Remove", icon: "trash", fn: async () => {
        if (!(await confirmBox(`Remove ${r.name}?`, "Its past runs and results stay.", "Remove"))) return;
        try { await del(`/runtimes/${r.id}`); loadRuntimes(); } catch (e) { fail(e); }
      } },
    ].filter(Boolean)))) : null);
}

async function act(r, what) {
  try { await post(`/runtimes/${r.id}/${what}`); toast(what === "connect" ? `Connecting to ${r.name}…` : "Disconnected"); loadRuntimes(); } catch (e) { fail(e); }
}
async function testRt(r) {
  toast("Testing…", { ms: 1500 });
  try {
    const x = await post(`/runtimes/${r.id}/test`);
    toast(r.kind === "kaggle" ? `Kaggle says hello, @${x.username}` : colabApi(r) ? `Colab answers for ${x.account || "your account"}${x.sessions ? ` · ${x.sessions} Colab machine${x.sessions === 1 ? "" : "s"} running` : ""}` : r.kind === "ssh" ? `SSH works: Python ${x.python}${x.gpus?.length ? " · " + x.gpus.join(", ") : ""}` : x.online ? "Online" : "Not connected", { ms: 6000 });
    loadRuntimes();
  } catch (e) { fail(e); }
}
async function showLog(r) {
  const x = await get(`/runtimes/${r.id}/log`);
  modal({ title: `${r.name} · log`, wide: true, body: h("pre.cmd", (x.log || []).map((l) => typeof l === "string" ? l : `${l.at || ""} ${l.text || JSON.stringify(l)}`).join("\n") || "(nothing yet)"), actions: [{ label: "Close" }] });
}
async function newToken(r) {
  if (!(await confirmBox("Make a new worker token?", "The worker using the old token disconnects.", "New token"))) return;
  const x = await post(`/runtimes/${r.id}/token`);
  showMachine(x.runtime, x.runtime.worker_token, x.server);
}
async function connectMachine(r) {
  if (!(await confirmBox(`Connect a computer as ${r.name}`, "Smart Lab makes a new worker token for it (an older one stops working).", "Show the command"))) return;
  const x = await post(`/runtimes/${r.id}/token`);
  showMachine(x.runtime, x.runtime.worker_token, x.server);
}
function showMachine(r, token, server) {
  const cmd = workerCmd(server, token);
  modal({ title: `Connect ${r.name}`, wide: true, body: [
    h("p.muted", { style: { marginTop: 0 } }, "On the computer, with Python 3.9 or newer (it installs jupyter_client and ipykernel if they're missing):"),
    h("pre.cmd", cmd), btn("Copy", () => copy(cmd), "sm", "copy"),
    h("p.muted", "Use a different Python for the kernels (a venv with torch, say) with ", h("code.mono", "--python ~/venv/bin/python"), ". After the first time, ", h("code.mono", "python3 smartlab-worker.py"), " is enough: ", h("code.mono", "--save"), " remembered the rest."),
    h("p.hint", "The computer must reach this server over your tailnet. The token is shown only now."),
  ], actions: [{ label: "Done", cls: "primary" }] });
}
async function colabCell(r) {
  try {
    const x = await post(`/runtimes/${r.id}/colab-cell`);
    modal({ title: "Connect Google Colab", wide: true, body: [
      x.has_authkey ? null : h("div.errbox", { style: { fontFamily: "var(--ui)" } }, "Add an ephemeral Tailscale auth key in this runtime's Settings first: Colab has to join your tailnet to reach Smart Lab."),
      h("p.muted", { style: { marginTop: 0 } }, "1. Open a Colab notebook and pick a GPU runtime. 2. Paste this as the first cell and run it. 3. Keep the tab open; this card turns ready."),
      h("pre.cmd", x.cell), btn("Copy the cell", () => copy(x.cell, "Cell copied"), "sm primary", "copy"),
      h("p.hint", "With Tailnet Lock on, sign the auth key first: tailscale lock sign <key>. The Colab node is ephemeral and leaves your tailnet when the runtime is recycled."),
    ], actions: [{ label: "Done" }] });
  } catch (e) { fail(e); }
}

async function googleSignIn(r) {
  let url;
  try { url = (await post(`/runtimes/${r.id}/google/start`)).url; } catch (e) { return fail(e); }
  const code = h("input.text.mono", { placeholder: "4/0A…", autocomplete: "off", spellcheck: "false" });
  modal({ title: `Sign ${r.name} in to Google`, wide: true, body: [
    h("p.muted", { style: { marginTop: 0 } }, "1. Open Google's sign-in page and choose the Google account you use for Colab. 2. Allow access: Google then shows a code. 3. Paste the code here."),
    h("div", { style: { marginBottom: "12px" } }, btn("Open Google sign-in", () => window.open(url, "_blank", "noopener"), "primary", "link")),
    h("label.field", h("span", "Code from Google"), code),
    h("p.hint", "Google may call the app \"Google Cloud SDK\": Smart Lab signs in the same way Google's own Colab CLI does. Smart Lab asks only for your email and Colab access, and keeps the token encrypted on this server. Each job starts a Colab machine on that account and releases it when the job ends."),
  ], actions: [{ label: "Cancel" }, { label: "Finish", cls: "primary", fn: async () => {
    const x = await post(`/runtimes/${r.id}/google/finish`, { code: code.value.trim() });
    await loadRuntimes();
    toast(`Signed in as ${x.runtime.config.account || "your Google account"}`, { ms: 5000 });
  } }] });
}

// ------------------------------------------------------------------ add / edit
const field = (label, el, hint) => h("label.field", h("span", label), el, hint ? h("div.hint", { style: { marginTop: "4px" } }, hint) : null);
function kindForm(kind, c = {}) {
  const els = {};
  const inp = (k, ph, type = "text", value = c[k] ?? "") => (els[k] = h("input.text" + (type === "password" ? ".mono" : ""), { type, placeholder: ph, value: value ?? "", autocomplete: "off" }));
  const body = [];
  if (kind === "ssh") body.push(
    h("div", { style: { display: "grid", gridTemplateColumns: "1fr 90px", gap: "10px" } }, field("Host", inp("host", "gpu-box or 100.x.y.z")), field("Port", inp("port", "22", "text", c.port ?? ""))),
    field("User", inp("user", "root")),
    field("Python on the box", inp("python", "python3"), "A venv with your libraries works, e.g. /root/venv/bin/python"),
    field("Work folder", inp("workdir", "~/smartlab")),
    field("Setup command (optional)", inp("setup", "pip install -q torch torchvision"), "Runs once before the worker starts on each connection."));
  if (kind === "colab") {
    const mode = c.mode || (c.authkey_hint ? "cell" : "api");
    els.mode = h("select.text", [["api", "Through Google's API: sign in once, jobs only (recommended)"], ["cell", "Paste a cell into Colab: interactive, needs a Tailscale key"]].map(([v, t]) => h("option", { value: v, selected: mode === v }, t)));
    const accs = state.colabAccelerators.length ? state.colabAccelerators : Object.keys(COLAB_ACCS);
    els.accelerator = h("select.text", accs.map((a) => h("option", { value: a, selected: (c.accelerator || "gpu-t4") === a }, COLAB_ACCS[a] || a)));
    const api = h("div", field("Default accelerator", els.accelerator, "Free Colab accounts get CPU and T4; L4, A100, H100 and TPUs need Colab Pro or compute units."));
    const cell = h("div", field("Tailscale auth key", inp("authkey", c.authkey_hint ? `saved (${c.authkey_hint}); paste to replace` : "tskey-auth-…", "password", ""),
      "Make one in the Tailscale admin console: ephemeral, reusable, pre-approved. Sign it if Tailnet Lock is on."));
    const show = () => { api.classList.toggle("hidden", els.mode.value !== "api"); cell.classList.toggle("hidden", els.mode.value !== "cell"); };
    els.mode.onchange = show; show();
    body.push(field("How it connects", els.mode), api, cell);
  }
  if (kind === "kaggle") body.push(
    field("Kaggle API token", inp("token", c.token_hint ? `saved (${c.token_hint}); paste to replace` : "KGAT_… from kaggle.com/settings → API", "password", ""),
      "Or use the legacy username + key below."),
    h("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" } }, field("Username (legacy)", inp("username", "")), field("Key (legacy)", inp("key", c.key_hint ? `saved (${c.key_hint})` : "", "password", ""))),
    field("Default accelerator", (els.accelerator = h("select.text", (state.accelerators.length ? state.accelerators : ["cpu", "gpu-t4", "tpu-v5e"]).map((a) => h("option", { value: a, selected: (c.accelerator || "cpu") === a }, { cpu: "CPU only", "gpu-t4": "GPU (T4 ×2)", "tpu-v5e": "TPU v5e-8" }[a] || a)))), "GPU and TPU time comes out of the account's weekly Kaggle quota."),
    h("label.row", { style: { marginBottom: "12px" } }, (els.internet = h("input", { type: "checkbox", checked: c.internet !== false })), "Internet on by default"),
    field("Datasets to attach (optional)", inp("datasets", "owner/dataset, owner/other", "text", (c.datasets || []).join?.(", ") || c.datasets || "")));
  if (kind === "machine") body.push(field("Description (optional)", inp("description", "My desktop, RTX 4090")));
  const read = () => {
    const out = {};
    for (const [k, el] of Object.entries(els)) {
      if (el.type === "checkbox") out[k] = el.checked;
      else if (k === "port") { if (el.value.trim()) out[k] = +el.value.trim(); }
      else if (k === "datasets") out[k] = el.value.split(",").map((s) => s.trim()).filter(Boolean);
      else if (el.value.trim() || !["token", "key", "authkey"].includes(k)) out[k] = el.value.trim();
    }
    return out;
  };
  return { body, read };
}

export function addRuntime() {
  if (!isOwner()) return toast("Only the owner can add runtimes.", { bad: true });
  let kind = null;
  const tiles = h("div", { style: { display: "grid", gap: "8px" } }, KINDS.map(([k, t, d]) => h("button.card", {
    style: { textAlign: "left", cursor: "pointer", display: "flex", gap: "12px", alignItems: "flex-start" },
    onclick: () => { kind = k; step2(); } }, h("div.kind", { style: { width: "34px", height: "34px", borderRadius: "8px", background: "var(--raised)", display: "grid", placeItems: "center", flex: "none" } }, icon(kindIcon(k))),
    h("div", h("b", t), h("div.muted", { style: { fontSize: "12.5px", marginTop: "2px" } }, d)))));
  const m = modal({ title: "Add a runtime", wide: true, body: tiles, actions: [{ label: "Cancel" }] });
  function step2() {
    m.close();
    const name = h("input.text", { placeholder: { machine: "My laptop", ssh: "A100 box", colab: "Colab", kaggle: "Kaggle" }[kind] });
    const f = kindForm(kind);
    modal({ title: "Add " + kindName(kind), wide: true, body: [field("Name", name), ...f.body], actions: [{ label: "Back", fn: () => { addRuntime(); } }, { label: "Add", cls: "primary", fn: async () => {
      const x = await post("/runtimes", { name: name.value.trim(), kind, config: f.read() });
      await loadRuntimes();
      const r = x.runtime;
      if (kind === "machine") showMachine(r, r.worker_token, x.server);
      else if (kind === "ssh") modal({ title: `Let Smart Lab into ${r.name}`, wide: true, body: [
        h("p.muted", { style: { marginTop: 0 } }, "Add Smart Lab's public key to ~/.ssh/authorized_keys on the box, then press Connect on its card:"),
        h("pre.cmd", r.public_key || ""), btn("Copy key", () => copy(r.public_key || ""), "sm", "copy"),
        h("p.hint", "Smart Lab opens the connection itself and tunnels back over SSH, so the box needs no route to your tailnet.")], actions: [{ label: "Test now", fn: () => testRt(r) }, { label: "Done", cls: "primary" }] });
      else if (kind === "colab" && colabApi(r)) googleSignIn(r);
      else if (kind === "colab") colabCell(r);
      else if (kind === "kaggle") testRt(r);
    } }] });
    setTimeout(() => name.focus(), 30);
  }
}

function editRuntime(r) {
  const name = h("input.text", { value: r.name });
  const f = kindForm(r.kind, r.config || {});
  const pub = r.kind === "ssh" ? h("div", h("div.hint", { style: { marginBottom: "4px" } }, "Smart Lab's public key"), h("pre.cmd", "loading…")) : null;
  if (pub) get("/ssh-key").then((x) => { pub.lastChild.textContent = x.public_key; }).catch(() => {});
  modal({ title: `${r.name} settings`, wide: true, body: [field("Name", name), ...f.body, pub], actions: [{ label: "Cancel" }, { label: "Save", cls: "primary", fn: async () => {
    await patch(`/runtimes/${r.id}`, { name: name.value.trim() || r.name, config: f.read() });
    await loadRuntimes(); toast("Saved");
  } }] });
}
