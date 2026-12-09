# MindNook Design System (`DESIGN.md`)

> **Visual Direction**: Anthropic / Claude-inspired Warm Academic Editorial UI — tactile rice-paper warmth, crisp serif display headlines, restrained ink hierarchy, deep forest moss-green authority (`#2f5d50`), and effortless micro-interactions.

---

## 1. Core Tokens (`paper` Default Theme)

| Token | Value | Role |
| :--- | :--- | :--- |
| `--canvas` | `#faf9f5` | Warm rice-paper app canvas |
| `--ground` | `#ffffff` | Primary card & panel surface |
| `--surface` | `#f5f0e8` | Secondary inset surface, pills, hover wells |
| `--active` | `#efe9de` | Active tab/row highlight |
| `--border` | `#e6dfd8` | Hairline structural border |
| `--rule` | `#ebe6df` | Subtle internal divider |
| `--control-border` | `#d8cfc4` | Form input & secondary button border |
| `--text` | `#141413` | Deep charcoal primary ink |
| `--muted` | `#6c6a64` | Secondary descriptive ink |
| `--accent` | `#2f5d50` | MindNook deep moss-green primary CTA & active accent |
| `--accent-ink` | `#ffffff` | Text on `--accent` |

- **5-Theme Compatibility**: All 5 themes (`paper`, `sunny`, `night`, `mist`, `cartoon`) must continue working via CSS custom properties (`--ground`, `--canvas`, `--surface`, `--border`, `--rule`, `--control-border`, `--text`, `--muted`, `--accent`, `--accent-ink`, `--active`). Never hardcode raw hex colors in TSX components.

---

## 2. Typography & Hierarchy

- **Display / Headlines**: `var(--font-display)` (`"Instrument Serif", "Songti SC", "Noto Serif SC", serif`) with tight tracking (`-0.02em`), relaxed leading (`1.15–1.25`), and restrained weight (`400–600`).
- **Body / UI Controls**: `var(--font-sans)` (`"Instrument Sans", "Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif`) at `14px–15px` (`line-height: 1.55–1.65`).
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
