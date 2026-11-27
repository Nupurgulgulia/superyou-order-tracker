/** Tailwind theme mirrors src/styles/brand.css. Colours and fonts are only
 *  ever referenced through these tokens (no hex values in components). */
const v = (name) => `var(--${name})`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          primary: v("brand-primary"),
          strong: v("brand-primary-strong"),
          secondary: v("brand-secondary"),
          accent: v("brand-accent"),
          tint: v("brand-tint"),
        },
        ink: { DEFAULT: v("ink"), muted: v("ink-muted"), inverse: v("ink-inverse") },
        surface: { DEFAULT: v("surface"), alt: v("surface-alt") },
        line: v("line"),
        status: {
          ok: v("status-on-track"), "ok-bg": v("status-on-track-bg"),
          risk: v("status-at-risk"), "risk-bg": v("status-at-risk-bg"),
          lost: v("status-lost"), "lost-bg": v("status-lost-bg"),
          pending: v("status-pending"), "pending-bg": v("status-pending-bg"),
          neutral: v("status-neutral"), "neutral-bg": v("status-neutral-bg"),
        },
        focus: v("focus-ring"),
      },
      fontFamily: { heading: v("font-heading"), body: v("font-body") },
      borderRadius: { card: v("radius-card"), pill: "999px" },
    },
  },
  plugins: [],
};
