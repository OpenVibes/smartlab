// Line charts for metrics: 2px lines, recessive grid, one y axis, crosshair + tooltip on hover,
// a legend for 2+ series and direct end labels for up to 4. Colours: one series = --chart, several = the
// validated categorical order (fixed by entity, never by rank).
import { h, num, esc } from "./ui.js";

export const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
export const SINGLE = "#F2621F";
const NS = "http://www.w3.org/2000/svg";
const s = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

function ticks(lo, hi, n = 4) {
  if (lo === hi) { lo -= Math.abs(lo) * 0.1 || 1; hi += Math.abs(hi) * 0.1 || 1; }
  const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((m) => m >= raw) || raw;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step;
  const out = [];
  for (let v = a; v <= b + step / 2; v += step) out.push(+v.toPrecision(12));
  return out;
}

// series: [{name, color, points: [[x, y], ...]}]
export function lineChart(series, { height = 170, labels = true, xName = "step", compact = false } = {}) {
  const wrap = h("div.chart");
  const tip = h("div.tip.hidden");
  const plot = h("div", { style: { position: "relative" } }, tip);
  series = series.filter((x) => x.points && x.points.length);
  if (!series.length) { wrap.append(h("div.muted", { style: { padding: "30px 0", textAlign: "center", fontSize: "12.5px" } }, "No points yet")); return wrap; }
  const one = series.length === 1;
  series.forEach((x, i) => { x.color = x.color || (one ? SINGLE : SERIES[i % SERIES.length]); });

  let svg;
  const draw = () => {
    const W = Math.max(200, plot.clientWidth || wrap.clientWidth || 360), H = height;
    const endLab = labels && series.length >= 2 && series.length <= 4;
    const padL = compact ? 4 : 44, padR = endLab ? 70 : 10, padT = 8, padB = compact ? 4 : 20;
    const xs = series.flatMap((x) => x.points.map((p) => p[0])), ys = series.flatMap((x) => x.points.map((p) => p[1])).filter(Number.isFinite);
    let x0 = Math.min(...xs), x1 = Math.max(...xs);
    if (x0 === x1) { x0 -= 1; x1 += 1; }
    const yt = ticks(Math.min(...ys), Math.max(...ys));
    const y0 = yt[0], y1 = yt[yt.length - 1];
    const X = (v) => padL + (v - x0) / (x1 - x0) * (W - padL - padR);
    const Y = (v) => padT + (1 - (v - y0) / (y1 - y0 || 1)) * (H - padT - padB);
    svg?.remove();
    svg = s("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": series.map((x) => x.name).join(", ") });
    if (!compact) {
      const g = s("g", { class: "grid" }), ax = s("g", { class: "axis" });
      for (const t of yt) {
        g.append(s("line", { x1: padL, x2: W - padR, y1: Y(t), y2: Y(t) }));
        const tx = s("text", { x: padL - 8, y: Y(t) + 3.5, "text-anchor": "end" }); tx.textContent = num(t); ax.append(tx);
      }
      for (const v of [x0, (x0 + x1) / 2, x1]) {
        const tx = s("text", { x: X(v), y: H - 4, "text-anchor": v === x0 ? "start" : v === x1 ? "end" : "middle" });
        tx.textContent = num(Math.round(v)); ax.append(tx);
      }
      svg.append(g, ax);
    }
    for (const x of series) {
      const pts = x.points.filter((p) => Number.isFinite(p[1]));
      const d = pts.map((p, i) => (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join("");
      svg.append(s("path", { d, class: "series", stroke: x.color }));
      if (pts.length === 1) svg.append(s("circle", { cx: X(pts[0][0]), cy: Y(pts[0][1]), r: 4, fill: x.color }));
    }
    if (endLab) {   // direct labels at line ends, nudged apart
      const ends = series.map((x) => ({ x, y: Y(x.points[x.points.length - 1][1]) })).sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13) ends[i].y = ends[i - 1].y + 13;
      for (const e of ends) {
        const t = s("text", { x: W - padR + 8, y: e.y + 4, class: "endlabel" });
        t.textContent = e.x.name.length > 10 ? e.x.name.slice(0, 9) + "…" : e.x.name;
        svg.append(t);
      }
    }
    const cross = s("line", { class: "cross", y1: padT, y2: H - padB, visibility: "hidden" });
    const dots = series.map((x) => s("circle", { r: 4.5, fill: x.color, class: "hoverdot", visibility: "hidden" }));
    const hit = s("rect", { x: padL, y: 0, width: W - padL - padR, height: H, fill: "transparent" });
    svg.append(cross, ...dots, hit);
    const allX = [...new Set(xs)].sort((a, b) => a - b);
    const move = (ev) => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX - r.left) * (W / r.width);
      const xv = x0 + (px - padL) / (W - padL - padR) * (x1 - x0);
      let best = allX[0];
      for (const v of allX) if (Math.abs(v - xv) < Math.abs(best - xv)) best = v;
      cross.setAttribute("x1", X(best)); cross.setAttribute("x2", X(best)); cross.setAttribute("visibility", "visible");
      const rows = [];
      series.forEach((x, i) => {
        let p = null;
        for (const q of x.points) if (q[0] <= best) p = q;
        if (!p) { dots[i].setAttribute("visibility", "hidden"); return; }
        dots[i].setAttribute("cx", X(p[0])); dots[i].setAttribute("cy", Y(p[1])); dots[i].setAttribute("visibility", "visible");
        rows.push(`<div class="r"><i class="sw" style="background:${x.color}"></i>${esc(x.name)}<span class="v">${esc(num(p[1]))}</span></div>`);
      });
      tip.innerHTML = `<div class="faint" style="margin-bottom:3px">${esc(xName)} ${esc(num(best))}</div>` + rows.join("");
      tip.classList.remove("hidden");
      const tx = X(best) * (r.width / W);
      tip.style.left = (tx + 14 + tip.offsetWidth > r.width ? tx - tip.offsetWidth - 14 : tx + 14) + "px";
      tip.style.top = "6px";
    };
    hit.addEventListener("mousemove", move);
    hit.addEventListener("mouseleave", () => { tip.classList.add("hidden"); cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); });
    plot.prepend(svg);
  };
  if (!one && labels && !compact) wrap.append(legend(series));
  wrap.append(plot);
  let lastW = 0;
  new ResizeObserver(() => { const w = plot.clientWidth; if (w && w !== lastW) { lastW = w; requestAnimationFrame(draw); } }).observe(plot);
  requestAnimationFrame(draw);
  return wrap;
}

export function legend(series) {
  return h("div.legend", series.map((x) => h("span", h("i", { style: { background: x.color } }), x.name)));
}

// A meter row: label, value text, bar. pct 0-100.
export function meter(label, value, pct, accent = false) {
  return h("div", h("div.mlabel", h("span", label), h("b", value)),
    h("div.meter" + (accent ? ".acc" : ""), h("div", { style: { width: Math.max(0, Math.min(100, pct || 0)) + "%" } })));
}
