// Peak front end: a Monaco editor, a Full Check on pause, and the Pipeline View.
// Everything rendered from server data uses textContent, never innerHTML.

const DEFAULT_SOURCE = `def greet(name):
    return "hello " + name

print(greet("peak"))
`;
const PAUSE_MS = 800;
const MONACO_LANGUAGE = { python: "python", typescript: "typescript", go: "go" };
const FILE_NAME = { python: "snippet.py", typescript: "snippet.ts", go: "snippet.go" };

let editor = null;
let monacoRef = null;
let pauseTimer = null;
let requestId = 0;

const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const child of children) {
    if (child == null) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
};

function setStatus(text) {
  document.getElementById("status").textContent = text;
}

function revealRange(line, column, endLine, endColumn) {
  if (!editor || !monacoRef) return;
  const range = new monacoRef.Range(line, column, endLine ?? line, endColumn ?? column + 1);
  editor.setSelection(range);
  editor.revealRangeInCenter(range);
  editor.focus();
}

function stageCard(stage, body) {
  return el(
    "div",
    { class: "stage" },
    el("h3", {}, el("span", {}, stage.label), el("span", { class: `badge ${stage.status}` }, stage.status)),
    el("p", { class: "narration" }, stage.narration),
    stage.note ? el("p", { class: "narration" }, stage.note) : null,
    body
  );
}

function renderTokens(stage) {
  if (!stage.data || stage.data.length === 0) return null;
  const wrap = el("div");
  for (const tok of stage.data) {
    const cls = ["NAME", "NUMBER", "STRING", "OP", "KEYWORD"].includes(tok.type) ? tok.type : "OTHER";
    wrap.append(
      el(
        "span",
        {
          class: `token t-${cls}`,
          title: `${tok.type} at ${tok.line}:${tok.column}`,
          onclick: () => revealRange(tok.line, tok.column, tok.endLine, tok.endColumn),
        },
        tok.text.trim() || tok.type
      )
    );
  }
  return wrap;
}

function renderTree(node, depth = 0) {
  const parts = [node.field ? `${node.field}: ` : "", node.kind];
  if (node.label) parts.push(` (${node.label})`);
  const row = el(
    "div",
    {
      class: "tree-node",
      style: `padding-left: ${depth * 14}px`,
      onclick: (e) => {
        e.stopPropagation();
        if (node.line) revealRange(node.line, node.column, node.endLine, node.endColumn);
      },
    },
    ...parts
  );
  const container = el("div", {}, row);
  for (const child of node.children || []) container.append(renderTree(child, depth + 1));
  return container;
}

function renderDiagnostics(stage) {
  if (!stage.data || stage.data.length === 0) return el("p", { class: "narration" }, "No problems found.");
  const wrap = el("div");
  for (const d of stage.data) {
    wrap.append(
      el(
        "div",
        {
          class: "diag",
          onclick: () => d.line && revealRange(d.line, d.column || 1, d.line, (d.column || 1) + 1),
        },
        `line ${d.line ?? "?"} [${d.stage}]: ${d.message}`,
        el("div", { class: "narration" }, d.narration)
      )
    );
  }
  return wrap;
}

function renderSemantic(stage) {
  if (!stage.data || stage.data.length === 0) return el("p", { class: "narration" }, "No declarations.");
  const table = el("table");
  for (const item of stage.data) {
    table.append(
      el(
        "tr",
        { style: "cursor: pointer", onclick: () => revealRange(item.line, item.column, item.line, item.column + item.name.length) },
        el("td", {}, item.kind),
        el("td", {}, item.name),
        el("td", {}, item.type)
      )
    );
  }
  return table;
}

function renderEmittedJs(data) {
  return el("pre", { class: "emitted" }, data.text);
}

function renderBytecode(code, depth = 0) {
  const table = el("table");
  for (const ins of code.instructions) {
    table.append(
      el(
        "tr",
        {},
        el("td", {}, ins.line ?? ""),
        el("td", {}, ins.opname),
        el("td", {}, ins.argrepr || "")
      )
    );
  }
  const wrap = el("div", { style: `margin-left: ${depth * 8}px` }, el("p", { class: "narration" }, `${code.name}()`), table);
  for (const fn of code.functions || []) wrap.append(renderBytecode(fn, depth + 1));
  return wrap;
}

