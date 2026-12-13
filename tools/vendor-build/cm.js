export { EditorView, keymap, placeholder, drawSelection, highlightActiveLine, highlightSpecialChars, lineNumbers, rectangularSelection, dropCursor } from "@codemirror/view";
export { EditorState, Compartment, Prec } from "@codemirror/state";
export { defaultKeymap, history, historyKeymap, indentWithTab, toggleComment, cursorDocStart, cursorDocEnd } from "@codemirror/commands";
export { syntaxHighlighting, HighlightStyle, indentUnit, bracketMatching, foldGutter, indentOnInput } from "@codemirror/language";
export { python } from "@codemirror/lang-python";
export { markdown } from "@codemirror/lang-markdown";
export { autocompletion, completionKeymap, closeBrackets, closeBracketsKeymap, startCompletion } from "@codemirror/autocomplete";
export { searchKeymap, highlightSelectionMatches } from "@codemirror/search";
export { tags } from "@lezer/highlight";
