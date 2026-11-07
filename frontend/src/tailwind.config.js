import baseConfig from "../tailwind.config.js";

/** @type {import('tailwindcss').Config} */
export default {
  ...baseConfig,
  theme: {
    ...baseConfig.theme,
    extend: {
      ...baseConfig.theme.extend,
      colors: {
        ...baseConfig.theme.extend.colors,
        subject: {
          blue: "var(--subject-blue)",
          purple: "var(--subject-purple)",
          teal: "var(--subject-teal)",
          ochre: "var(--subject-ochre)",
          rose: "var(--subject-rose)",
          slate: "var(--subject-slate)",
        },
        status: {
          positive: "var(--status-positive)",
          negative: "var(--status-negative)",
          warning: "var(--status-warning)",
        },
      },
    },
  },
};
