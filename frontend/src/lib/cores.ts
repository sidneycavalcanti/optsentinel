/** Recharts precisa de cor como valor de atributo SVG (onde var() não funciona):
 *  lê a variável de globals.css em tempo de execução, mantendo uma única fonte de cor. */
export function cor(variavel: string): string {
  if (typeof window === "undefined") return "#888";
  const v = getComputedStyle(document.documentElement).getPropertyValue(`--${variavel}`).trim();
  return v ? `hsl(${v})` : "#888";
}
