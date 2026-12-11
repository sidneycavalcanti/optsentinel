import nextVitals from "eslint-config-next/core-web-vitals";

export default [
  ...nextVitals,
  { ignores: [".next/**", "next-env.d.ts"] },
  {
    // Regras novas do React 19 que condenam o padrão do app inteiro (carregar dados num useEffect, data "agora"
    // no relatório) e o reload completo após login/logout, que é proposital para limpar o estado.
    rules: {
      "react-hooks/set-state-in-effect": "off",
      "react-hooks/purity": "off",
      "@next/next/no-location-assign-relative-destination": "off",
    },
  },
];
