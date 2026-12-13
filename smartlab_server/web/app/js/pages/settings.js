// Settings: account, AI access (API keys + MCP), activity with undo, storage.
import { get, post, patch, del, api } from "../api.js";
import { h, icon, btn, clear, toast, fail, modal, confirmBox, ago, bytes, copy } from "../ui.js";
import { state, canWrite } from "../state.js";

const TABS = [["account", "Account"], ["ai", "AI access"], ["activity", "Activity"], ["storage", "Storage"]];

export async function page(main, tab) {
  const pg = h("div.page");
  main.append(h("div.scroll", { style: { height: "100%" } }, pg));
  const body = h("div");
  pg.append(h("div.page-head", h("div.grow", h("h1", "Settings"))),
    h("div.tabbar", { style: { marginTop: 0 } }, TABS.map(([k, l]) => h("button" + (tab === k ? ".on" : ""), { onclick: () => { location.hash = "#/settings/" + k; } }, l))), body);
  if (tab === "ai") await aiTab(body);
  else if (tab === "activity") await activityTab(body);
  else if (tab === "storage") await storageTab(body);
  else accountTab(body);
}

function accountTab(el) {
  const me = state.me;
  const name = h("input.text", { value: me.name || "" });
  const cur = h("input.text", { type: "password", autocomplete: "current-password" });
  const nw = h("input.text", { type: "password", autocomplete: "new-password", minlength: 10 });
  el.append(h("div", { style: { maxWidth: "460px" } },
    h("label.field", h("span", "Email"), h("input.text", { value: me.email, readOnly: true })),
    h("label.field", h("span", "Name"), name),
    btn("Save name", async () => { try { state.me = (await patch("/auth/me", { name: name.value.trim() })).user; toast("Saved"); } catch (e) { fail(e); } }, "primary"),
    h("h2", "Password"),
    h("label.field", h("span", "Current password"), cur), h("label.field", h("span", "New password (10+ characters)"), nw),
    btn("Change password", async () => { try { await post("/auth/password", { current: cur.value, new: nw.value }); cur.value = nw.value = ""; toast("Password changed; other sessions were signed out."); } catch (e) { fail(e); } }),
    h("h2", "Sessions"),
    btn("Sign out everywhere", async () => { if (await confirmBox("Sign out everywhere?", "Every browser and app session ends, this one too. API keys keep working.", "Sign out")) { await post("/auth/logout-all"); location.hash = "#/login"; location.reload(); } }, "danger")));
}

async function aiTab(el) {
  const draw = async () => {
    const k = (await get("/keys")).keys;
    const mcp = location.origin + "/mcp";
    clear(el).append(
      h("p.muted", { style: { marginTop: 0, maxWidth: "720px" } }, "AI agents (Claude Code, Codex, Gemini, any MCP client) can manage the lab: read notebooks and results, edit cells, run code on a runtime, start jobs, wait for them and compare runs. Give each agent its own key so you can see and revoke it."),
      h("div.card", { style: { maxWidth: "720px" } }, h("div.row", icon("link", "icon acc"), h("b", "MCP endpoint"), h("span.grow"), btn("Copy", () => copy(mcp), "sm ghost", "copy")), h("pre.cmd", mcp),
        h("div.hint", "Streamable HTTP. Send the key as Authorization: Bearer slk_…. Read-only keys only get the reading tools.")),
      h("div.row", { style: { margin: "22px 0 10px" } }, h("h2", { style: { margin: 0 } }, "API keys"), h("span.grow"), canWrite() ? btn("New key", newKey, "primary", "plus") : null),
      k.length ? h("div.panel", h("table.tbl", h("thead", h("tr", h("th", "Name"), h("th", "Scope"), h("th", "Key"), h("th.num", "Made"), h("th.num", "Last used"), h("th", ""))),
        h("tbody", k.map((x) => h("tr", h("td", x.name || "(unnamed)"), h("td", h("span.chip", x.scope)), h("td.mono.faint", (x.prefix || "slk_") + "…"),
          h("td.num.faint", ago(x.created_at)), h("td.num.faint", x.last_used_at ? ago(x.last_used_at) : "never"),
          h("td", { style: { textAlign: "right" } }, canWrite() ? btn("Revoke", async () => { if (await confirmBox(`Revoke "${x.name}"?`, "Agents using it lose access right away.", "Revoke")) { await del(`/keys/${x.id}`); draw(); } }, "sm ghost danger") : null)))))) : h("div.panel.empty", "No keys yet."));
  };
  async function newKey() {
    const name = h("input.text", { placeholder: "e.g. claude-code-mac" });
    const scope = h("select.text", h("option", { value: "full" }, "Full: read, edit and run"), h("option", { value: "read" }, "Read only"));
    modal({ title: "New API key", body: [h("label.field", h("span", "Name (which agent or computer)"), name), h("label.field", h("span", "Access"), scope)],
      actions: [{ label: "Cancel" }, { label: "Make key", cls: "primary", fn: async () => {
        const r = await post("/keys", { name: name.value.trim() || "agent", scope: scope.value });
        const mcp = location.origin + "/mcp";
        const claude = `claude mcp add --transport http smartlab ${mcp} --header "Authorization: Bearer ${r.token}"`;
        const codex = `[mcp_servers.smartlab]\nurl = "${mcp}"\nhttp_headers = { Authorization = "Bearer ${r.token}" }`;
        const json = JSON.stringify({ mcpServers: { smartlab: { type: "http", url: mcp, headers: { Authorization: "Bearer " + r.token } } } }, null, 2);
        modal({ title: "Your new key", wide: true, body: [
          h("p.muted", { style: { marginTop: 0 } }, "Shown only once. Copy it now."),
          h("pre.cmd", r.token), btn("Copy key", () => copy(r.token), "sm", "copy"),
          h("h2", "Claude Code"), h("pre.cmd", claude), btn("Copy", () => copy(claude), "sm", "copy"),
          h("h2", "Codex (~/.codex/config.toml)"), h("pre.cmd", codex), btn("Copy", () => copy(codex), "sm", "copy"),
          h("h2", "Other MCP clients"), h("pre.cmd", json), btn("Copy", () => copy(json), "sm", "copy"),
        ], actions: [{ label: "Done", cls: "primary" }], onclose: draw });
      } }] });
  }
  await draw();
}

