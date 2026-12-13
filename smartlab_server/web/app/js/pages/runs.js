// Runs: the list, one run (charts, cells, files, log, notes) and side-by-side comparison.
import { get, post, patch, del, live, api } from "../api.js";
import { h, icon, btn, ibtn, clear, toast, fail, menu, confirmBox, promptBox, ago, dur, bytes, num, statusEl, kindIcon, debounce, copy, markdown } from "../ui.js";
import { state, canWrite } from "../state.js";
import { lineChart, SERIES } from "../charts.js";
import { renderOutputs } from "../outputs.js";
import { codeBlock } from "../editor.js";

const ACTIVE = ["queued", "starting", "running"];
const title = (r) => r.title || r.notebook?.name || (r.mode === "interactive" ? "Interactive session" : "Run");
const runDur = (r) => r.duration_s != null ? dur(r.duration_s) : r.started_at && ACTIVE.includes(r.status) ? dur((Date.now() - Date.parse(r.started_at)) / 1000) : "";
const enc = (p) => p.split("/").map(encodeURIComponent).join("/");
const fileUrl = (rid, p) => `/api/v1/runs/${rid}/files/${enc(p)}`;

export function runRow(r) {
  return h("a.nbrow", { href: "#/run/" + r.id, style: { padding: "7px 4px" } }, h("span.dot." + r.status),
    h("span.grow.ellipsis", `#${r.number} ${title(r)}`), h("span.faint", { style: { fontSize: "12px" } }, ago(r.created_at)));
}

function summaryText(r, n = 2) {
  return Object.entries(r.summary || {}).slice(0, n).map(([k, v]) => `${k} ${num(v)}`).join(" · ");
}

export function runsTable(runs, { compact = false, selectable = null } = {}) {
  const t = h("table.tbl", h("thead", h("tr",
    selectable ? h("th", "") : null, h("th", "#"), h("th", "Run"), h("th", "Status"), compact ? null : h("th", "Runtime"),
    h("th", "Results"), h("th.num", "Time"), h("th.num", "Started"))));
  const tb = h("tbody");
  for (const r of runs) {
    const tr = h("tr.click", { onclick: (e) => { if (!e.target.closest("input,button")) location.hash = "#/run/" + r.id; } },
      selectable ? h("td", { style: { width: "28px" } }, h("input", { type: "checkbox", checked: selectable.has(r.id), "aria-label": "Select run " + r.number,
        onchange: (e) => { e.target.checked ? selectable.add(r.id) : selectable.delete(r.id); selectable.changed?.(); } })) : null,
      h("td.mono.faint", r.number),
      h("td", h("div.ellipsis", { style: { maxWidth: compact ? "260px" : "340px" } }, r.starred ? h("span.acc", "★ ") : null, title(r)),
        h("div.faint", { style: { fontSize: "12px" } }, [r.project?.name, r.mode === "interactive" ? "interactive" : r.notebook ? `rev ${r.notebook.rev}` : ""].filter(Boolean).join(" · "))),
      h("td", statusEl(r.status)),
      compact ? null : h("td", h("span.row", icon(kindIcon(r.runtime?.kind), "icon faint"), h("span.ellipsis", r.runtime?.name || ""))),
      h("td.mono", { style: { fontSize: "12px", color: "var(--text-2)" } }, summaryText(r)),
      h("td.num", runDur(r)), h("td.num.faint", ago(r.created_at)));
    tb.append(tr);
  }
  t.append(tb);
  return h("div.scroll", t);
}

