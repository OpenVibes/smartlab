// The Lab: project index, overview, and the notebook editor.
import { api, get, post, put, patch, del, live } from "../api.js";
import { h, icon, btn, ibtn, clear, toast, fail, modal, menu, confirmBox, promptBox, ago, dur, bytes, num, markdown, statusEl, kindIcon, debounce, copy } from "../ui.js";
import { state, onChange, loadProjects, canWrite, rt } from "../state.js";
import { makeEditor } from "../editor.js";
import { renderOutputs, outputsText } from "../outputs.js";
import { lineChart, meter } from "../charts.js";
import { runRow, runsTable } from "./runs.js";
import { COLAB_ACCS } from "./runtimes.js";

const uid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2)).replace(/-/g, "").slice(0, 8);

// ------------------------------------------------------------------ index (left column)
function indexColumn(currentNb) {
  const col = h("aside.index");
  const open = new Set(JSON.parse(localStorage.getItem("sl.closed") || "[]"));
  const draw = () => {
    clear(col).append(h("div.head", h("span", "Projects"), h("span.row", { style: { gap: "0" } },
      canWrite() ? ibtn("upload", "Import a notebook", () => importNotebook()) : null,
      canWrite() ? ibtn("plus", "New notebook", () => newNotebook()) : null)));
    for (const p of state.projects) {
      const nbs = state.notebooks.filter((n) => n.project.id === p.id);
      const closed = open.has(p.id);
      col.append(h("div.proj",
        h("div.pname", { onclick: (e) => {
          if (e.target.closest(".n")) return;
          closed ? open.delete(p.id) : open.add(p.id);
          localStorage.setItem("sl.closed", JSON.stringify([...open])); draw();
        }, ondblclick: () => { location.hash = "#/project/" + p.slug; } },
          icon(closed ? "folder" : "folder", "icon"), h("span.ellipsis", p.name),
          h("a.n", { href: "#/project/" + p.slug, title: "Open project" }, String(nbs.length))),
        closed ? null : nbs.map((n) => h("a.nbrow" + (String(n.id) === String(currentNb) ? ".on" : ""), { href: "#/nb/" + n.id, title: n.name },
          icon("nb"), h("span.ellipsis.grow", n.name),
          n.last_run && ["running", "queued", "starting"].includes(n.last_run.status) ? h("span.dot." + n.last_run.status) : null))));
    }
    if (!state.projects.length) col.append(h("div.empty", { style: { padding: "20px 8px" } }, "No projects yet."));
  };
  draw();
  const off = onChange((w) => { if (w === "projects") draw(); });
  return { el: col, off };
}

export async function newNotebook(projectRef) {
  const projSel = h("select.text", state.projects.map((p) => h("option", { value: p.id, selected: projectRef && (p.slug === projectRef || p.id === projectRef) }, p.name)), h("option", { value: "__new" }, "New project…"));
  const projName = h("input.text", { placeholder: "e.g. Image classifier" });
  const projWrap = h("label.field" + (state.projects.length ? ".hidden" : ""), h("span", "Project name"), projName);
  if (!state.projects.length) projSel.value = "__new";
  projSel.onchange = () => projWrap.classList.toggle("hidden", projSel.value !== "__new");
  const name = h("input.text", { placeholder: "e.g. train-baseline" });
  modal({ title: "New notebook", body: [h("label.field", h("span", "Project"), projSel), projWrap, h("label.field", h("span", "Notebook name"), name)],
    actions: [{ label: "Cancel" }, { label: "Create", cls: "primary", fn: async () => {
      let project = projSel.value;
      if (project === "__new") project = (await post("/projects", { name: projName.value.trim() || "Untitled project" })).project.id;
      const r = await post("/notebooks", { project, name: name.value.trim() || "Untitled",
        cells: [{ cell_type: "code", source: "" }] });
      await loadProjects();
      location.hash = "#/nb/" + r.notebook.id;
    } }] });
}

export function importNotebook(projectRef) {
  const file = h("input.text", { type: "file", accept: ".ipynb,.py" });
  const projSel = h("select.text", state.projects.map((p) => h("option", { value: p.id, selected: projectRef === p.slug }, p.name)));
  if (!state.projects.length) return toast("Make a project first (New notebook).", { bad: true });
  modal({ title: "Import a notebook", body: [h("label.field", h("span", "Project"), projSel), h("label.field", h("span", "A .ipynb notebook or a .py script (# %% cells)"), file)],
    actions: [{ label: "Cancel" }, { label: "Import", cls: "primary", fn: async () => {
      if (!file.files[0]) { toast("Pick a file", { bad: true }); return false; }
      const fd = new FormData(); fd.append("project", projSel.value); fd.append("file", file.files[0]);
      const r = await api("/notebooks/import", { method: "POST", form: fd });
      await loadProjects();
      location.hash = "#/nb/" + r.notebook.id;
    } }] });
}

