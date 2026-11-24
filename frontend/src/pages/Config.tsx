import { useEffect, useState } from "react";
import { api, type ConfigView } from "../api";
import { useFetch } from "../live";
import { useMask, usePrivacy } from "../privacy";
import { Button, Empty, Panel, Pill, inputClass, useAction } from "../components/ui";

const MODES = [
  ["recommend", "Recomendar"],
  ["watch_only", "Solo vigilar"],
  ["paused", "Pausa"],
] as const;
const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = { ok: "ok", slow: "warn", stale: "bad", error: "bad", not_configured: "warn", unknown: "neutral" };
const STATUS_WORD: Record<string, string> = { ok: "funcionando", slow: "lenta", stale: "datos viejos", error: "con error", not_configured: "sin configurar", unknown: "sin consultas" };
const MONEY_FIELDS = new Set(["capital.cash_usd"]);

function Editor({ view, onSaved }: { view: ConfigView; onSaved: (next: ConfigView) => void }) {
  const { hidden } = usePrivacy();
  const initial = Object.fromEntries(view.editable.map((item) => [item.path, item.value]));
  const [values, setValues] = useState<Record<string, string | number | boolean>>(initial);
  const [saved, setSaved] = useState(false);
  const action = useAction();
  useEffect(() => setValues(Object.fromEntries(view.editable.map((item) => [item.path, item.value]))), [view]);
  const changes = Object.fromEntries(Object.entries(values).filter(([path, value]) => value !== initial[path]));
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setSaved(false);
        void action.run(async () => {
          onSaved(await api.updateConfig(changes));
          setSaved(true);
        });
      }}
    >
      <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {view.editable.map((item) => {
          const value = values[item.path];
          const masked = hidden && MONEY_FIELDS.has(item.path);
          return (
            <label key={item.path} className="flex items-center justify-between gap-3 border-b border-line-soft py-2">
              <span className="text-[14px] text-text">{item.label}</span>
              {item.path === "system.mode" ? (
                <select className={`${inputClass} w-40`} value={String(value)} onChange={(e) => setValues({ ...values, [item.path]: e.target.value })}>
                  {MODES.map(([mode, label]) => (
                    <option key={mode} value={mode}>
                      {label}
                    </option>
                  ))}
                </select>
              ) : typeof value === "boolean" ? (
                <input type="checkbox" className="size-5 accent-[#6ea8ff]" checked={value} onChange={(e) => setValues({ ...values, [item.path]: e.target.checked })} />
              ) : masked ? (
                <span className="num text-muted">•••</span>
              ) : (
                <input
                  className={`${inputClass} w-32 text-right`}
                  inputMode="decimal"
                  value={String(value)}
                  onChange={(e) => {
                    const text = e.target.value;
                    const number = Number(text.replace(",", "."));
                    setValues({ ...values, [item.path]: text === "" || Number.isNaN(number) ? text : number });
                  }}
                />
              )}
            </label>
          );
        })}
      </div>
      <div className="mt-4 flex items-center gap-3">
        <Button type="submit" variant="primary" disabled={action.busy || Object.keys(changes).length === 0}>
          {action.busy ? "Guardando…" : "Guardar cambios"}
        </Button>
        {saved ? <span className="text-[13px] text-gain">Guardado. El vigilante y el próximo plan ya usan estos valores.</span> : null}
        {action.error ? <span className="text-[13px] text-loss">{action.error}</span> : null}
      </div>
    </form>
  );
}

export default function ConfigPage() {
  const { data, error, loading } = useFetch(() => api.config(), []);
  const mask = useMask();
  const [view, setView] = useState<ConfigView | null>(null);
  const current = view ?? data;
  if (loading && !current) return <Panel id="configuracion" title="Configuración"><div className="h-40 animate-pulse rounded-xl bg-deep/60" /></Panel>;
  if (error || !current) return <Panel id="configuracion" title="Configuración"><Empty>{error ?? "sin datos"}</Empty></Panel>;
  return (
    <div className="space-y-4">
      <Panel id="configuracion" title="Configuración" hint="Lo que cambias aquí se valida igual que config/config.yaml y queda registrado.">
        <Editor view={current} onSaved={setView} />
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel id="apis" title="Estado de cada API" hint="Nunca se muestran las keys: solo si están configuradas.">
          <ul className="space-y-1.5 text-[14px]">
            {current.sources.map((source) => (
              <li key={source.source} className="flex items-center justify-between gap-3 border-b border-line-soft py-1.5">
                <span>
                  {source.label}
                  {source.critical ? <span className="ml-1 text-[12px] text-muted">crítica</span> : null}
                </span>
                <span className="flex items-center gap-2">
                  {!source.configured ? <span className="text-[12px] text-warn">falta su key en .env</span> : null}
                  <Pill tone={STATUS_TONE[source.status] ?? "neutral"} title={mask(source.message) || undefined}>
                    {STATUS_WORD[source.status] ?? source.status}
                  </Pill>
                </span>
              </li>
            ))}
            <li className="flex items-center justify-between py-1.5">
              <span>IA (Claude Code)</span>
              <span className="text-[13px] text-soft">{current.ai_login}</span>
            </li>
            <li className="flex items-center justify-between py-1.5">
              <span>Contraseña del dashboard</span>
              <Pill tone={current.password_set ? "ok" : "bad"}>{current.password_set ? "configurada" : "falta"}</Pill>
            </li>
          </ul>
        </Panel>
        <Panel id="fijos" title="Se cambian en config/config.yaml">
          <dl className="space-y-2 text-[14px]">
            {Object.entries(current.read_only).map(([label, value]) => (
              <div key={label}>
                <dt className="label">{label}</dt>
                <dd className="text-soft">{mask(value)}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      </div>
    </div>
  );
}