// ------------------------------------------------------------------ list
export async function list(main, q) {
  const page = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, page));
  const f = { status: q.get("status") || "", runtime: q.get("runtime") || "", q: q.get("q") || "", notebook: q.get("notebook") || "", project: q.get("project") || "", starred: q.get("starred") === "1" };
  const sel = new Set();
  const cmp = btn("Compare", () => { location.hash = "#/compare?runs=" + [...sel].join(","); }, "primary", "compare");
  sel.changed = () => { cmp.disabled = sel.size < 2; cmp.lastChild.textContent = sel.size >= 2 ? `Compare ${sel.size}` : "Compare"; };
  sel.changed();
  const seg = h("div.seg", [["", "All"], ["active", "Running"], ["succeeded", "Succeeded"], ["failed", "Failed"]].map(([v, l]) =>
    h("button" + (f.status === v ? ".on" : ""), { onclick: () => { f.status = v; seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.textContent === l)); load(); } }, l)));
  const rsel = h("select.text", { style: { width: "auto" }, onchange: (e) => { f.runtime = e.target.value; load(); } },
    h("option", { value: "" }, "Every runtime"), state.runtimes.map((r) => h("option", { value: r.id, selected: String(r.id) === f.runtime }, r.name)));
  const search = h("input.text", { placeholder: "Search titles, notes, tags", value: f.q, style: { maxWidth: "260px" }, oninput: debounce((e) => { f.q = e.target.value.trim(); load(); }, 300) });
  const star = h("button.chip" + (f.starred ? ".on" : ""), { onclick: () => { f.starred = !f.starred; star.classList.toggle("on", f.starred); load(); } }, icon("star", "icon"), "Starred");
  const nbName = f.notebook ? state.notebooks.find((n) => String(n.id) === f.notebook)?.name : "";
  page.append(h("div.page-head", h("div.grow", h("h1", "Runs"), h("div.muted", nbName ? `Runs of ${nbName}` : "Every job and session, from every runtime.")), cmp),
    h("div.row", { style: { marginBottom: "14px", flexWrap: "wrap" } }, seg, rsel, search, star,
      nbName ? h("button.chip.on", { onclick: () => { f.notebook = ""; location.hash = "#/runs"; } }, nbName, icon("x", "icon")) : null));
  const holder = h("div.panel");
  page.append(holder, h("div.hint", { style: { marginTop: "10px" } }, "Tick two or more runs to compare their metrics and parameters."));
  let seq = 0;
  async function load() {
    const my = ++seq;
    const p = new URLSearchParams({ limit: "200" });
    for (const k of ["status", "runtime", "q", "notebook", "project"]) if (f[k]) p.set(k, f[k]);
    if (f.starred) p.set("starred", "true");
    const r = await get("/runs?" + p);
    if (my !== seq) return;
    clear(holder).append(r.runs.length ? runsTable(r.runs, { selectable: sel }) : h("div.empty", h("b", "No runs match"), "Run a notebook as a job, or run cells in a notebook."));
  }
  await load();
  const re = debounce(load, 700);
  const offs = [live.on("run", re), live.on("run_deleted", re)];
  const tick = setInterval(re, 30000);
  return () => { offs.forEach((x) => x()); clearInterval(tick); };
}

