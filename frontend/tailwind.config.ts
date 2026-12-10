import type { Config } from "tailwindcss";
import forms from "@tailwindcss/forms";

// Cores do tema (shadcn) e de status vêm de variáveis em globals.css — nunca hex solto nas telas.
const v = (name: string) => `hsl(var(--${name}))`;

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}", "./node_modules/@tremor/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        background: v("background"),
        foreground: v("foreground"),
        card: { DEFAULT: v("card"), foreground: v("foreground") },
        muted: { DEFAULT: v("muted"), foreground: v("muted-foreground") },
        border: v("border"),
        input: v("border"),
        ring: v("ring"),
        primary: { DEFAULT: v("primary"), foreground: v("primary-foreground") },
        destructive: { DEFAULT: v("status-critico"), foreground: "#fff" },
        status: {
          ok: v("status-ok"),
          atencao: v("status-atencao"),
          critico: v("status-critico"),
          sem_dados: v("status-sem-dados"),
        },
        // Tremor lê estes nomes; apontam pras mesmas variáveis do tema.
        tremor: {
          brand: { faint: v("muted"), muted: v("muted"), subtle: v("primary"), DEFAULT: v("primary"), emphasis: v("primary"), inverted: v("background") },
          background: { muted: v("muted"), subtle: v("muted"), DEFAULT: v("card"), emphasis: v("foreground") },
          border: { DEFAULT: v("border") },
          ring: { DEFAULT: v("border") },
          content: { subtle: v("muted-foreground"), DEFAULT: v("muted-foreground"), emphasis: v("foreground"), strong: v("foreground"), inverted: v("background") },
        },
        "dark-tremor": {
          brand: { faint: v("muted"), muted: v("muted"), subtle: v("primary"), DEFAULT: v("primary"), emphasis: v("primary"), inverted: v("background") },
          background: { muted: v("muted"), subtle: v("muted"), DEFAULT: v("card"), emphasis: v("foreground") },
          border: { DEFAULT: v("border") },
          ring: { DEFAULT: v("border") },
          content: { subtle: v("muted-foreground"), DEFAULT: v("muted-foreground"), emphasis: v("foreground"), strong: v("foreground"), inverted: v("background") },
        },
      },
      borderRadius: { "tremor-small": "0.375rem", "tremor-default": "0.5rem", "tremor-full": "9999px" },
      fontSize: {
        "tremor-label": ["0.75rem", { lineHeight: "1rem" }],
        "tremor-default": ["0.875rem", { lineHeight: "1.25rem" }],
        "tremor-title": ["1.125rem", { lineHeight: "1.75rem" }],
        "tremor-metric": ["2.25rem", { lineHeight: "2.5rem" }],
      },
      boxShadow: { "tremor-card": "none", "dark-tremor-card": "none", "tremor-input": "none", "dark-tremor-input": "none" },
    },
  },
  plugins: [forms],
};
export default config;
