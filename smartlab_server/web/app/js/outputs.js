// Jupyter outputs to DOM. Everything rich is sanitised; scripts never run (the page CSP forbids them anyway).
import { h, ansi, markdown, sanitize, btn, stripAnsi } from "./ui.js";

const join = (v) => Array.isArray(v) ? v.join("") : (v ?? "");
const LIMIT = 4000;   // lines of a stream shown before "show all"

export function renderOutputs(outputs, { onExplain } = {}) {
  const frag = document.createDocumentFragment();
  for (const o of outputs || []) {
    const el = renderOne(o, onExplain);
    if (el) frag.append(el);
  }
  return frag;
}

function pre(text, html = false) {
  const p = h("pre");
  if (html) p.innerHTML = text; else p.textContent = text;
  return p;
}

function streamEl(o) {
  const text = join(o.text);
  const lines = text.split("\n");
  const box = h("div.out." + (o.name === "stderr" ? "stderr" : "stdout"));
  const show = (all) => {
    box.replaceChildren();
    const t = all || lines.length <= LIMIT ? text : "…\n" + lines.slice(-LIMIT).join("\n");
    box.append(pre(ansi(t), true));
    if (!all && lines.length > LIMIT) box.prepend(h("div.out-more", { onclick: () => show(true) }, `Show all ${lines.length.toLocaleString()} lines`));
  };
  show(false);
  if (lines.length > 40) box.classList.add("collapsed");
  return box;
}

function richEl(data, md) {
  const m = md || {};
  if (data["image/png"]) return img("data:image/png;base64," + join(data["image/png"]).replace(/\s/g, ""), m["image/png"]);
  if (data["image/jpeg"]) return img("data:image/jpeg;base64," + join(data["image/jpeg"]).replace(/\s/g, ""), m["image/jpeg"]);
  if (data["image/gif"]) return img("data:image/gif;base64," + join(data["image/gif"]).replace(/\s/g, ""), m["image/gif"]);
  if (data["image/svg+xml"]) return h("div.out", { html: sanitize(join(data["image/svg+xml"])) });
  const html = data["text/html"] ? join(data["text/html"]) : "";
  if (html && !(/<script/i.test(html) && data["text/plain"])) return h("div.out.html", { html: sanitize(html) });
  if (data["text/markdown"]) return h("div.out.md", { html: markdown(join(data["text/markdown"])) });
  if (data["application/json"]) return h("div.out", pre(JSON.stringify(data["application/json"], null, 2)));
  if (data["text/latex"]) return h("div.out", pre(join(data["text/latex"])));
  if (data["text/plain"] !== undefined) return h("div.out", pre(ansi(join(data["text/plain"])), true));
  const kinds = Object.keys(data);
  return kinds.length ? h("div.out", h("pre.faint", `[${kinds.join(", ")}]`)) : null;
}

function img(src, meta) {
  const i = h("img", { src, alt: "output", loading: "lazy" });
  if (meta?.width) i.style.width = Math.min(+meta.width, 2000) + "px";
  return h("div.out", i);
}

function renderOne(o, onExplain) {
  switch (o.output_type) {
    case "stream": return streamEl(o);
    case "display_data": case "execute_result": case "update_display_data": return richEl(o.data || {}, o.metadata);
    case "error": {
      const tb = (o.traceback || []).join("\n") || `${o.ename}: ${o.evalue}`;
      const box = h("div.out.error", pre(ansi(tb), true));
      if (onExplain) {
        const b = btn("Explain this error", () => onExplain(box, `${o.ename}: ${o.evalue}\n${stripAnsi(tb).slice(-3000)}`), "sm ghost", "sparkle");
        box.append(h("div", { style: { marginTop: "6px" } }, b));
      }
      return box;
    }
    default: return null;
  }
}

export function outputsText(outputs) {
  return (outputs || []).map((o) => o.output_type === "stream" ? join(o.text)
    : o.output_type === "error" ? `${o.ename}: ${o.evalue}`
    : join(o.data?.["text/plain"])).join("\n");
}