function renderStages(result) {
  const container = document.getElementById("pipeline");
  container.replaceChildren();
  for (const stage of result.stages) {
    let body = null;
    if (stage.id === "tokens") body = renderTokens(stage);
    else if (stage.id === "syntax_tree" && stage.data) body = renderTree(stage.data);
    else if (stage.id === "diagnostics") body = renderDiagnostics(stage);
    else if (stage.id === "semantic_info" && stage.data) body = renderSemantic(stage);
    else if (stage.id === "intermediate_form" && stage.data) {
      body = stage.data.kind === "emitted_javascript" ? renderEmittedJs(stage.data) : renderBytecode(stage.data);
    }
    container.append(stageCard(stage, body));
  }
}

function applyMarkers(result) {
  if (!editor || !monacoRef) return;
  const markers = (result.diagnostics || []).map((d) => ({
    severity: monacoRef.MarkerSeverity.Error,
    message: `${d.message}\n${d.narration}`,
    startLineNumber: d.line || 1,
    startColumn: d.column || 1,
    endLineNumber: d.line || 1,
    endColumn: (d.column || 1) + 1,
  }));
  monacoRef.editor.setModelMarkers(editor.getModel(), "peak", markers);
}

async function runCheck() {
  const id = ++requestId;
  const language = document.getElementById("language").value;
  const source = editor.getValue();
  setStatus("checking…");
  let resp;
  try {
    resp = await fetch("/api/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language, source }),
    });
  } catch (err) {
    if (id === requestId) showFailure("network", { message: "the server could not be reached" });
    return;
  }
  if (id !== requestId) return; // a newer check superseded this one
  if (!resp.ok) {
    const detail = await resp.json().catch(() => ({}));
    showFailure(resp.status, detail.detail || {});
    return;
  }
  const result = await resp.json();
  renderStages(result);
  applyMarkers(result);
  setStatus(result.ok ? "no problems" : `${result.diagnostics.length} problem(s)`);
}

// Explains a failed check in the Pipeline View, so the learner is never left with an empty pane.
function showFailure(status, detail) {
  const reasons = {
    toolchain_unavailable: "The compiler for this language is not available on the server.",
    source_too_large: "This file is too large to check in one go.",
    unsupported_language: "Peak does not support this language yet.",
  };
  const reason = reasons[detail.error] || "The check could not be completed.";
  const extra = detail.message ? ` (${detail.message})` : "";
  setStatus(`error ${status}`);
  const container = document.getElementById("pipeline");
  container.replaceChildren(
    el(
      "div",
      { class: "stage", role: "alert" },
      el("h3", {}, el("span", {}, "Check failed"), el("span", { class: "badge error" }, `HTTP ${status}`)),
      el("p", { class: "narration" }, `${reason}${extra}`),
      el("p", { class: "narration" }, "Your code is unchanged. The Pipeline View will update after your next pause in typing.")
    )
  );
}

// R12: the file lives only in the browser; download it to keep it.
function downloadSource() {
  const language = document.getElementById("language").value;
  const blob = new Blob([editor.getValue()], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: FILE_NAME[language] || "snippet.txt" });
  document.body.append(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function schedule() {
  clearTimeout(pauseTimer);
  setStatus("typing…");
  pauseTimer = setTimeout(runCheck, PAUSE_MS);
}

async function loadLanguages() {
  const select = document.getElementById("language");
  const { languages } = await (await fetch("/api/languages")).json();
  for (const lang of languages) select.append(el("option", { value: lang }, lang));
  select.value = "python"; // the sample below is Python, so the page starts on Python
  select.addEventListener("change", () => {
    if (editor && monacoRef) {
      monacoRef.editor.setModelLanguage(editor.getModel(), MONACO_LANGUAGE[select.value] || "plaintext");
    }
    runCheck();
  });
}

require.config({ paths: { vs: "https://cdn.jsdelivr.net/npm/monaco-editor@0.52.0/min/vs" } });
require(["vs/editor/editor.main"], async () => {
  monacoRef = monaco;
  editor = monaco.editor.create(document.getElementById("editor"), {
    value: DEFAULT_SOURCE,
    language: MONACO_LANGUAGE.python,
    automaticLayout: true,
    minimap: { enabled: false },
    fontSize: 14,
  });
  editor.onDidChangeModelContent(schedule);
  await loadLanguages();
  document.getElementById("download").addEventListener("click", downloadSource);
  runCheck();
});
