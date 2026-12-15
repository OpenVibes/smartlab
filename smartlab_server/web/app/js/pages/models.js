// Model registry: every model a notebook saved with lab.save_model(), versioned, with metrics and stages.
import { get, patch, live } from "../api.js";
import { h, icon, btn, clear, toast, fail, menu, promptBox, ago, bytes, num, kindIcon, debounce, copy } from "../ui.js";
import { canWrite } from "../state.js";
import { lineChart } from "../charts.js";

const enc = (p) => p.split("/").map(encodeURIComponent).join("/");
const stageEl = (s) => s ? h("span.stage." + s, s === "best" ? "★ best" : s) : null;

export async function list(main) {
  const page = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, page));
  const draw = async () => {
    const r = await get("/models");
    clear(page).append(h("div.page-head", h("div.grow", h("h1", "Models"), h("div.muted", "Saved by notebooks with lab.save_model(). Every save is a new version, tied to the run that made it."))));
    if (!r.models.length) {
      page.append(h("div.panel.empty", h("b", "No models yet"),
        h("pre.cmd", { style: { textAlign: "left", maxWidth: "520px", margin: "12px auto 0" } }, "import smartlab as lab\ntorch.save(model.state_dict(), lab.path(\"model.pt\"))\nlab.save_model(lab.path(\"model.pt\"), \"resnet18-cifar10\",\n               metrics={\"acc\": 0.91})")));
      return;
    }
    const cards = h("div.cards.stagger");
    for (const m of r.models) {
      const v = m.latest || {};
      const mets = Object.entries(v.metrics || {}).slice(0, 3);
      cards.append(h("a.card", { href: "#/model/" + encodeURIComponent(m.name), style: { textDecoration: "none", display: "block" } },
        h("div.row", icon("model", "icon acc"), h("b.grow.ellipsis", m.name), stageEl(v.stage)),
        h("div.muted", { style: { fontSize: "12.5px", margin: "6px 0 10px" } }, `${m.project.name} · ${m.versions} version${m.versions === 1 ? "" : "s"} · ${bytes(m.size)}`),
        mets.length ? h("div.row", { style: { gap: "16px" } }, mets.map(([k, x]) => h("div", h("div.mono", { style: { fontSize: "15px" } }, num(x)), h("div.faint", { style: { fontSize: "11.5px" } }, k)))) : h("div.faint", { style: { fontSize: "12.5px" } }, "No metrics recorded"),
        h("div.faint", { style: { fontSize: "12px", marginTop: "10px" } }, `latest v${v.version} · ${v.framework || "files"} · ${ago(v.created_at)}`, v.run ? ` · run #${v.run.number} on ${v.run.runtime}` : "")));
    }
    page.append(cards);
  };
  await draw();
  return live.on("models", debounce(() => draw().catch(() => {}), 500));
}

export async function detail(main, ref) {
  const page = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, page));
  const draw = async () => {
    const m = (await get(`/models/${encodeURIComponent(ref)}`)).model;
    const vs = (m.all_versions || []).slice().sort((a, b) => b.version - a.version);
    const best = vs.find((v) => v.stage === "best") || vs[0];
    clear(page).append(h("div.page-head", h("div.grow", h("h1", m.name), h("div.muted", `${m.project.name} · ${vs.length} versions · ${bytes(m.size)}`, m.description ? " · " + m.description : ""))));
    // metric history across versions (one chart per metric, x = version)
    const keys = [...new Set(vs.flatMap((v) => Object.keys(v.metrics || {})))].filter((k) => vs.some((v) => typeof v.metrics?.[k] === "number"));
    if (keys.length && vs.length > 1) {
      page.append(h("div.charts", { style: { marginBottom: "18px" } }, keys.slice(0, 4).map((k) => {
        const pts = vs.slice().reverse().filter((v) => typeof v.metrics?.[k] === "number").map((v) => [v.version, v.metrics[k]]);
        return h("div.card", h("div.chart-title", h("b", k + " by version"), h("span", num(pts[pts.length - 1]?.[1]))), lineChart([{ name: k, points: pts }], { height: 130, xName: "version" }));
      })));
    }
    const tb = h("tbody");
    for (const v of vs) {
      const extra = v.note || v.files?.length;
      tb.append(h("tr" + (extra ? ".has-extra" : ""),
        h("td.mono", h("b", "v" + v.version)),
        h("td", stageEl(v.stage)),
        h("td.mono", { style: { fontSize: "12px" } }, Object.entries(v.metrics || {}).slice(0, 4).map(([k, x]) => `${k} ${num(x)}`).join(" · ") || h("span.faint", "–")),
        h("td", v.run ? h("a", { href: "#/run/" + v.run_id }, h("span.row", icon(kindIcon(v.run.kind), "icon faint"), `#${v.run.number} · ${v.run.runtime}`)) : h("span.faint", "uploaded")),
        h("td.faint", v.framework || ""), h("td.num", bytes(v.size)), h("td.num.faint", ago(v.created_at)),
        h("td", { style: { textAlign: "right", whiteSpace: "nowrap" } },
          h("a.iconbtn", { href: `/api/v1/models/versions/${v.id}/download`, title: "Download (zip)" }, icon("download")),
          h("button.iconbtn", { title: "More", onclick: (e) => menu(e.currentTarget, [
            canWrite() ? { label: v.stage === "best" ? "Unmark best" : "Mark as best", icon: "star", fn: () => setStage(v, v.stage === "best" ? "" : "best") } : null,
            canWrite() ? { label: "Candidate", icon: "check", fn: () => setStage(v, "candidate") } : null,
            canWrite() ? { label: "Archive", icon: "x", fn: () => setStage(v, "archived") } : null,
            canWrite() ? { label: "Edit note", icon: "text", fn: async () => { const n = await promptBox("Note for v" + v.version, "Note", v.note || ""); if (n !== null) { await patch(`/models/versions/${v.id}`, { note: n }); draw(); } } } : null,
            { label: "Copy folder path", sub: v.folder, icon: "copy", fn: () => copy(v.folder) },
          ].filter(Boolean)) }, icon("more")))));
      if (extra) tb.append(h("tr.extra", h("td"), h("td", { colspan: 7, style: { paddingTop: 0 } },
        v.note ? h("div", { style: { fontSize: "12.5px", color: "var(--text-2)", marginBottom: "4px" } }, v.note) : null,
        h("div.pkgs", (v.files || []).slice(0, 12).map((f) => h("a.chip", { href: `/api/v1/models/versions/${v.id}/files/${enc(f.path)}`, style: { textDecoration: "none" } }, `${f.path} · ${bytes(f.size)}`))))));
    }
    page.append(h("div.panel.scroll", h("table.tbl", h("thead", h("tr", h("th", "Version"), h("th", "Stage"), h("th", "Metrics"), h("th", "Made by"), h("th", "Framework"), h("th.num", "Size"), h("th.num", "Saved"), h("th", ""))), tb)));
    if (best) page.append(h("div.hint", { style: { marginTop: "10px" } }, "Stored in ", h("span.mono", best.folder)));
  };
  const setStage = async (v, stage) => { try { await patch(`/models/versions/${v.id}`, { stage }); toast(stage ? `v${v.version} is ${stage}` : "Stage cleared"); draw(); } catch (e) { fail(e); } };
  await draw();
  return live.on("models", debounce(() => draw().catch(() => {}), 500));
}