// ------------------------------------------------------------------ home / project overview
export async function home(main, projectRef) {
  const idx = indexColumn();
  const content = h("div.scroll", { style: { height: "100%" } });
  main.append(h("div.lab", idx.el, content));
  let offs = [idx.off];
  const draw = async () => {
    const [ov, runsR] = await Promise.all([get("/overview"), projectRef ? get(`/runs?project=${encodeURIComponent(projectRef)}&limit=30`) : null]);
    const page = h("div.page.stagger");
    if (projectRef) {
      const p = state.projects.find((x) => x.slug === projectRef || String(x.id) === projectRef);
      if (!p) { clear(content).append(h("div.page", h("div.empty", h("b", "No such project")))); return; }
      const nbs = state.notebooks.filter((n) => n.project.id === p.id);
      page.append(h("div.page-head", h("div.grow", h("h1", p.name), h("div.muted", p.description || `${nbs.length} notebooks · ${p.runs} runs · ${p.models} models`)),
        canWrite() ? btn("Rename", async () => { const v = await promptBox("Rename project", "Name", p.name); if (v) { await patch(`/projects/${p.id}`, { name: v }); loadProjects(); } }, "ghost") : null,
        canWrite() ? btn("Import", () => importNotebook(p.slug), "", "upload") : null,
        canWrite() ? btn("New notebook", () => newNotebook(p.slug), "primary", "plus") : null));
      page.append(h("div.cards", nbs.map((n) => notebookCard(n))));
      if (!nbs.length) page.append(h("div.empty", h("b", "No notebooks here yet"), "Create one or import a .ipynb."));
      page.append(h("h2", "Runs"), runsR.runs.length ? h("div.panel", runsTable(runsR.runs)) : h("div.empty.panel", "No runs yet."));
      page.append(h("div.hint", { style: { marginTop: "14px" } }, "Stored on the server in ", h("span.mono", p.folder)));
    } else {
      const c = ov.counts;
      const running = ov.recent_runs.filter((r) => ["running", "starting", "queued"].includes(r.status));
      page.append(h("div.page-head", h("div.grow", h("h1", "Lab"), h("div.muted", "Notebooks that run anywhere. Results that come home.")),
        canWrite() ? btn("Import", () => importNotebook(), "", "upload") : null,
        canWrite() ? btn("New notebook", () => newNotebook(), "primary", "plus") : null));
      page.append(h("div.stats",
        stat(c.notebooks, "notebooks"), stat(c.runs, "runs"), stat(c.active, "running now", c.active ? "acc" : ""),
        stat(c.models, "models"), stat(bytes(ov.disk?.store_bytes ?? c.bytes) || "0 B", "results stored")));
      const left = h("div"), right = h("div");
      page.append(h("div.hello", left, right));
      left.append(h("h2", running.length ? "Running now" : "Recent runs"));
      left.append(ov.recent_runs.length ? h("div.panel", runsTable(running.length ? running : ov.recent_runs, { compact: true })) : h("div.panel.empty", h("b", "No runs yet"), "Open a notebook, pick a runtime and press Shift+Enter."));
      right.append(h("h2", "Runtimes"), h("div.panel", { style: { padding: "4px 0" } }, ov.runtimes.length ? ov.runtimes.map((r) => h("a.nbrow", { href: "#/runtimes", style: { padding: "8px 14px" } },
        icon(kindIcon(r.kind)), h("span.grow.ellipsis", r.name), h("span.faint", { style: { fontSize: "12px" } }, r.info?.gpus?.[0]?.name || ""), statusEl(r.state))) : h("div.empty", "None yet. ", h("a", { href: "#/runtimes" }, "Add one"))));
      right.append(h("h2", "Projects"), h("div.panel", { style: { padding: "4px 0" } }, state.projects.map((p) => h("a.nbrow", { href: "#/project/" + p.slug, style: { padding: "8px 14px" } },
        icon("folder"), h("span.grow.ellipsis", p.name), h("span.faint.mono", { style: { fontSize: "11.5px" } }, `${p.notebooks} nb · ${p.runs} runs`)))));
      if (ov.ai && ov.ai.enabled === false) right.append(h("div.hint", { style: { marginTop: "12px" } }, "AI help is off on this server."));
    }
    clear(content).append(page);
  };
  await draw();
  const redraw = debounce(() => draw().catch(() => {}), 600);
  offs.push(live.on("run", redraw), live.on("runtimes", redraw), onChange((w) => { if (w === "projects") redraw(); }));
  return () => offs.forEach((f) => f());
}
const stat = (v, l, cls = "") => h("div.card.stat", h("div.v" + (cls ? "." + cls : ""), String(v ?? 0)), h("div.l", l));
function notebookCard(n) {
  return h("a.card", { href: "#/nb/" + n.id, style: { textDecoration: "none", display: "block" } },
    h("div.row", icon("nb", "icon"), h("b.grow.ellipsis", n.name), h("span.faint.mono", { style: { fontSize: "11px" } }, "rev " + n.rev)),
    h("div.muted", { style: { fontSize: "12.5px", marginTop: "8px" } },
      n.last_run ? h("span.row", statusEl(n.last_run.status), h("span", `#${n.last_run.number} on ${n.last_run.runtime || "?"} · ${ago(n.last_run.at)}`)) : "Not run yet · edited " + ago(n.updated_at)));
}