async function activityTab(el) {
  let before = null;
  const list = h("div.panel");
  const more = btn("Older", () => load(), "ghost");
  el.append(list, h("div", { style: { marginTop: "10px" } }, more));
  const tb = h("tbody");
  list.append(h("table.tbl", h("thead", h("tr", h("th", "When"), h("th", "Who"), h("th", "What"), h("th", ""))), tb));
  async function load() {
    const r = await get("/activity?limit=60" + (before ? "&before=" + before : ""));
    for (const a of r.activity) {
      tb.append(h("tr", h("td.faint", { style: { whiteSpace: "nowrap" } }, ago(a.at)), h("td", a.who, a.via ? h("span.faint", " via " + a.via) : null),
        h("td", h("span.mono", { style: { fontSize: "12px", color: "var(--text-2)" } }, a.action), " ", a.target),
        h("td", { style: { textAlign: "right" } }, a.can_undo && canWrite() ? btn("Undo", async (e) => {
          try { await post(`/activity/${a.id}/undo`); toast("Undone"); e.target.closest("button").disabled = true; } catch (x) { fail(x); }
        }, "sm ghost", "undo") : null)));
    }
    before = r.activity.length ? r.activity[r.activity.length - 1].id : before;
    more.classList.toggle("hidden", r.activity.length < 60);
    if (!tb.children.length) tb.append(h("tr", h("td.muted", { colspan: 4 }, "Nothing yet.")));
  }
  await load();
}

async function storageTab(el) {
  const ov = await get("/overview");
  const d = ov.disk || {};
  const used = d.disk_total ? 100 * (d.disk_total - d.disk_free) / d.disk_total : 0;
  const health = await api("/health").catch(() => ({}));
  el.append(h("div.stats",
    h("div.card.stat", h("div.v", bytes(d.store_bytes) || "0 B"), h("div.l", "Smart Lab's notebooks, runs and models")),
    h("div.card.stat", h("div.v", bytes(ov.counts.bytes) || "0 B"), h("div.l", "run files")),
    h("div.card.stat", h("div.v", bytes(d.disk_free)), h("div.l", "free on the server disk")),
    h("div.card.stat", h("div.v", `${Math.round(used)}%`), h("div.l", "server disk used"))),
    h("h2", "Server"),
    h("div.panel", { style: { padding: "12px 16px" } }, h("dl.kv",
      h("dt", "Version"), h("dd", health.version || "?"),
      h("dt", "Address"), h("dd", ov.server || location.origin),
      h("dt", "AI help"), h("dd", ov.ai?.enabled === false ? "off" : `${ov.ai?.model || "?"} · ${ov.ai?.ready ? "ready" : "model not pulled / Ollama offline"}`),
      h("dt", "API"), h("dd", h("a", { href: "/api/docs", target: "_blank" }, "/api/docs")))),
    h("p.hint", { style: { marginTop: "12px" } }, "Everything lives in one folder on the server: projects/<project>/notebooks, runs/<number>-<notebook>-<runtime>/ and models/<name>/v<N>/. Plain files you can open, back up or sync."));
}
