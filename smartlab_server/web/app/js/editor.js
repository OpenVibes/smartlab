// CodeMirror setup for notebook cells.
import {
  EditorView, keymap, placeholder, drawSelection, highlightSpecialChars, EditorState, Compartment, Prec,
  defaultKeymap, history, historyKeymap, indentWithTab, toggleComment, syntaxHighlighting, HighlightStyle,
  indentUnit, bracketMatching, indentOnInput, python, markdown, autocompletion, completionKeymap, closeBrackets,
  closeBracketsKeymap, searchKeymap, highlightSelectionMatches, startCompletion, tags as t,
} from "../vendor/codemirror.js";

const style = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.operatorKeyword, t.definitionKeyword, t.moduleKeyword], color: "#FF9A66" },
  { tag: [t.string, t.special(t.string)], color: "#A9D88E" },
  { tag: [t.number, t.bool, t.null, t.atom], color: "#E9C46A" },
  { tag: [t.comment, t.lineComment, t.blockComment], color: "#6B6F77", fontStyle: "italic" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "#8DB9F2" },
  { tag: [t.definition(t.variableName), t.definition(t.function(t.variableName))], color: "#ECEAE6", fontWeight: "600" },
  { tag: [t.className, t.definition(t.className), t.typeName], color: "#F5B544" },
  { tag: [t.propertyName, t.attributeName], color: "#D2CEC6" },
  { tag: [t.self, t.special(t.variableName)], color: "#E58AC7" },
  { tag: [t.operator, t.punctuation, t.bracket], color: "#9EA1A8" },
  { tag: t.variableName, color: "#E2DFD9" },
  { tag: t.heading, color: "#ECEAE6", fontWeight: "700" },
  { tag: [t.emphasis], fontStyle: "italic" }, { tag: [t.strong], fontWeight: "700" },
  { tag: [t.link, t.url], color: "#FF9A66" }, { tag: t.monospace, color: "#A9D88E" },
]);

const theme = EditorView.theme({
  "&": { color: "var(--text)" },
  ".cm-gutters": { display: "none" },
}, { dark: true });

/**
 * opts: {doc, lang: "python"|"markdown", onChange(text), keys: {runAdvance, run, runInsert, escape, up, down},
 *        complete(code, cursor) -> Promise<{matches,start,end}|null>, onFocus}
 */
export function makeEditor(parent, opts) {
  const lang = new Compartment();
  const langExt = (l) => l === "markdown" ? markdown() : python();
  const atTop = (v) => v.state.selection.main.empty && v.state.doc.lineAt(v.state.selection.main.head).number === 1;
  const atBottom = (v) => v.state.selection.main.empty && v.state.doc.lineAt(v.state.selection.main.head).number === v.state.doc.lines;
  const k = opts.keys || {};
  const cellKeys = Prec.highest(keymap.of([
    { key: "Shift-Enter", run: () => { k.runAdvance?.(); return true; } },
    { key: "Mod-Enter", run: () => { k.run?.(); return true; } },
    { key: "Alt-Enter", run: () => { k.runInsert?.(); return true; } },
    { key: "Escape", run: (v) => { v.contentDOM.blur(); k.escape?.(); return true; } },
    { key: "ArrowUp", run: (v) => atTop(v) && k.up ? (k.up(), true) : false },
    { key: "ArrowDown", run: (v) => atBottom(v) && k.down ? (k.down(), true) : false },
    { key: "Mod-/", run: toggleComment },
    { key: "Tab", run: (v) => {
      const sel = v.state.selection.main;
      const before = v.state.doc.sliceString(v.state.doc.lineAt(sel.head).from, sel.head);
      if (sel.empty && opts.complete && /[\w.)\]'"]$/.test(before)) return startCompletion(v);
      return false;
    } },
  ]));
  const source = async (ctx) => {
    if (!opts.complete) return null;
    const word = ctx.matchBefore(/[\w.]*/);
    const dot = ctx.state.sliceDoc(ctx.pos - 1, ctx.pos) === ".";
    if (!ctx.explicit && !dot) return null;
    const r = await opts.complete(ctx.state.doc.toString(), ctx.pos).catch(() => null);
    if (!r || !r.matches || !r.matches.length) return null;
    const from = Number.isInteger(r.start) ? r.start : (word ? word.from : ctx.pos);
    return { from, to: Number.isInteger(r.end) ? r.end : ctx.pos, options: r.matches.slice(0, 300).map((m) => ({ label: m, type: /\($/.test(m) ? "function" : "variable" })), validFor: /^[\w]*$/ };
  };
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: opts.doc || "",
      extensions: [
        cellKeys,
        history(), drawSelection(), highlightSpecialChars(), indentOnInput(), bracketMatching(), closeBrackets(),
        highlightSelectionMatches(), indentUnit.of("    "), EditorState.tabSize.of(4),
        autocompletion({ override: [source], activateOnTyping: true, icons: false }),
        keymap.of([...closeBracketsKeymap, ...completionKeymap, ...searchKeymap, ...historyKeymap, ...defaultKeymap, indentWithTab]),
        lang.of(langExt(opts.lang)), syntaxHighlighting(style), theme, EditorView.lineWrapping,
        placeholder(opts.lang === "markdown" ? "Markdown text…" : "Code…"),
        EditorView.updateListener.of((u) => { if (u.docChanged) opts.onChange?.(u.state.doc.toString()); if (u.focusChanged && u.view.hasFocus) opts.onFocus?.(); }),
      ],
    }),
  });
  return {
    view,
    get text() { return view.state.doc.toString(); },
    set text(s) { if (s !== view.state.doc.toString()) view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: s } }); },
    setLang(l) { view.dispatch({ effects: lang.reconfigure(langExt(l)) }); },
    focus(where = "keep") {
      view.focus();
      if (where === "start") view.dispatch({ selection: { anchor: 0 } });
      if (where === "end") view.dispatch({ selection: { anchor: view.state.doc.length } });
    },
    get focused() { return view.hasFocus; },
    destroy() { view.destroy(); },
  };
}

// A read-only code block (run journals, executed notebooks).
export function codeBlock(parent, text, lang = "python") {
  return new EditorView({ parent, state: EditorState.create({ doc: text || "", extensions: [
    EditorState.readOnly.of(true), EditorView.editable.of(false), lang === "markdown" ? markdown() : python(),
    syntaxHighlighting(style), theme, EditorView.lineWrapping] }) });
}
