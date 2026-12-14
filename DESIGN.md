# MindNook Design System (`DESIGN.md`)

> **Visual Direction**: Anthropic / Claude-inspired Warm Academic Editorial UI — tactile rice-paper warmth (`paper` 纸墨) paired with warm obsidian dark mode (`night` 夜幕), crisp serif display headlines, restrained ink hierarchy, terracotta burnt-orange primary CTA, and effortless micro-interactions.

---

## 1. Core Tokens (`paper` Default & `night` Dark)

| Token | `paper` Value | `night` Value | Role |
| :--- | :--- | :--- | :--- |
| `--canvas` | `#faf9f5` | `#141413` | App canvas |
| `--ground` | `#ffffff` | `#1c1b19` | Primary card & panel surface |
| `--surface` | `#f4f1ea` | `#252421` | Secondary inset surface, pills, hover wells |
| `--active` | `#ece7dc` | `#2e2c28` | Active tab/row highlight |
| `--border` | `#e7e3da` | `#2c2b27` | Hairline structural border |
| `--rule` | `#ede9e1` | `#23221f` | Subtle internal divider |
| `--control-border` | `#d8d1c5` | `#3c3a34` | Form input & secondary button border |
| `--text` | `#141413` | `#f3f1eb` | Primary ink |
| `--muted` | `#69665e` | `#a8a39a` | Secondary descriptive ink |
| `--accent` | `#a64625` | `#dd7f60` | Terracotta burnt-orange primary CTA & active accent (>= 4.5:1 on surfaces & active pills) |
| `--accent-ink` | `#ffffff` | `#141413` | Text on `--accent` |

- **2-Theme Public Policy & Legacy Migration**: Only `paper` (纸墨) and `night` (夜幕) are publicly exposed in UI and `THEMES`. Legacy stored IDs (`mist`, `sunny`, `cartoon`) must migrate silently without pre-render splash flicker to `paper`. All components and embedded visualization iframes must consume CSS custom properties (`--ground`, `--canvas`, `--surface`, `--border`, `--rule`, `--control-border`, `--text`, `--muted`, `--accent`, `--accent-ink`, `--active`). Never hardcode `bg-white` or raw hex colors in TSX components.

---

## 2. Typography & Hierarchy

- **Display / Headlines**: `var(--font-display)` (`"Instrument Serif", "Songti SC", "SimSun", "Noto Serif SC", serif`) on `paper` and `var(--font-sans)` on `night`; page titles use tight tracking (`-0.02em`), relaxed leading (`1.15–1.25`). Question stems (`QuizPage`, `ExamSession`, `LessonQuiz`, `GoodQuestionsPage`) keep semantic heading roles (`<h2>`/`<h3>`) but render in `var(--font-sans)` (`max-w-[68ch]`) for bilingual & command readability.
- **Body / UI Controls / Inline Code**: `var(--font-sans)` at `14px–15px` (`line-height: 1.55–1.65`); `code`/`pre` always use monospace (`var(--font-code)`) across both themes.
- **Standalone Settings Workspace**: `/settings` renders as an independent workspace outside `<Layout>`'s app sidebar with a `"返回工作区"` navigation link, compact section directory (`204px`), and responsive `390px` drill-back (`"返回设置目录"`).
- **Numeric Precision**: All KPIs, counts, quotas, and timestamps use `font-variant-numeric: tabular-nums`.
- **Editorial Reading Width**: Long AI responses and prose blocks cap comfortably (`max-w-[68ch]` / `max-w-3xl`) for effortless scanning.

---

## 3. Motion & Tactile Craft (`emil-design-eng`)

- **Standard Curves**:
  - `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)` (entrances, collapses, hover elevations)
  - `--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1)` (sheets, drawers)
- **Rules**:
  - Only animate GPU-composited properties (`transform`, `opacity`). Never animate `width`, `height`, or `top/left` on hot paths.
  - Keep micro-interactions fast (`150ms–240ms`): tactile button press `active:scale-[0.985]`, gentle card lift (`translateY(-1px)`), subtle entrance fade+rise (`6px`).
  - **Mandatory**: Wrap all CSS transitions/animations in `@media (prefers-reduced-motion: reduce)` fallbacks.

---

## 4. Mobile-Native & Accessibility (`mobile-native` + `impeccable`)

- `-webkit-tap-highlight-color: transparent` and `touch-action: manipulation` on interactive elements.
- Zero horizontal overflow at `390px` mobile viewport; generous `min-h-dvh` safe-area breathing room.
- **Anti-Slop Guardrails**:
  - NO generic purple/neon gradients, NO pulsing glow dots, NO heavy drop-shadows (`shadow-card` stays crisp and hairline-anchored).
  - First-fold Auth screen (`AuthPage`) MUST fit cleanly in a single `1440×900` desktop viewport including the bottom ICP footer (`© 2026 MindNook | 渝ICP备2026031528号`) without clipping.
