export function tfCanonical(text: string): string {
  const normalized = text.trim().toLowerCase();
  if (["true", "t", "对", "正确", "√", "yes", "1", "y", "对的", "是"].includes(normalized)) return "true";
  if (["false", "f", "错", "错误", "×", "no", "0", "n", "不对", "否"].includes(normalized)) return "false";
  return normalized;
}

export function verdictLabel(text: string): string {
  const key = tfCanonical(text);
  return key === "true" ? "正确" : key === "false" ? "错误" : text;
}
