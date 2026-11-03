/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      borderRadius: { card: "14px" },
      boxShadow: {
        // 唯一的一层抬升：卡片只靠阴影，不再叠加 1px 边框（避免“幽灵卡片”）
        card: "0 1px 2px rgba(15, 23, 42, 0.04), 0 10px 30px -22px rgba(15, 23, 42, 0.38)",
        // 浮层（弹窗 / 菜单）比卡片高一层
        float: "0 2px 8px rgba(15, 23, 42, 0.06), 0 28px 56px -28px rgba(15, 23, 42, 0.30)",
        toast: "0 4px 14px rgba(15, 23, 42, 0.08), 0 18px 40px -20px rgba(15, 23, 42, 0.26)",
      },
      transitionTimingFunction: {
        // 强 ease-out：进入/退出用，比内置 ease-out 更有响应感
        out: "cubic-bezier(0.23, 1, 0.32, 1)",
        inout: "cubic-bezier(0.77, 0, 0.175, 1)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "none" },
        },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "panel-in": {
          from: { opacity: "0", transform: "translateY(6px) scale(0.985)" },
          to: { opacity: "1", transform: "none" },
        },
        "toast-in": {
          from: { opacity: "0", transform: "translateY(10px) scale(0.985)" },
          to: { opacity: "1", transform: "none" },
        },
      },
      animation: {
        "fade-up": "fade-up 180ms cubic-bezier(0.23, 1, 0.32, 1) both",
        "fade-in": "fade-in 160ms ease-out both",
        "panel-in": "panel-in 220ms cubic-bezier(0.23, 1, 0.32, 1) both",
        "toast-in": "toast-in 200ms cubic-bezier(0.23, 1, 0.32, 1) both",
      },
    },
  },
  plugins: [],
};
