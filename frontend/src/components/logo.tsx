/** Mesmo desenho do app/icon.svg (escudo = sentinela, linha = monitoramento). */
export function Logo({ className = "h-6 w-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <rect width="64" height="64" rx="14" fill="#0e1420" />
      <path d="M32 8 L52 15 V31 C52 44 43 53 32 57 C21 53 12 44 12 31 V15 Z" fill="none" stroke="#3b82f6" strokeWidth="4" strokeLinejoin="round" />
      <path d="M18 34 H25 L29 24 L35 42 L39 30 H46" fill="none" stroke="#22c55e" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