// ------------------------------------------------------------------ notebook editor
export async function notebook(main, ref) {
  const data = await get(`/notebooks/${encodeURIComponent(ref)}`);
  const nb = data.notebook;
  const writable = canWrite();
  let rev = nb.rev, dirty = false, conflict = false, saving = null;
  let runtimeId = nb.runtime_id || pickRuntime();
  let session = data.sessions.find((s) => s.runtime_id === runtimeId) || null;
  let selected = null;
  const cells = [];
  const clearedOutputs = new Set();
  const offs = [];
  let ai = { enabled: false };
  get("/ai").then((r) => { ai = r; drawBar(); }).catch(() => {});

  const idx = indexColumn(nb.id);
  offs.push(idx.off);
  const cellsEl = h("div.cells");
  const scroller = h("div.nbscroll", cellsEl);
  const bar = h("div.nbbar");
  const side = h("aside.side");
  const lay = h("div.lab" + (localStorage.getItem("sl.side") === "0" ? "" : ".with-side"), idx.el, h("div.nbwrap", bar, scroller), side);
  main.append(lay);

  // ---------- saving
  const savedEl = h("span.saved", "Saved");
  const setSaved = (t) => { savedEl.textContent = t; };
  const payload = () => cells.map((c) => {
    const o = { id: c.id, cell_type: c.type, source: c.ed ? c.ed.text : c.source, metadata: c.metadata };
    if (clearedOutputs.has(c.id)) { o.outputs = []; o.execution_count = null; }
    return o;
  });
  async function save() {
    if (!writable || conflict) return;
    if (saving) { await saving; if (!dirty) return; }
    dirty = false;
    const sent = new Set(clearedOutputs);
    setSaved("Saving…");
    saving = put(`/notebooks/${nb.id}`, { cells: payload(), rev }).then((r) => {
      rev = r.rev; sent.forEach((id) => clearedOutputs.delete(id));
      setSaved(dirty ? "Unsaved" : "Saved");
    }).catch((e) => {
      if (e.status === 409) { conflict = true; setSaved("Changed elsewhere"); toast("This notebook was changed somewhere else.", { bad: true, ms: 15000, action: { label: "Load theirs", fn: () => { location.reload(); } } }); }
      else { dirty = true; setSaved("Not saved"); fail(e); }
    }).finally(() => { saving = null; });
    return saving;
  }
  const autosave = debounce(save, 900);
  const touched = () => { dirty = true; setSaved("Unsaved"); autosave(); };
  const flush = async () => { if (dirty) await save(); else if (saving) await saving; };

  // ---------- cells
  function makeCell(c, at = cells.length) {
    const cell = { id: c.id || uid(), type: c.cell_type || "code", source: c.source || "", metadata: c.metadata || {}, outputs: c.outputs || [], count: c.execution_count, status: "" };
    const cnt = h("span.cnt");
    const runb = h("button.iconbtn.runb", { title: "Run (Shift+Enter)", onclick: (e) => { e.stopPropagation(); select(cell); run(cell, false); } }, icon("play"));
    const gut = h("div.gut", cnt, writable ? runb : null);
    const src = h("div.src");
    const mdview = h("div.mdview.md", { ondblclick: () => writable && edit(cell) });
    const outs = h("div.outs");
    const timing = h("div.timing");
    const tools = h("div.ctools",
      ibtn("up", "Move up", () => move(cell, -1)), ibtn("down", "Move down", () => move(cell, 1)),
      ibtn(cell.type === "code" ? "text" : "code", "Switch to " + (cell.type === "code" ? "Markdown" : "code"), () => setType(cell, cell.type === "code" ? "markdown" : "code")),
      ibtn("trash", "Delete cell", () => remove(cell)),
      ibtn("more", "More", (e) => cellMenu(cell, e.currentTarget)));
    const body = h("div.body", src, mdview, h("div", outs), timing);
    cell.el = h("div.cell" + (cell.type === "markdown" ? ".md" : ""), { onmousedown: () => select(cell) }, gut, body, writable ? tools : null);
    Object.assign(cell, { cnt, outs, mdview, src, timing, tools });
    cell.ed = makeEditor(src, {
      doc: cell.source, lang: cell.type === "markdown" ? "markdown" : "python",
      onChange: (t) => { cell.source = t; touched(); },
      onFocus: () => { select(cell); cell.el.classList.add("edit"); },
      keys: {
        runAdvance: () => run(cell, true), run: () => run(cell, false),
        runInsert: () => { run(cell, false); const n = insert({ cell_type: "code" }, cells.indexOf(cell) + 1); edit(n); },
        escape: () => { cell.el.classList.remove("edit"); if (cell.type === "markdown") renderMd(cell); },
        up: () => { const p = cells[cells.indexOf(cell) - 1]; if (p) edit(p, "end"); },
        down: () => { const n = cells[cells.indexOf(cell) + 1]; if (n) edit(n, "start"); },
      },
      complete: writable ? (code, cursor) => (session && session.state === "idle" ? post(`/notebooks/${nb.id}/complete`, { runtime: runtimeId, code, cursor }) : Promise.resolve(null)) : null,
    });
    cell.ed.view.contentDOM.addEventListener("blur", () => setTimeout(() => {
      if (!cell.ed.focused) { cell.el.classList.remove("edit"); if (cell.type === "markdown") renderMd(cell); }
    }, 120));
    if (!writable) cell.ed.view.contentDOM.setAttribute("contenteditable", "false");
    if (cell.type === "markdown") renderMd(cell);
    drawOutputs(cell);
    drawCount(cell);
    cells.splice(at, 0, cell);
    return cell;
  }
  function renderMd(cell) { cell.mdview.innerHTML = markdown(cell.ed ? cell.ed.text : cell.source); }
  function drawCount(cell) {
    if (cell.type !== "code") { cell.cnt.textContent = ""; return; }
    cell.cnt.textContent = cell.status === "running" ? "[*]" : cell.status === "queued" ? "[ ]" : cell.count ? `[${cell.count}]` : "";
    cell.el.classList.toggle("busy", cell.status === "running");
    cell.el.classList.toggle("queued", cell.status === "queued");
  }
  function drawOutputs(cell, hidden = 0) {
    clear(cell.outs);
    if (cell.type !== "code") return;
    if (hidden > 0) cell.outs.append(h("div.out-more", `${hidden} earlier outputs not shown`));
    cell.outs.append(renderOutputs(cell.outputs, { onExplain: writable && ai.enabled !== false ? (box, err) => explain(cell, box, err) : null }));
  }
  function addbar(at) {
    if (!writable) return h("div.addbar");
    return h("div.addbar", h("div.line", h("div",
      btn("Code", () => edit(insert({ cell_type: "code" }, at())), "sm", "plus"),
      btn("Text", () => edit(insert({ cell_type: "markdown" }, at())), "sm", "plus"))));
  }
  function layout() {
    clear(cellsEl);
    cellsEl.append(addbar(() => 0));
    for (const c of cells) cellsEl.append(c.el, addbar(() => cells.indexOf(c) + 1));
    if (!cells.length) cellsEl.append(h("div.empty", h("b", "An empty notebook"), writable ? btn("Add a code cell", () => edit(insert({ cell_type: "code" }, 0)), "primary", "plus") : null));
  }
  function insert(c, at) {
    const cell = makeCell(c, at);
    layout(); touched();
    return cell;
  }
  async function remove(cell) {
    const i = cells.indexOf(cell);
    if (i < 0) return;
    const saved = { cell_type: cell.type, source: cell.ed.text, metadata: cell.metadata, outputs: cell.outputs, execution_count: cell.count, id: cell.id };
    cells.splice(i, 1); cell.ed.destroy();
    layout(); touched();
    select(cells[Math.min(i, cells.length - 1)] || null);
    toast("Cell deleted", { action: { label: "Undo", fn: () => { const c = makeCell(saved, Math.min(i, cells.length)); layout(); touched(); select(c); } } });
  }
  function move(cell, d) {
    const i = cells.indexOf(cell), j = i + d;
    if (j < 0 || j >= cells.length) return;
    cells.splice(i, 1); cells.splice(j, 0, cell);
    layout(); touched(); select(cell); cell.el.scrollIntoView({ block: "nearest" });
  }
  function setType(cell, type) {
    if (cell.type === type) return;
    const i = cells.indexOf(cell);
    const text = cell.ed.text;
    cells.splice(i, 1); cell.ed.destroy();
    const c = makeCell({ id: cell.id, cell_type: type, source: text, metadata: cell.metadata }, i);
    layout(); touched(); select(c);
  }
  function select(cell) {
    if (selected === cell) return;
    selected?.el.classList.remove("sel", "edit");
    selected = cell;
    cell?.el.classList.add("sel");
  }
  function edit(cell, where) {
    if (!cell) return;
    select(cell);
    cell.el.classList.add("edit");
    cell.el.scrollIntoView({ block: "nearest" });
    setTimeout(() => cell.ed.focus(where), 0);
  }
  function cellMenu(cell, anchor) {
    const isParams = (cell.metadata.tags || []).includes("parameters");
    menu(anchor, [
      { label: "Run cells above", icon: "play", fn: () => runMany(cells.slice(0, cells.indexOf(cell))) },
      { label: "Run this and below", icon: "playall", fn: () => runMany(cells.slice(cells.indexOf(cell))) },
      "-",
      { label: "Clear output", icon: "x", fn: () => { cell.outputs = []; cell.count = null; clearedOutputs.add(cell.id); drawOutputs(cell); drawCount(cell); touched(); } },
      { label: isParams ? "Not the parameters cell" : "Make this the parameters cell", sub: "Jobs can override values set here", icon: "gear", fn: () => {
        const tags = (cell.metadata.tags || []).filter((t) => t !== "parameters");
        if (!isParams) { cells.forEach((c) => { if (c.metadata.tags) c.metadata.tags = c.metadata.tags.filter((t) => t !== "parameters"); }); tags.push("parameters"); }
        cell.metadata = { ...cell.metadata, tags }; touched(); markParams();
      } },
      { label: "Copy cell id", icon: "copy", fn: () => copy(cell.id) },
      ai.enabled !== false ? { label: "Ask AI to write a cell below", icon: "sparkle", fn: () => aiWrite(cells.indexOf(cell) + 1) } : null,
    ].filter(Boolean));
  }
  function markParams() {
    for (const c of cells) {
      const on = (c.metadata.tags || []).includes("parameters");
      c.el.querySelector(".ptag")?.remove();
      if (on) c.timing.before(h("div.timing.ptag", h("span.acc", "parameters"), h("span", "values here can be changed per job")));
    }
  }

  // ---------- running
  const execCell = new Map();   // exec id -> cell
  async function ensureRuntime() {
    if (runtimeId && rt(runtimeId)?.interactive) return true;
    pickRuntimeMenu(rtBtn, true);
    return false;
  }
  async function run(cell, advance) {
    if (cell.type !== "code") {
      cell.el.classList.remove("edit"); renderMd(cell); cell.ed.view.contentDOM.blur();
    } else if (writable) {
      if (!(await ensureRuntime())) return;
      const code = cell.ed.text;
      if (code.trim()) {
        cell.status = "queued"; drawCount(cell);
        try {
          await flush();
          const r = await post(`/notebooks/${nb.id}/exec`, { runtime: runtimeId, code, cell_id: cell.id });
          execCell.set(r.exec.id, cell);
          cell.status = r.exec.status; cell.outputs = []; drawOutputs(cell); drawCount(cell);
          clearedOutputs.delete(cell.id);
          setSession(r.session);
        } catch (e) { cell.status = ""; drawCount(cell); fail(e); }
      }
    }
    if (advance) {
      const i = cells.indexOf(cell);
      const next = cells[i + 1] || (writable ? insert({ cell_type: "code" }, i + 1) : null);
      if (next) edit(next, "start");
    }
  }
  async function runMany(list) {
    if (!(await ensureRuntime())) return;
    for (const c of list) if (c.type === "code" && c.ed.text.trim()) await run(c, false);
  }
  offs.push(live.on("exec", (e) => {
    const x = e.exec;
    if (x.notebook_id !== nb.id) return;
    const cell = cells.find((c) => c.id === x.cell_id) || execCell.get(x.id);
    if (!cell) return;
    cell.status = x.status === "ok" || x.status === "error" || x.status === "aborted" ? "" : x.status;
    if (x.count) cell.count = x.count;
    drawCount(cell);
    if (!cell.status) {
      cell.timing.textContent = "";
      cell.timing.append(h("span", x.status === "error" ? "failed" : x.status === "aborted" ? "stopped" : "done"), x.seconds != null ? h("span", dur(x.seconds) === "0s" ? (x.seconds < 0.001 ? "<1 ms" : `${Math.round(x.seconds * 1000)} ms`) : dur(x.seconds)) : null, h("span", "on " + (rt(runtimeId)?.name || "")));
      markParams();
      if (sideTab === "vars") drawSide();
    }
  }));
  offs.push(live.on("output", (e) => {
    if (e.notebook_id !== nb.id) return;
    const cell = cells.find((c) => c.id === e.cell_id);
    if (!cell) return;
    cell.outputs = e.outputs;
    drawOutputs(cell, Math.max(0, (e.total || 0) - e.outputs.length));
  }));
  offs.push(live.on("session", (e) => {
    const s = e.session;
    if (s.notebook_id !== nb.id || s.mode !== "interactive") return;
    if (s.runtime_id !== runtimeId) return;
    setSession(s.state === "dead" ? null : s);
    if (s.state === "dead") for (const c of cells) if (c.status) { c.status = ""; drawCount(c); }
  }));
  offs.push(live.on("notebook", async (e) => {
    if (e.id !== nb.id) return;
    if (saving) await saving.catch(() => {});      // our own save's event can arrive before its reply
    if (e.rev <= rev) return;
    if (dirty) { conflict = true; setSaved("Changed elsewhere"); toast(`${e.by} changed this notebook${e.via ? " (" + e.via + ")" : ""}.`, { ms: 15000, action: { label: "Load theirs", fn: () => location.reload() } }); return; }
    reloadSources();
  }));
  async function reloadSources() {
    const d = await get(`/notebooks/${nb.id}`);
    rev = d.notebook.rev;
    const keepSel = selected ? cells.indexOf(selected) : -1;
    cells.splice(0).forEach((c) => c.ed.destroy());
    d.doc.cells.forEach((c) => makeCell(c));
    for (const [cid, x] of Object.entries(d.live || {})) { const c = cells.find((y) => y.id === cid); if (c) { c.status = x.status; c.outputs = x.outputs || c.outputs; drawOutputs(c); drawCount(c); } }
    layout(); markParams();
    if (keepSel >= 0) select(cells[Math.min(keepSel, cells.length - 1)]);
    toast("Updated with changes from elsewhere");
  }

  // ---------- session + runtime
  const kernelEl = h("span.status.kernel");
  function setSession(s) {
    session = s;
    const st = s ? s.state : "no kernel";
    kernelEl.title = "Kernel: " + st;
    kernelEl.replaceChildren(h("span.dot." + (s ? s.state : "ended")), st === "idle" ? "idle" : st === "busy" ? "busy" : st === "starting" ? "starting…" : "no kernel");
  }
  async function sessionOp(op) {
    if (!runtimeId) return;
    try {
      const r = await post(`/notebooks/${nb.id}/session`, { runtime: runtimeId, op });
      setSession(r.session);
      if (op === "restart" || op === "stop") for (const c of cells) if (c.status) { c.status = ""; drawCount(c); }
      toast(op === "interrupt" ? "Interrupted" : op === "restart" ? "Kernel restarting" : op === "stop" ? "Kernel stopped" : "Kernel starting");
    } catch (e) { fail(e); }
  }
  const rtBtn = h("button.rtpick", { onclick: () => pickRuntimeMenu(rtBtn) });
  function drawRt() {
    const r = rt(runtimeId);
    rtBtn.replaceChildren(r ? h("span.dot." + r.state) : h("span.dot"), h("span.k", "Runtime"), h("span.ellipsis", r ? r.name : "Choose…"), icon("down", "icon"));
  }
  function pickRuntimeMenu(anchor, forRun = false) {
    const list = state.runtimes.filter((r) => r.enabled !== false);
    const inter = list.filter((r) => r.interactive);
    menu(anchor, [
      { label: forRun ? "Pick a runtime to run this cell" : "Run cells on", heading: true },
      ...inter.map((r) => ({ label: r.name, sub: [r.state, r.info?.gpus?.[0]?.name].filter(Boolean).join(" · "), icon: h("span.dot." + r.state), fn: () => setRuntime(r.id) })),
      inter.length ? null : { label: "No interactive runtimes yet", disabled: true, fn: () => {} },
      "-",
      { label: "Run the whole notebook as a job…", sub: "Any runtime, Kaggle too; results saved as a run", icon: "bolt", fn: () => runAsJob() },
      { label: "Manage runtimes", icon: "chip", fn: () => { location.hash = "#/runtimes"; } },
    ].filter(Boolean));
  }
  async function setRuntime(id) {
    if (id === runtimeId) return;
    runtimeId = id; drawRt();
    setSession(null);
    if (writable) patch(`/notebooks/${nb.id}`, { runtime_id: id }).catch(() => {});
    const d = await get(`/notebooks/${nb.id}`).catch(() => null);
    const s = d?.sessions.find((x) => x.runtime_id === id);
    if (s) setSession(s);
    drawSide();
  }
  function pickRuntime() {
    const inter = state.runtimes.filter((r) => r.interactive && r.enabled !== false);
    return (inter.find((r) => r.state === "ready") || inter.find((r) => r.kind === "machine") || inter[0])?.id || null;
  }
  offs.push(onChange((w) => { if (w === "runtimes") drawRt(); if (w === "stats" && sideTab === "runtime") drawSide(); }));

  // ---------- top bar
  function drawBar() {
    const title = h("input.nbtitle", { value: nb.name, size: Math.max(8, nb.name.length + 1), "aria-label": "Notebook name", readOnly: !writable,
      onchange: async (e) => { const v = e.target.value.trim(); if (!v || v === nb.name) return; try { const r = await patch(`/notebooks/${nb.id}`, { name: v }); nb.name = r.notebook.name; loadProjects(); } catch (x) { fail(x); e.target.value = nb.name; } },
      onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); } });
    clear(bar).append(
      h("a.faint.crumb", { href: "#/project/" + nb.project.slug, style: { textDecoration: "none", fontSize: "13px" } }, nb.project.name + " /"), title, savedEl,
      writable ? ibtn("playall", "Run all cells", () => runMany(cells)) : null,
      writable ? ibtn("stop", "Interrupt (I, I)", () => sessionOp("interrupt")) : null,
      writable ? ibtn("restart", "Restart kernel", async () => { if (await confirmBox("Restart the kernel?", "Variables in memory are lost; outputs stay.", "Restart")) sessionOp("restart"); }) : null,
      h("span.sep"), kernelEl, rtBtn,
      writable ? btn("Run as job", () => runAsJob(), "primary", "bolt") : null,
      ibtn("more", "More", (e) => menu(e.currentTarget, [
        writable && ai.enabled !== false ? { label: "Ask AI to write a cell", icon: "sparkle", fn: () => aiWrite(selected ? cells.indexOf(selected) + 1 : cells.length) } : null,
        { label: "Download .ipynb", icon: "download", fn: () => { location.href = `/api/v1/notebooks/${nb.id}/download`; } },
        { label: "History (checkpoints)", icon: "history", fn: () => { sideTab = "history"; showSide(true); } },
        { label: "Runs of this notebook", icon: "runs", fn: () => { location.hash = `#/runs?notebook=${nb.id}`; } },
        writable ? { label: "Clear all outputs", icon: "x", fn: () => { for (const c of cells) if (c.type === "code") { c.outputs = []; c.count = null; clearedOutputs.add(c.id); drawOutputs(c); drawCount(c); } touched(); } } : null,
        writable ? { label: "Stop the kernel", icon: "stop", fn: () => sessionOp("stop") } : null,
        "-",
        writable ? { label: "Move to trash", icon: "trash", fn: async () => {
          if (!(await confirmBox("Move this notebook to the trash?", "Its runs and models stay.", "Move to trash"))) return;
          await del(`/notebooks/${nb.id}`); await loadProjects(); location.hash = "#/project/" + nb.project.slug;
          toast("Moved to the trash", { action: { label: "Undo", fn: async () => { await post(`/notebooks/${nb.id}/restore`); loadProjects(); location.hash = "#/nb/" + nb.id; } } });
        } } : null,
      ].filter(Boolean))),
      ibtn("side", "Inspector", () => showSide(!lay.classList.contains("with-side"))));
    drawRt();
  }

  // ---------- inspector (right column)
  let sideTab = localStorage.getItem("sl.sidetab") || "vars";
  function showSide(on) {
    lay.classList.toggle("with-side", on);
    localStorage.setItem("sl.side", on ? "1" : "0");
    if (on) drawSide();
  }
  let sideSeq = 0;
  async function drawSide() {
    if (!lay.classList.contains("with-side")) return;
    localStorage.setItem("sl.sidetab", sideTab);
    const seq = ++sideSeq;
    const tabs = h("div.tabs", [["vars", "Variables"], ["runtime", "Runtime"], ["runs", "Runs"], ["history", "History"]].map(([k, l]) =>
      h("button" + (sideTab === k ? ".on" : ""), { onclick: () => { sideTab = k; drawSide(); } }, l)));
    const body = h("div");
    try {
      if (sideTab === "vars") {
        if (!session) body.append(h("section.muted", "Run a cell to start a kernel; its variables show up here."));
        else {
          const r = await get(`/notebooks/${nb.id}/vars?runtime=${runtimeId}`);
          if (seq !== sideSeq) return;
          if (!r.vars?.length) body.append(h("section.muted", r.timeout ? "The kernel is busy; variables show when it's idle." : "No variables yet."));
          else body.append(h("section", r.vars.map((v) => h("div.var", h("span.n", v.name),
            h("span.t", [v.type, v.shape, v.dtype, v.device].filter(Boolean).join(" · ")), h("span.v", { title: v.value }, v.value)))));
        }
      } else if (sideTab === "runtime") {
        const r = rt(runtimeId);
        if (!r) body.append(h("section.muted", "No runtime chosen."));
        else {
          const s = r.stats || {}, i = r.info || {};
          body.append(h("section", h("h4", r.name), h("dl.kv",
            h("dt", "state"), h("dd", r.state), h("dt", "host"), h("dd", i.hostname || "–"), h("dt", "python"), h("dd", i.python || "–"),
            h("dt", "gpu"), h("dd", (i.gpus || []).map((g) => g.name).join(", ") || "none"), h("dt", "cuda"), h("dd", i.cuda || "–"))));
          const meters = h("section", h("h4", "Live"));
          if (s.gpu_util != null) meters.append(meter("GPU", Math.round(s.gpu_util) + "%", s.gpu_util, true));
          if (s.gpu_mem_total) meters.append(meter("GPU memory", `${(s.gpu_mem_used / 1024).toFixed(1)} / ${Math.round(s.gpu_mem_total / 1024)} GB`, 100 * s.gpu_mem_used / s.gpu_mem_total));
          if (s.cpu != null) meters.append(meter("CPU", Math.round(s.cpu) + "%", s.cpu));
          if (s.ram_total) meters.append(meter("RAM", `${(+s.ram_used).toFixed(1)} / ${Math.round(s.ram_total)} GB`, 100 * s.ram_used / s.ram_total));
          if (meters.childElementCount === 1) meters.append(h("div.muted", r.online ? "Waiting for numbers…" : "Offline"));
          body.append(meters);
        }
      } else if (sideTab === "runs") {
        const r = await get(`/runs?notebook=${nb.id}&limit=20`);
        if (seq !== sideSeq) return;
        body.append(h("section", r.runs.length ? r.runs.map((x) => runRow(x)) : h("div.muted", "No runs yet.")));
      } else if (sideTab === "history") {
        const r = await get(`/notebooks/${nb.id}/checkpoints`);
        if (seq !== sideSeq) return;
        body.append(h("section", r.checkpoints.length ? r.checkpoints.map((c) => h("div.var",
          h("span.n", "rev " + c.rev), h("span.t", ago(c.at || c.created_at)),
          h("span.v", { style: { whiteSpace: "normal" } }, c.rev === rev ? h("span.ok", "current") : writable ? h("a", { href: "#", onclick: async (e) => {
            e.preventDefault();
            if (!(await confirmBox(`Go back to revision ${c.rev}?`, "The current version stays in the history.", "Restore"))) return;
            await flush(); await post(`/notebooks/${nb.id}/checkpoints/${c.rev}/restore`); await reloadSources(); drawSide();
          } }, "Restore this version") : null))) : h("div.muted", "No history yet.")));
      }
    } catch (e) { body.append(h("section.bad", e.message)); }
    if (seq === sideSeq) clear(side).append(tabs, body);
  }

  // ---------- AI
  async function explain(cell, box, err) {
    const out = h("div.ai-box", h("span.muted", `Asking ${ai.model || "the local model"}…`));
    box.append(out);
    try {
      const r = await post("/ai/explain", { code: cell.ed.text, error: err, context: cells.slice(0, cells.indexOf(cell)).filter((c) => c.type === "code").slice(-4).map((c) => c.ed.text) });
      out.replaceChildren(h("div.md", { html: markdown(r.explanation || "") }));
      if (r.fix && writable) out.append(h("div.fix", h("pre", r.fix), btn("Use this fix", () => { cell.ed.text = r.fix; touched(); edit(cell); }, "sm", "check")));
    } catch (e) { out.replaceChildren(h("span.bad", e.message)); }
  }
  async function aiWrite(at) {
    const ask = await promptBox("Write a cell with AI", `What should the code do? (${ai.model || "local model"})`, "", "Write");
    if (!ask) return;
    const c = insert({ cell_type: "code", source: "# writing…" }, at);
    try {
      const r = await post("/ai/write", { ask, context: cells.filter((x) => x.type === "code" && x !== c).slice(-6).map((x) => x.ed.text) });
      c.ed.text = r.code || ""; touched(); edit(c);
    } catch (e) { c.ed.text = "# " + e.message; fail(e); }
  }

  // ---------- run as job
  function runAsJob() {
    const pcell = cells.find((c) => (c.metadata.tags || []).includes("parameters"));
    const params = pcell ? parseParams(pcell.ed.text) : [];
    const all = state.runtimes.filter((r) => r.enabled !== false);
    if (!all.length) { toast("Add a runtime first", { action: { label: "Runtimes", fn: () => { location.hash = "#/runtimes"; } } }); return; }
    const sel = h("select.text", all.map((r) => h("option", { value: r.id, selected: r.id === runtimeId }, `${r.name} · ${r.kind} · ${r.state}`)));
    const title = h("input.text", { placeholder: nb.name });
    const accel = h("select.text", state.accelerators.map((a) => h("option", { value: a }, { cpu: "CPU only", "gpu-t4": "GPU (T4 ×2)", "tpu-v5e": "TPU v5e-8" }[a] || a)));
    const internet = h("input", { type: "checkbox", checked: true });
    const kag = h("div", h("label.field", h("span", "Kaggle accelerator"), accel),
      h("div.hint", { style: { margin: "-6px 0 10px" } }, "GPU and TPU time comes out of your Kaggle weekly quota."),
      h("label.row", { style: { marginBottom: "12px" } }, internet, "Internet on (pip install, downloads)"));
    const cont = h("input", { type: "checkbox" });
    const inputs = params.map((p) => ({ p, el: h("input.text.mono", { value: p.raw }) }));
    const isColabApi = () => { const r = rt(+sel.value); return r?.kind === "colab" && r?.config?.mode === "api"; };
    const caccel = h("select.text", (state.colabAccelerators.length ? state.colabAccelerators : Object.keys(COLAB_ACCS)).map((a) => h("option", { value: a }, COLAB_ACCS[a] || a)));
    const col = h("div", h("label.field", h("span", "Colab accelerator"), caccel),
      h("div.hint", { style: { margin: "-6px 0 10px" } }, "A fresh Colab machine starts for this job and is released when it ends. Free accounts get CPU and T4."));
    const showKag = () => {
      kag.classList.toggle("hidden", rt(+sel.value)?.kind !== "kaggle");
      col.classList.toggle("hidden", !isColabApi());
      if (isColabApi()) caccel.value = rt(+sel.value)?.config?.accelerator || "gpu-t4";
    };
    sel.onchange = showKag; showKag();
    modal({ title: "Run the notebook as a job", wide: true, body: [
      h("p.muted", { style: { marginTop: 0 } }, "Runs every cell top to bottom in a fresh kernel. Outputs, metrics, files and models are saved as a numbered run on the server."),
      h("label.field", h("span", "Runtime"), sel), kag, col,
      inputs.length ? h("div", h("div.hint", { style: { marginBottom: "6px" } }, "Parameters (from the parameters cell; Python values)"),
        h("div", { style: { display: "grid", gridTemplateColumns: "auto 1fr", gap: "6px 12px", alignItems: "center", marginBottom: "12px" } },
          inputs.map((x) => [h("span.mono", x.p.name), x.el]))) : h("div.hint", { style: { marginBottom: "12px" } }, "Tip: tag a cell as the parameters cell (cell menu) to change its values per job."),
      h("label.field", h("span", "Title (optional)"), title),
      h("label.row", cont, "Keep going after a failing cell"),
    ], actions: [{ label: "Cancel" }, { label: "Start", cls: "primary", fn: async () => {
      await flush();
      const p = {};
      for (const x of inputs) if (x.el.value.trim() !== x.p.raw) p[x.p.name] = pyValue(x.el.value.trim());
      const options = { continue_on_error: cont.checked };
      if (rt(+sel.value)?.kind === "kaggle") Object.assign(options, { accelerator: accel.value, internet: internet.checked });
      if (isColabApi()) options.accelerator = caccel.value;
      const r = await post(`/notebooks/${nb.id}/runs`, { runtime: +sel.value, params: p, options, title: title.value.trim() });
      location.hash = "#/run/" + r.run.id;
    } }] });
  }

  // ---------- keyboard (command mode: a cell selected, no editor focused)
  let lastKey = "", lastAt = 0;
  const onKey = (e) => {
    if (document.querySelector(".scrim,.menu") || !selected || e.target.closest?.(".cm-editor,input,textarea,select")) return;
    if (e.metaKey || e.ctrlKey) {
      if (e.key === "s") { e.preventDefault(); save(); }
      if (e.key === "Enter") { e.preventDefault(); run(selected, false); }
      return;
    }
    const i = cells.indexOf(selected);
    const dbl = (k) => { const d = lastKey === k && Date.now() - lastAt < 500; lastKey = k; lastAt = Date.now(); return d; };
    switch (e.key) {
      case "Enter": e.preventDefault(); if (e.shiftKey) run(selected, true); else if (writable) edit(selected); break;
      case "ArrowUp": case "k": e.preventDefault(); if (cells[i - 1]) { select(cells[i - 1]); selected.el.scrollIntoView({ block: "nearest" }); } break;
      case "ArrowDown": case "j": e.preventDefault(); if (cells[i + 1]) { select(cells[i + 1]); selected.el.scrollIntoView({ block: "nearest" }); } break;
      case "a": if (writable) edit(insert({ cell_type: "code" }, i)); break;
      case "b": if (writable) edit(insert({ cell_type: "code" }, i + 1)); break;
      case "m": if (writable) setType(selected, "markdown"); break;
      case "y": if (writable) setType(selected, "code"); break;
      case "d": if (writable && dbl("d")) remove(selected); break;
      case "i": if (writable && dbl("i")) sessionOp("interrupt"); break;
      case "0": if (writable && dbl("0") && confirm("Restart the kernel?")) sessionOp("restart"); break;
    }
  };
  document.addEventListener("keydown", onKey);
  offs.push(() => document.removeEventListener("keydown", onKey));
  const beforeUnload = (e) => { if (dirty || saving) { save(); e.preventDefault(); } };
  window.addEventListener("beforeunload", beforeUnload);
  offs.push(() => window.removeEventListener("beforeunload", beforeUnload));

  // ---------- go
  data.doc.cells.forEach((c) => makeCell(c));
  for (const [cid, x] of Object.entries(data.live || {})) {
    const c = cells.find((y) => y.id === cid);
    if (c) { c.status = x.status; c.outputs = x.outputs || c.outputs; execCell.set(x.id, c); drawOutputs(c); drawCount(c); }
  }
  layout(); markParams(); drawBar(); setSession(session); drawSide();
  if (cells[0]) select(cells[0]);
  if (!runtimeId && writable && !state.runtimes.length) toast("Add a runtime to run cells", { ms: 8000, action: { label: "Add one", fn: () => { location.hash = "#/runtimes"; } } });
  return () => { if (dirty) save(); offs.forEach((f) => f()); cells.forEach((c) => c.ed.destroy()); };
}

// "lr = 0.01  # comment" lines of a parameters cell
function parseParams(src) {
  const out = [];
  for (const line of src.split("\n")) {
    const m = line.match(/^([A-Za-z_]\w*)\s*(?::\s*[\w\[\], .]+)?=\s*(.+?)\s*(#.*)?$/);
    if (m) out.push({ name: m[1], raw: m[2] });
  }
  return out;
}
function pyValue(s) {
  if (s === "True") return true;
  if (s === "False") return false;
  if (s === "None") return null;
  try { return JSON.parse(s.replace(/^'(.*)'$/, '"$1"')); } catch { return s.replace(/^["'](.*)["']$/, "$1"); }
}
