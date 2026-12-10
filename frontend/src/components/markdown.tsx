/** Markdown mínimo das respostas da IA: títulos, listas, negrito e `código`. Sem HTML cru (sem risco de XSS). */
function Inline({ t }: { t: string }) {
  return (
    <>
      {t.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) =>
        p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong>
          : p.startsWith("`") ? <code key={i} className="rounded bg-muted px-1 text-[0.9em]">{p.slice(1, -1)}</code>
          : p,
      )}
    </>
  );
}

export function Markdown({ texto }: { texto: string }) {
  return (
    <div className="space-y-1.5 text-sm leading-relaxed">
      {texto.split("\n").map((l, i) => {
        const h = l.match(/^(#{1,4})\s+(.*)/);
        if (h) return <p key={i} className={h[1].length <= 2 ? "pt-2 text-base font-semibold" : "pt-1 font-semibold"}><Inline t={h[2]} /></p>;
        const li = l.match(/^(\s*)([-*]|\d+\.)\s+(.*)/);
        if (li)
          return (
            <p key={i} className="flex gap-2" style={{ paddingLeft: `${Math.min(li[1].length, 8) * 0.5 + 0.25}rem` }}>
              <span className="shrink-0 text-muted-foreground">{/\d/.test(li[2]) ? li[2] : "•"}</span>
              <span><Inline t={li[3]} /></span>
            </p>
          );
        if (/^\s*(---|\*\*\*)\s*$/.test(l)) return <hr key={i} className="border-border" />;
        return l.trim() ? <p key={i}><Inline t={l} /></p> : <div key={i} className="h-1" />;
      })}
    </div>
  );
}