// ------------------------------------------------------------------ one run
export async function detail(main, id, q) {
  let run = (await get(`/runs/${id}`)).run;
  const page = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, page));
  let tab = q.get("tab") || (run.metric_keys?.length ? "results" : "cells");
  const head = h("div"), tabs = h("div.tabbar"), body = h("div");
  page.append(head, tabs, body);
  const offs = [];

  function drawHead() {
    const r = run;
    const active = ACTIVE.includes(r.status);
    const pr = r.progress || {};
    const starB = ibtn(r.starred ? "starfill" : "star", r.starred ? "Unstar" : "Star", async () => { run = (await patch(`/runs/${r.id}`, { starred: !r.starred })).run; drawHead(); });
    starB.style.color = r.starred ? "var(--accent)" : "";
    clear(head).append(
      h("div.runhead",
        h("div.grow",
          h("div.row", h("span.n", "#" + r.number), h("span.t", title(r)), canWrite() ? starB : null),
          h("div.facts",
            statusEl(r.status),
            h("span", h("b", r.runtime?.name || "?"), " ", h("span.faint", r.runtime?.kind || "")),
            r.notebook ? h("span", "notebook ", h("a", { href: "#/nb/" + r.notebook.id }, r.notebook.name), h("span.faint", ` rev ${r.notebook.rev}`)) : null,
            h("span", r.mode === "batch" ? "job" : "interactive"),
            r.started_at ? h("span", "started ", h("b", ago(r.started_at))) : h("span", "queued ", h("b", ago(r.created_at))),
            runDur(r) ? h("span", "took ", h("b.num", runDur(r))) : null,
            r.created_by ? h("span.faint", "by " + r.created_by) : null,
            r.external?.url ? h("a", { href: r.external.url, target: "_blank", rel: "noopener" }, "open on Kaggle") : null)),
        h("div.row",
          canWrite() && active ? btn("Cancel", async () => { try { run = (await post(`/runs/${r.id}/cancel`)).run; drawHead(); } catch (e) { fail(e); } }, "danger", "stop") : null,
          canWrite() && r.notebook && r.mode === "batch" && !active ? btn("Run again", () => rerun(), "", "restart") : null,
          ibtn("more", "More", (e) => menu(e.currentTarget, [
            { label: "Rename", icon: "text", fn: async () => { const v = await promptBox("Rename run", "Title", r.title || ""); if (v !== null) { run = (await patch(`/runs/${r.id}`, { title: v })).run; drawHead(); } } },
            { label: "Copy folder path", sub: r.folder, icon: "copy", fn: () => copy(r.folder) },
            { label: "Compare with…", icon: "compare", fn: () => { location.hash = "#/runs" + (r.notebook ? "?notebook=" + r.notebook.id : ""); } },
            canWrite() && !active ? { label: "Delete run", icon: "trash", fn: async () => {
              if (!(await confirmBox(`Delete run #${r.number}?`, "Its files and metrics move to the trash for 30 days. Models it registered stay.", "Delete"))) return;
              await del(`/runs/${r.id}`); location.hash = "#/runs"; toast("Run deleted");
            } } : null,
          ].filter(Boolean))))),
      active && pr.cells ? h("div", h("div.progress", h("div", { style: { width: `${100 * (pr.cell || 0) / pr.cells}%` } })), h("div.hint", `cell ${pr.cell || 0} of ${pr.cells}`)) : null,
      r.error ? h("div.errbox", r.error) : null,
      Object.keys(r.params || {}).length ? h("div.row", { style: { flexWrap: "wrap", gap: "6px", margin: "10px 0 0" } }, h("span.faint", { style: { fontSize: "12.5px" } }, "params"),
        Object.entries(r.params).map(([k, v]) => h("span.chip.mono", `${k}=${JSON.stringify(v)}`))) : null,
    );
    const counts = { results: (r.metric_keys || []).length, files: (r.artifacts || []).length, models: (r.models || []).length };
    clear(tabs).append(...[["results", "Results"], ["cells", "Cells"], ["files", "Files"], ["log", "Log"], ["notes", "Notes"]].map(([k, l]) =>
      h("button" + (tab === k ? ".on" : ""), { onclick: () => { tab = k; drawHead(); drawBody(); } }, l, counts[k] ? h("span.c", counts[k]) : null)));
  }
  async function rerun() {
    try { const r = await post(`/runs/${run.id}/rerun`, {}); location.hash = "#/run/" + r.run.id; } catch (e) { fail(e); }
  }

  let bodySeq = 0;
  async function drawBody() {
    const my = ++bodySeq;
    const el = h("div");
    try {
      if (tab === "results") await resultsTab(el);
      else if (tab === "cells") await cellsTab(el);
      else if (tab === "files") filesTab(el);
      else if (tab === "log") await logTab(el);
      else notesTab(el);
    } catch (e) { el.append(h("div.errbox", e.message)); }
    if (my === bodySeq) clear(body).append(el);
  }

  async function resultsTab(el) {
    const r = run;
    const sum = Object.entries(r.summary || {});
    if (sum.length) el.append(h("div.stats", { style: { marginBottom: "16px" } }, sum.slice(0, 8).map(([k, v]) => h("div.card.stat", h("div.v", { style: { fontSize: "19px" } }, num(v)), h("div.l", k)))));
    if (r.metric_keys?.length) {
      const m = (await get(`/runs/${r.id}/metrics`)).metrics;
      el.append(h("div.charts", Object.entries(m).map(([k, pts]) => h("div.card",
        h("div.chart-title", h("b", k), h("span", num(pts[pts.length - 1]?.[1]))),
        lineChart([{ name: k, points: pts }], { height: 150 })))));
    } else el.append(h("div.panel.empty", h("b", "No metrics yet"), "Log them from the notebook: ", h("code.mono", "import smartlab as lab; lab.log(loss=0.3, step=epoch)")));
    if (r.models?.length) el.append(h("h2", "Models from this run"), h("div.panel", { style: { padding: "4px 12px" } }, r.models.map((x) =>
      h("a.nbrow", { href: "#/model/" + encodeURIComponent(x.name), style: { padding: "8px 4px" } }, icon("model"), h("span.grow", x.name), h("span.mono.faint", "v" + x.version)))));
    const lp = Object.entries(r.logged_params || {});
    if (lp.length) el.append(h("h2", "Logged parameters"), h("div.panel", h("table.tbl", h("tbody", lp.map(([k, v]) => h("tr", h("td.mono", k), h("td.mono", typeof v === "object" ? JSON.stringify(v) : String(v))))))));
  }

  async function cellsTab(el) {
    if (run.mode === "interactive") {
      const xs = (await get(`/runs/${run.id}/execs`)).execs;
      if (!xs.length) { el.append(h("div.panel.empty", "Nothing ran yet.")); return; }
      const j = h("div.journal.cells", { style: { padding: 0, maxWidth: "none" } });
      for (const x of xs) j.append(journalCell(x.count ? `[${x.count}]` : "", x.code, x.outputs, x.status, x.seconds, x.started_at));
      el.append(j);
    } else {
      const d = (await get(`/runs/${run.id}/notebook`)).doc;
      const j = h("div.journal.cells", { style: { padding: 0, maxWidth: "none" } });
      for (const c of d.cells) {
        if (c.cell_type === "markdown") { j.append(h("div.cell", h("div.gut"), h("div.body.md", { html: markdown(c.source), style: { padding: "2px 14px" } }))); }
        else if (c.cell_type === "code") j.append(journalCell(c.execution_count ? `[${c.execution_count}]` : "", c.source, c.outputs, "", null, null, (c.metadata?.tags || []).includes("injected-parameters")));
      }
      el.append(j);
    }
  }
  function journalCell(cnt, code, outputs, status, seconds, at, injected) {
    const src = h("div.src");
    codeBlock(src, code);
    return h("div.cell", h("div.gut", h("span.cnt", cnt)), h("div.body",
      injected ? h("div.timing", h("span.acc", "parameters for this run")) : null,
      src, h("div.outs", renderOutputs(outputs)),
      status || seconds != null ? h("div.timing", status === "error" ? h("span.bad", "failed") : status === "aborted" ? h("span", "stopped") : null, seconds != null ? h("span", dur(seconds)) : null, at ? h("span", ago(at)) : null) : null));
  }

  function filesTab(el) {
    const files = (run.artifacts || []).slice().sort((a, b) => a.path.localeCompare(b.path));
    if (!files.length) { el.append(h("div.panel.empty", h("b", "No files yet"), "Anything a notebook writes to ", h("code.mono", "lab.path(\"name\")"), " or $SMARTLAB_OUT is saved here.")); return; }
    const prev = h("div.previewer");
    const tbl = h("table.tbl", h("thead", h("tr", h("th", "File"), h("th", "Type"), h("th.num", "Size"), h("th", ""))), h("tbody", files.map((f) =>
      h("tr.click", { onclick: (e) => { if (!e.target.closest("a")) preview(f, prev); } },
        h("td.mono", h("span.row", icon(/^image\//.test(f.mime) ? "img" : "file", "icon faint"), f.path)), h("td.faint", f.mime || ""), h("td.num", bytes(f.size)),
        h("td", { style: { textAlign: "right" } }, h("a.iconbtn", { href: fileUrl(run.id, f.path) + "?download=1", title: "Download" }, icon("download")))))));
    el.append(h("div.panel", tbl), prev);
    const first = files.find((f) => /^image\//.test(f.mime)) || files.find((f) => /json|csv|text/.test(f.mime || ""));
    if (first) preview(first, prev);
  }
  async function preview(f, box) {
    clear(box).append(h("div.row", { style: { marginBottom: "6px" } }, h("b.mono", f.path), h("span.faint", bytes(f.size))));
    if (/^image\//.test(f.mime)) box.append(h("img", { src: fileUrl(run.id, f.path), alt: f.path }));
    else if (/json|csv|text|xml|yaml|x-python|markdown/.test(f.mime || "") || /\.(txt|log|csv|json|md|py|yaml|yml|tsv)$/i.test(f.path)) {
      if (f.size > 2e6) { box.append(h("div.muted", "Too big to preview; download it.")); return; }
      const t = await api(`/runs/${run.id}/files/${enc(f.path)}`, { raw: true }).then((r) => r.text());
      if (/\.csv$/i.test(f.path)) box.append(csvTable(t)); else box.append(h("pre", t.length > 200000 ? t.slice(0, 200000) + "\n…" : t));
    } else box.append(h("div.muted", "No preview for this type."));
  }
  async function logTab(el) {
    const t = await api(`/runs/${run.id}/log`, { raw: true }).then((r) => r.text());
    el.append(h("div.previewer", h("pre", t || "(empty)")));
  }
  function notesTab(el) {
    const ta = h("textarea.text", { rows: 10, placeholder: "What did you try, what did you learn? Markdown is fine.", value: run.notes || "", readOnly: !canWrite() });
    const tags = h("input.text", { value: (run.tags || []).join(", "), placeholder: "baseline, augment, …", readOnly: !canWrite() });
    el.append(h("label.field", h("span", "Notes"), ta), h("label.field", h("span", "Tags (comma separated)"), tags),
      canWrite() ? btn("Save notes", async () => {
        run = (await patch(`/runs/${run.id}`, { notes: ta.value, tags: tags.value.split(",").map((s) => s.trim()).filter(Boolean) })).run;
        toast("Saved"); drawHead();
      }, "primary") : null);
  }

  drawHead(); await drawBody();
  const refreshRun = debounce(async () => { run = (await get(`/runs/${id}`)).run; drawHead(); if (tab === "files" || tab === "results") drawBody(); }, 500);
  const refreshBody = debounce(() => { if (tab !== "notes") drawBody(); }, 1500);
  offs.push(live.on("run", (e) => { if (e.run?.id === id) { const was = run.status; run = { ...run, ...e.run }; drawHead(); if (was !== run.status) refreshRun(); } }));
  offs.push(live.on("metrics", (e) => { if (e.run === id) refreshRun(); }));
  offs.push(live.on("artifact", (e) => { if (e.run === id) refreshRun(); }));
  offs.push(live.on("output", (e) => { if (e.run === id && tab === "cells") refreshBody(); }));
  offs.push(live.on("execs", (e) => { if (e.run === id && tab === "cells") refreshBody(); }));
  offs.push(live.on("run_deleted", (e) => { if (e.id === id) location.hash = "#/runs"; }));
  const tick = setInterval(() => { if (ACTIVE.includes(run.status)) drawHead(); }, 5000);
  return () => { offs.forEach((x) => x()); clearInterval(tick); };
}

function csvTable(text) {
  const rows = text.trim().split(/\r?\n/).slice(0, 501).map((l) => l.split(","));
  const [hd, ...rest] = rows;
  return h("div.panel.scroll", { style: { maxHeight: "520px" } }, h("table.tbl", h("thead", h("tr", hd.map((c) => h("th", c)))),
    h("tbody", rest.map((r) => h("tr", r.map((c) => h("td" + (isFinite(+c) && c !== "" ? ".num" : ""), c)))))));
}

// ------------------------------------------------------------------ compare
export async function compare(main, q) {
  const ids = (q.get("runs") || "").split(",").map((x) => +x).filter(Boolean);
  const page = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, page));
  if (ids.length < 2) { page.append(h("div.empty", h("b", "Pick two or more runs"), h("a", { href: "#/runs" }, "Go to runs"))); return; }
  const shown = ids.slice(0, 8);
  const d = await get("/compare?runs=" + shown.join(","));
  const byId = Object.fromEntries(d.runs.map((r) => [r.id, r]));
  const runs = shown.map((i) => byId[i]).filter(Boolean);
  const color = Object.fromEntries(runs.map((r, i) => [r.id, SERIES[i]]));
  const name = (r) => `#${r.number}`;
  page.append(h("div.page-head", h("div.grow", h("h1", `Comparing ${runs.length} runs`), h("div.muted", ids.length > 8 ? "Showing the first 8 runs." : "Colours follow each run everywhere on this page."))));
  page.append(h("div.legend", { style: { fontSize: "13px", marginBottom: "16px" } }, runs.map((r) =>
    h("a", { href: "#/run/" + r.id, style: { display: "inline-flex", alignItems: "center", gap: "7px", textDecoration: "none" } }, h("i", { style: { background: color[r.id], width: "14px", height: "3px" } }), h("b", name(r)), h("span.muted", title(r))))));

  const metricKeys = d.metric_keys || [];
  if (metricKeys.length) {
    page.append(h("h2", "Final values"));
    page.append(h("div.panel.scroll", h("table.tbl", h("thead", h("tr", h("th", "metric"), runs.map((r) => h("th.num", h("span.row", { style: { justifyContent: "flex-end" } }, h("i", { style: { display: "inline-block", width: "10px", height: "3px", background: color[r.id] } }), name(r)))))),
      h("tbody", metricKeys.map((k) => h("tr", h("td.mono", k), runs.map((r) => {
        const v = r.summary?.[k];
        const best = d.best?.[k] === r.id;
        return h("td.num" + (best ? ".best" : ""), v === undefined ? "–" : num(v), best ? h("span", { title: "best" }, " ✓") : null);
      })))))));
    page.append(h("div.hint", { style: { margin: "6px 0 0" } }, "✓ marks the best value (lowest for loss/error-like names, highest otherwise)."));
  }
  const pk = d.param_keys || [];
  if (pk.length) {
    const paramOf = (r, k) => (r.params && k in r.params ? r.params[k] : r.logged_params?.[k]);
    page.append(h("h2", "Parameters"), h("div.panel.scroll", h("table.tbl", h("thead", h("tr", h("th", "parameter"), runs.map((r) => h("th.num", name(r))))),
      h("tbody", pk.map((k) => {
        const vals = runs.map((r) => JSON.stringify(paramOf(r, k)));
        const differs = new Set(vals).size > 1;
        return h("tr", h("td.mono" + (differs ? "" : ".faint"), k), vals.map((v) => h("td.num" + (differs ? "" : ".faint"), v === undefined ? "–" : v)));
      })))));
  }
  if (metricKeys.length) {
    page.append(h("h2", "Curves"));
    page.append(h("div.charts", metricKeys.map((k) => {
      const series = runs.map((r) => ({ name: name(r), color: color[r.id], points: d.series?.[r.id]?.[k] || [] })).filter((s) => s.points.length);
      return h("div.card", h("div.chart-title", h("b", k)), lineChart(series, { height: 170 }));
    })));
  } else page.append(h("div.panel.empty", "These runs have no metrics to compare."));
}
