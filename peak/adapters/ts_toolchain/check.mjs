// Peak's TypeScript Toolchain Adapter, run by the Python server as a child process.
//
// Parses, type-checks, and emits. It never runs the user's code: the emitted JavaScript
// is returned as text only (ADR-0002). Input: JSON on stdin { "source": "..." }.
// Output: JSON on stdout. Errors: JSON { "error": "..." } on stdout with exit code 1.

import ts from "typescript";
import fs from "node:fs";
import path from "node:path";

const FILE = "/peak/snippet.ts";
const CATEGORY = {
  [ts.SyntaxKind.Identifier]: "NAME",
  [ts.SyntaxKind.NumericLiteral]: "NUMBER",
  [ts.SyntaxKind.BigIntLiteral]: "NUMBER",
  [ts.SyntaxKind.StringLiteral]: "STRING",
  [ts.SyntaxKind.NoSubstitutionTemplateLiteral]: "STRING",
};

function tokenCategory(kind) {
  if (CATEGORY[kind]) return CATEGORY[kind];
  if (kind >= ts.SyntaxKind.FirstKeyword && kind <= ts.SyntaxKind.LastKeyword) return "KEYWORD";
  if (kind >= ts.SyntaxKind.FirstPunctuation && kind <= ts.SyntaxKind.LastPunctuation) return "OP";
  return "OTHER";
}

function readInput() {
  return JSON.parse(fs.readFileSync(0, "utf8"));
}

function tokens(source) {
  const scanner = ts.createScanner(ts.ScriptTarget.ES2022, true, ts.LanguageVariant.Standard, source);
  const sf = ts.createSourceFile(FILE, source, ts.ScriptTarget.ES2022, true);
  const out = [];
  for (let kind = scanner.scan(); kind !== ts.SyntaxKind.EndOfFileToken; kind = scanner.scan()) {
    const start = scanner.getTokenStart();
    const end = scanner.getTextPos();
    const s = sf.getLineAndCharacterOfPosition(start);
    const e = sf.getLineAndCharacterOfPosition(end);
    out.push({
      type: tokenCategory(kind),
      kind: ts.SyntaxKind[kind],
      text: source.slice(start, end),
      line: s.line + 1,
      column: s.character + 1,
      endLine: e.line + 1,
      endColumn: e.character + 1,
    });
  }
  return out;
}

function labelOf(n) {
  if (ts.isIdentifier(n)) return n.text;
  if (n.name && ts.isIdentifier(n.name)) return n.name.text;
  if (ts.isStringLiteral(n) || ts.isNumericLiteral(n)) return n.getText().slice(0, 30);
  return null;
}

function fieldNameOf(parent, child) {
  for (const key of Object.keys(parent)) {
    const v = parent[key];
    if (v === child || (Array.isArray(v) && v.includes(child))) return key;
  }
  return null;
}

function treeNode(n, sf, field) {
  const s = sf.getLineAndCharacterOfPosition(n.getStart(sf));
  const e = sf.getLineAndCharacterOfPosition(n.getEnd());
  const children = [];
  ts.forEachChild(n, (c) => {
    children.push(treeNode(c, sf, fieldNameOf(n, c)));
  });
  return {
    kind: ts.SyntaxKind[n.kind],
    field,
    label: labelOf(n),
    line: s.line + 1,
    column: s.character + 1,
    endLine: e.line + 1,
    endColumn: e.character + 1,
    children,
  };
}

function diagnosticEntry(d, sf, stage) {
  let line = null;
  let column = null;
  if (d.file && d.start !== undefined) {
    const p = d.file.getLineAndCharacterOfPosition(d.start);
    line = p.line + 1;
    column = p.character + 1;
  }
  return {
    message: ts.flattenDiagnosticMessageText(d.messageText, "\n"),
    line,
    column,
    stage,
  };
}

function semanticInfo(sf, checker) {
  const out = [];
  const visit = (n) => {
    const declares =
      (ts.isVariableDeclaration(n) || ts.isParameter(n)) && ts.isIdentifier(n.name)
        ? "variable"
        : (ts.isFunctionDeclaration(n) || ts.isClassDeclaration(n)) && n.name
          ? ts.isFunctionDeclaration(n)
            ? "function"
            : "class"
          : null;
    if (declares) {
      const nameNode = n.name;
      const pos = sf.getLineAndCharacterOfPosition(nameNode.getStart(sf));
      out.push({
        name: nameNode.text,
        kind: declares,
        type: checker.typeToString(checker.getTypeAtLocation(nameNode)),
        line: pos.line + 1,
        column: pos.character + 1,
      });
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return out;
}

function check(input) {
  const source = input.source;
  const options = {
    strict: true,
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ES2022,
    moduleResolution: ts.ModuleResolutionKind.Bundler,
    skipLibCheck: true,
    types: [],
    lib: ["lib.es2022.d.ts", "lib.dom.d.ts"],
  };
  const libDir = path.dirname(ts.getDefaultLibFilePath(options));
  const sf = ts.createSourceFile(FILE, source, ts.ScriptTarget.ES2022, true);
  const emitted = {};

  const host = {
    getSourceFile(name, languageVersion) {
      if (name === FILE) return sf;
      const text = ts.sys.readFile(name);
      return text === undefined ? undefined : ts.createSourceFile(name, text, languageVersion, true);
    },
    getDefaultLibFileName: (o) => ts.getDefaultLibFilePath(o),
    getDefaultLibLocation: () => libDir,
    writeFile: (name, text) => {
      emitted[path.basename(name)] = text;
    },
    getCurrentDirectory: () => "/peak",
    getDirectories: () => [],
    fileExists: (name) => name === FILE || ts.sys.fileExists(name),
    readFile: (name) => (name === FILE ? source : ts.sys.readFile(name)),
    getCanonicalFileName: (f) => f,
    useCaseSensitiveFileNames: () => true,
    getNewLine: () => "\n",
  };

  const program = ts.createProgram({ rootNames: [FILE], options, host });
  const syntaxDiagnostics = program.getSyntacticDiagnostics(sf).map((d) => diagnosticEntry(d, sf, "syntax"));
  // Like tsc itself: semantic errors are only reported when the file parses cleanly.
  const semanticDiagnostics =
    syntaxDiagnostics.length > 0
      ? []
      : [...program.getGlobalDiagnostics(), ...program.getSemanticDiagnostics(sf)]
          .filter((d) => !d.file || d.file === sf)
          .map((d) => diagnosticEntry(d, sf, "semantic"));

  const checker = program.getTypeChecker();
  const semantic = semanticInfo(sf, checker);

  program.emit(sf);
  const emittedJs = Object.entries(emitted).find(([name]) => name.endsWith(".js"));

  return {
    tokens: tokens(source),
    syntaxTree: treeNode(sf, sf, null),
    syntaxDiagnostics,
    semanticDiagnostics,
    semanticInfo: semantic,
    emittedJs: emittedJs ? emittedJs[1] : null,
  };
}

try {
  const result = check(readInput());
  process.stdout.write(JSON.stringify(result));
} catch (err) {
  process.stdout.write(JSON.stringify({ error: String(err && err.message ? err.message : err) }));
  process.exitCode = 1;
}
