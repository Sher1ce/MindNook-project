/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ground: "var(--ground)", canvas: "var(--canvas)", surface: "var(--surface)",
        line: "var(--border)", rule: "var(--rule)", control: "var(--control-border)",
        text: "var(--text)", ink: "var(--text)", muted: "var(--muted)",
        accent: "var(--accent)", "accent-ink": "var(--accent-ink)",
        positive: "var(--positive)", negative: "var(--negative)", warning: "var(--warning)",
      },
      borderRadius: { panel: "var(--radius-panel)", control: "var(--radius-control)", row: "var(--radius-row)", card: "var(--radius-panel)" },
      boxShadow: { float: "var(--shadow-float)", card: "none", toast: "var(--shadow-float)" },
      fontFamily: {
        sans: ['"Instrument Sans"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans SC"', "sans-serif"],
        serif: ['"Instrument Serif"', '"Songti SC"', "SimSun", '"Noto Serif SC"', "serif"],
      },
      transitionTimingFunction: { out: "cubic-bezier(.23,1,.32,1)", inout: "cubic-bezier(.77,0,.175,1)" },
      keyframes: {
        "fade-up": { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "panel-in": { from: { opacity: "0", transform: "translateY(6px) scale(.985)" }, to: { opacity: "1", transform: "none" } },
        "toast-in": { from: { opacity: "0", transform: "translateY(10px) scale(.985)" }, to: { opacity: "1", transform: "none" } },
      },
      animation: {
        "fade-up": "fade-up 180ms cubic-bezier(.23,1,.32,1) both",
        "fade-in": "fade-in 160ms cubic-bezier(.23,1,.32,1) both",
        "panel-in": "panel-in 220ms cubic-bezier(.23,1,.32,1) both",
        "toast-in": "toast-in 200ms cubic-bezier(.23,1,.32,1) both",
      },
    },
  },
  plugins: [],
};
