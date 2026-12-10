export const VIZ_THEME_TOKENS = [
  "--ground",
  "--canvas",
  "--surface",
  "--border",
  "--rule",
  "--control-border",
  "--text",
  "--muted",
  "--accent",
  "--accent-ink",
  "--active",
  "--positive",
  "--negative",
  "--warning",
  "--status-positive",
  "--status-negative",
  "--status-warning",
  "--status-corrected",
  "--subject-blue",
  "--subject-purple",
  "--subject-teal",
  "--subject-ochre",
  "--subject-rose",
  "--subject-slate",
  "--radius-panel",
  "--radius-control",
  "--radius-row",
] as const;

export interface ThemeState {
  css: string;
  isDark: boolean;
  tokens: Record<string, string>;
}

export function readVizThemeState(): ThemeState {
  const style = getComputedStyle(document.documentElement);
  const tokens: Record<string, string> = {};
  for (const name of VIZ_THEME_TOKENS) {
    const val = style.getPropertyValue(name).trim();
    if (val) tokens[name] = val;
  }
  if (!tokens["--line"] && tokens["--border"]) tokens["--line"] = tokens["--border"];
  if (!tokens["--bg"] && tokens["--canvas"]) tokens["--bg"] = tokens["--canvas"];
  if (!tokens["--positive"] && tokens["--status-positive"]) tokens["--positive"] = tokens["--status-positive"];
  if (!tokens["--negative"] && tokens["--status-negative"]) tokens["--negative"] = tokens["--status-negative"];
  if (!tokens["--warn"]) tokens["--warn"] = tokens["--warning"] || tokens["--status-warning"] || "";
  if (!tokens["--warning"] && tokens["--status-warning"]) tokens["--warning"] = tokens["--status-warning"];
  if (!tokens["--radius-panel"]) tokens["--radius-panel"] = "12px";
  if (!tokens["--radius-control"]) tokens["--radius-control"] = "8px";
  if (!tokens["--radius-row"]) tokens["--radius-row"] = "8px";

  const ground = tokens["--ground"] || "#ffffff";
  const rgb = ground.match(/[a-f\d]{2}/gi)?.map((part) => parseInt(part, 16));
  const isDark = Boolean(rgb?.length === 3 && rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114 < 128);
  const vars = Object.entries(tokens).map(([k, v]) => `${k}:${v}`).join(";");
  return {
    css: `:root{color-scheme:${isDark ? "dark" : "light"};--accent-soft:color-mix(in srgb,var(--accent,#2f5d50) 14%,transparent)${vars ? ";" + vars : ""}}`,
    isDark,
    tokens,
  };
}
