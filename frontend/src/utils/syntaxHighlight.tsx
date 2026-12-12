import { Fragment, type ReactNode } from "react";

const LANGUAGE_LABELS: Record<string, string> = {
  c: "C",
  cpp: "C++",
  "c++": "C++",
  cc: "C++",
  cxx: "C++",
  py: "Python",
  python: "Python",
  js: "JavaScript",
  javascript: "JavaScript",
  jsx: "JSX",
  ts: "TypeScript",
  typescript: "TypeScript",
  tsx: "TSX",
  java: "Java",
  go: "Go",
  rust: "Rust",
  rs: "Rust",
  sh: "Bash",
  bash: "Bash",
  zsh: "Zsh",
  powershell: "PowerShell",
  pwsh: "PowerShell",
  ps1: "PowerShell",
  sql: "SQL",
  json: "JSON",
  html: "HTML",
  css: "CSS",
  yaml: "YAML",
  yml: "YAML",
  md: "Markdown",
  markdown: "Markdown",
};

const PLAIN_LANGUAGES = new Set(["", "text", "txt", "plain", "plaintext", "ascii"]);

const KEYWORDS = new Set([
  "auto", "break", "case", "char", "const", "continue", "default", "do", "double",
  "else", "enum", "extern", "float", "for", "goto", "if", "inline", "int", "long",
  "register", "restrict", "return", "short", "signed", "sizeof", "static", "struct",
  "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "class",
  "namespace", "using", "public", "private", "protected", "virtual", "override",
  "template", "typename", "nullptr", "true", "false", "bool", "std", "cout", "cin",
  "endl", "new", "delete", "try", "catch", "throw", "def", "lambda", "import",
  "from", "as", "pass", "raise", "with", "yield", "async", "await", "None", "True",
  "False", "and", "or", "not", "in", "is", "elif", "function", "let", "var",
  "export", "extends", "implements", "interface", "type", "typeof", "instanceof",
  "func", "package", "defer", "select", "SELECT", "FROM", "WHERE", "JOIN", "ON",
  "GROUP", "BY", "ORDER", "LIMIT", "INSERT", "INTO", "VALUES", "UPDATE", "SET",
  "DELETE", "CREATE", "TABLE", "AS", "AND", "OR", "NOT", "NULL", "fn", "mut", "pub",
]);

const HASH_COMMENT_LANGS = new Set(["py", "python", "sh", "bash", "zsh", "powershell", "pwsh", "ps1", "yaml", "yml"]);

const TOKEN_RE =
  /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|#(?:include|define|ifdef|ifndef|endif|pragma|if|elif|else)\b|#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|<[A-Za-z0-9_./+-]+\.h(?:pp)?>|<(?:iostream|vector|string|algorithm|cmath|cstdio|cstdlib|cstring|map|set|queue|stack|memory)>|\b0[xX][0-9a-fA-F]+\b|\b\d+(?:\.\d+)?(?:[fFlLuU]+)?\b|\b[A-Za-z_]\w*(?=\s*\()|\b[A-Za-z_]\w*\b|<<|>>|==|!=|<=|>=|\*=|\+=|-=|\+\+|--|->|::|=)/g;

export function formatLanguageLabel(language: string): string {
  const key = (language || "").trim().toLowerCase();
  if (!key) return "代码";
  return LANGUAGE_LABELS[key] ?? language;
}

export function highlightCode(code: string, language: string): ReactNode {
  const lang = (language || "").trim().toLowerCase();
  if (PLAIN_LANGUAGES.has(lang)) return code;

  const isHashComment = HASH_COMMENT_LANGS.has(lang);
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let keyIdx = 0;

  TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN_RE.exec(code)) !== null) {
    const token = match[0];
    if (match.index > lastIndex) {
      nodes.push(<Fragment key={`t-${keyIdx++}`}>{code.slice(lastIndex, match.index)}</Fragment>);
    }

    let cls = "";
    if (token.startsWith("//") || token.startsWith("/*")) {
      cls = "syntax-comment";
    } else if (token.startsWith("#")) {
      if (isHashComment) {
        cls = "syntax-comment";
      } else if (/^#(?:include|define|ifdef|ifndef|endif|pragma|if|elif|else)\b/.test(token)) {
        cls = "syntax-keyword";
      }
    } else if (token.startsWith('"') || token.startsWith("'") || token.startsWith("`")) {
      cls = "syntax-string";
    } else if (token.startsWith("<") && token.endsWith(">")) {
      cls = "syntax-string";
    } else if (/^\d|^0[xX]/.test(token)) {
      cls = "syntax-number";
    } else if (/^[<=!>*+\-/:]/.test(token)) {
      cls = "syntax-operator";
    } else if (KEYWORDS.has(token)) {
      cls = "syntax-keyword";
    } else if (code[match.index + token.length] === "(" || /^\s*\(/.test(code.slice(match.index + token.length, match.index + token.length + 8))) {
      cls = "syntax-function";
    }

    if (cls) {
      nodes.push(<span key={`k-${keyIdx++}`} className={cls}>{token}</span>);
    } else {
      nodes.push(<Fragment key={`p-${keyIdx++}`}>{token}</Fragment>);
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < code.length) {
    nodes.push(<Fragment key={`e-${keyIdx}`}>{code.slice(lastIndex)}</Fragment>);
  }
  return nodes;
}
