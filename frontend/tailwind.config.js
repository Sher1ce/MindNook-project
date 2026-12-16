/** @type {import('tailwindcss').Config} */
export default {
  future: { hoverOnlyWhenSupported: true },
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ground: "var(--ground)", canvas: "var(--canvas)", surface: "var(--surface)", sidebar: "var(--sidebar)",
        "right-pane": "var(--right-pane)",
        line: "var(--border)", rule: "var(--rule)", control: "var(--control-border)",
        text: "var(--text)", ink: "var(--text)", muted: "var(--muted)",
        accent: "var(--accent)", "accent-ink": "var(--accent-ink)", active: "var(--active)",
        cinnabar: "var(--cinnabar)", "cinnabar-ink": "var(--cinnabar-ink)",
        positive: "var(--positive)", negative: "var(--negative)", warning: "var(--warning)",
      },
      borderRadius: { panel: "var(--radius-panel)", control: "var(--radius-control)", row: "var(--radius-row)", card: "var(--radius-panel)" },
      boxShadow: { float: "var(--shadow-float)", card: "var(--shadow-card)", toast: "var(--shadow-float)" },
      fontFamily: {
        sans: "var(--font-sans)",
        serif: "var(--font-display)",
        display: "var(--font-display)",
        mono: "var(--font-code)",
      },
      transitionTimingFunction: { out: "cubic-bezier(.23,1,.32,1)", inout: "cubic-bezier(.77,0,.175,1)" },
      keyframes: {
        "fade-up": { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "panel-in": { from: { opacity: "0", transform: "translateY(6px) scale(.985)" }, to: { opacity: "1", transform: "none" } },
        "toast-in": { from: { opacity: "0", transform: "translateY(10px) scale(.985)" }, to: { opacity: "1", transform: "none" } },
        "bounce-in": { "0%": { opacity: "0", transform: "translateY(10px) scale(.92)" }, "60%": { opacity: "1", transform: "translateY(-3px) scale(1.02)" }, "100%": { opacity: "1", transform: "translateY(0) scale(1)" } },
        "star-pop": { "0%": { opacity: "0", transform: "translateY(6px) scale(.4) rotate(-12deg)" }, "55%": { opacity: "1", transform: "translateY(-8px) scale(1.25) rotate(8deg)" }, "100%": { opacity: "1", transform: "translateY(-14px) scale(1) rotate(0deg)" } },
        "ring-fill": { from: { "stroke-dasharray": "0 100" } },
      },
      animation: {
        "fade-up": "fade-up 180ms cubic-bezier(.23,1,.32,1) both",
        "fade-in": "fade-in 160ms cubic-bezier(.23,1,.32,1) both",
        "panel-in": "panel-in 220ms cubic-bezier(.23,1,.32,1) both",
        "toast-in": "toast-in 200ms cubic-bezier(.23,1,.32,1) both",
        "bounce-in": "bounce-in 320ms cubic-bezier(.23,1,.32,1) both",
        "star-pop": "star-pop 720ms cubic-bezier(.23,1,.32,1) both",
        "ring-fill": "ring-fill 700ms cubic-bezier(.23,1,.32,1) both",
      },
    },
  },
  plugins: [],
};
