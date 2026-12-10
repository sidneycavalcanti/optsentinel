"use client";
import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Input } from "@/components/ui/input";

/** Campo de segredo: oculto por padrão, com botão para conferir o que foi digitado. */
export function Senha(props: React.ComponentProps<typeof Input>) {
  const [ver, setVer] = useState(false);
  return (
    <div className="relative">
      <Input {...props} type={ver ? "text" : "password"} autoComplete={props.autoComplete ?? "off"} className="pr-10" />
      <button
        type="button"
        onClick={() => setVer(!ver)}
        className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-muted-foreground hover:text-foreground"
        aria-label={ver ? "Ocultar" : "Mostrar"}
        title={ver ? "Ocultar" : "Mostrar"}
      >
        {ver ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  );
}
