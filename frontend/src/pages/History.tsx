import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useFetch } from "../live";
import * as f from "../format";
import { Words, useMask } from "../privacy";
import { Button, Empty, Panel, Pill, inputClass } from "../components/ui";

const VERDICT_TONE = { COMPRAR: "ok", VIGILAR: "warn", NO_HOY: "neutral" } as const;

function Audit({ ideaId, onClose }: { ideaId: number; onClose: () => void }) {
  const { data, error, loading } = useFetch(() => api.audit(ideaId), [ideaId]);
  const mask = useMask();
  return (
    <Panel
      id="auditoria"
      title={data ? `Auditoría · ${data.idea.ticker} · ${f.dateLabel(data.plan_date)}` : "Auditoría"}
      hint="Todo lo que hubo detrás de la decisión: controles, dossier, respuesta de la IA y cada cambio de estado."
      aside={<Button variant="quiet" onClick={onClose}>Cerrar</Button>}
    >
      {loading ? (
        <div className="h-40 animate-pulse rounded-xl bg-deep/60" />
      ) : error || !data ? (
        <Empty>{error ?? "sin datos"}</Empty>
      ) : (
        <div className="space-y-4 text-[14px]">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={VERDICT_TONE[data.idea.verdict]}>{f.verdictLabel(data.idea.verdict)}</Pill>
            <span>{data.idea.setup ?? "sin setup"} · puntaje {data.idea.score.toFixed(0)}</span>
            {data.regime ? <span className="text-muted">· régimen {data.regime.replace("_", " ")}</span> : null}
            {data.idea.reason ? <span className="text-soft">· <Words>{data.idea.reason}</Words></span> : null}
          </div>
          <div>
            <div className="label mb-1">Controles</div>
            <ul className="grid gap-1 sm:grid-cols-2">
              {(data.idea.controls ?? []).map((control) => (
                <li key={control.id} className="flex gap-2 text-[13px]">
                  <span className={`num w-9 shrink-0 ${control.result === "fail" ? "text-loss" : control.result === "warn" ? "text-warn" : "text-gain"}`}>{control.id}</span>
                  <span className="text-soft">{mask(control.reason)}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <div className="label mb-1">Respuesta de la IA</div>
            {data.ai_call ? (
              <p className="text-[13px] text-soft">
                {data.ai_call.model} · {data.ai_call.status}
                {data.ai_call.duration_ms != null ? ` · ${(data.ai_call.duration_ms / 1000).toFixed(1)} s` : ""}
              </p>
            ) : (
              <p className="text-[13px] text-soft">Esta idea se decidió sin IA (solo reglas).</p>
            )}
            {data.ai_answer ? <pre className="num mt-1 max-h-72 overflow-auto rounded-lg bg-deep p-3 text-[12px] text-soft">{mask(JSON.stringify(data.ai_answer, null, 2))}</pre> : null}
          </div>
          {data.dossier ? (
            <details>
              <summary className="cursor-pointer text-[13px] text-soft">Dossier que leyó la IA</summary>
              <pre className="num mt-1 max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-deep p-3 text-[12px] text-soft">{mask(data.dossier)}</pre>
            </details>
          ) : null}
          <div>
            <div className="label mb-1">Cambios de estado</div>
            <ol className="space-y-1 text-[13px]">
              {data.transitions.map((t, index) => (
                <li key={index} className="flex flex-wrap gap-x-2">
                  <span className="num text-muted">{t.at_label}</span>
                  <span className="text-text">
                    {t.what}: {t.from ?? "nueva"} → {t.to}
                  </span>
                  <span className="text-muted">({t.actor === "user" ? "tú" : "sistema"})</span>
                  {t.reason ? <span className="text-soft">{mask(t.reason)}</span> : null}
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
    </Panel>
  );
}

export default function HistoryPage() {
  const [ticker, setTicker] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const { data, error, loading } = useFetch(() => api.history(query, offset), [query, offset]);
  return (
    <div className="space-y-4">
      {selected != null ? <Audit ideaId={selected} onClose={() => setSelected(null)} /> : null}
      <Panel
        id="historial"
        title="Historial"
        hint="Todas las ideas, con su dossier, la respuesta de la IA y sus controles."
        aside={
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setOffset(0);
              setQuery(ticker.trim());
            }}
          >
            <input className={`${inputClass} w-32 py-1.5`} placeholder="Ticker" value={ticker} onChange={(e) => setTicker(e.target.value)} aria-label="Filtrar por ticker" />
            <Button type="submit">Filtrar</Button>
          </form>
        }
      >
        {loading ? (
          <div className="h-40 animate-pulse rounded-xl bg-deep/60" />
        ) : error || !data ? (
          <Empty>{error ?? "sin datos"}</Empty>
        ) : data.ideas.length === 0 ? (
          <Empty>Sin ideas{query ? ` de ${query.toUpperCase()}` : ""}.</Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-[13px]">
                <thead className="text-left text-muted">
                  <tr className="border-b border-line-soft">
                    <th className="py-1.5 font-medium">Fecha</th>
                    <th className="font-medium">Ticker</th>
                    <th className="font-medium">Veredicto</th>
                    <th className="text-right font-medium">Puntaje</th>
                    <th className="text-right font-medium">Prob.</th>
                    <th className="text-right font-medium">EV</th>
                    <th className="pl-3 font-medium">Estado / motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {data.ideas.map((idea) => (
                    <tr key={idea.id} className="cursor-pointer border-b border-line-soft/60 hover:bg-raised/50" onClick={() => setSelected(idea.id)}>
                      <td className="num py-1.5 text-soft">{idea.plan_date}</td>
                      <td>
                        <Link to={`/ticker/${idea.ticker}`} onClick={(e) => e.stopPropagation()} className="font-semibold hover:text-accent">
                          {idea.ticker}
                        </Link>
                      </td>
                      <td>
                        <Pill tone={VERDICT_TONE[idea.verdict]}>{f.verdictLabel(idea.verdict)}</Pill>
                        {idea.no_ai ? <span className="ml-1 text-[11px] text-muted">sin IA</span> : null}
                      </td>
                      <td className="num text-right">{idea.score?.toFixed(0) ?? "—"}</td>
                      <td className="num text-right">{idea.probability?.toFixed(2) ?? "—"}</td>
                      <td className={`num text-right ${f.tone(idea.ev_r)}`}>{f.r(idea.ev_r)}</td>
                      <td className="max-w-[28rem] truncate pl-3 text-soft">
                        {idea.state} {idea.reason ? <>· <Words>{idea.reason}</Words></> : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex items-center justify-between text-[13px] text-muted">
              <span>
                {offset + 1}–{offset + data.ideas.length} de {data.total}
              </span>
              <span className="flex gap-2">
                <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>
                  Anteriores
                </Button>
                <Button disabled={offset + 50 >= data.total} onClick={() => setOffset(offset + 50)}>
                  Siguientes
                </Button>
              </span>
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
