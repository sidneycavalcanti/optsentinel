import type { Config } from "tailwindcss";
import forms from "@tailwindcss/forms";

// Cores do tema (shadcn) e de status vêm de variáveis em globals.css — nunca hex solto nas telas.
const v = (name: string) => `hsl(var(--${name}))`;

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}"],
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
      },
    },
  },
  plugins: [forms],
};
export default config;
