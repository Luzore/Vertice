import type { Plan } from "../api";
import { Words } from "../privacy";
import { Empty, Panel } from "../components/ui";

/** What the AI is thinking: its reading of the market, the thesis of each idea and
 *  why the rest are not for today. */
export function ThinkingPanel({ plan }: { plan: Plan | null }) {
  const ideas = plan?.ideas ?? [];
  const withThesis = ideas.filter((idea) => idea.verdict !== "NO_HOY" && (idea.thesis || idea.notes.length));
  const rejected = ideas.filter((idea) => idea.verdict === "NO_HOY");
  const ai = plan?.ai;
  return (
    <Panel id="ia" title="Qué está pensando la IA" hint={ai ? `Analista: ${ai.label}` : undefined}>
      {plan == null ? (
        <Empty>Sin plan todavía.</Empty>
      ) : (
        <div className="space-y-4 text-[14px]">
          <div>
            <div className="label mb-1">Lectura del mercado</div>
            <p className="text-text">
              <Words>{ai?.reading ?? plan.market_reading ?? "Sin lectura."}</Words>
            </p>
            {!ai?.reading && ai?.note ? (
              <p className="mt-1 text-[13px] text-warn">
                Veredictos por reglas: <Words>{ai.note}</Words>
              </p>
            ) : null}
          </div>
          {withThesis.length > 0 ? (
            <div>
              <div className="label mb-1">Tesis por ticker</div>
              <ul className="space-y-2">
                {withThesis.map((idea) => (
                  <li key={idea.id}>
                    <span className="font-semibold text-text">{idea.ticker}</span>
                    <span className="text-muted"> · {idea.verdict.replace("_", " ")} · </span>
                    <span className="text-soft">
                      <Words>{idea.thesis ?? idea.notes.join("; ")}</Words>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {rejected.length > 0 ? (
            <div>
              <div className="label mb-1">Por qué no</div>
              <ul className="space-y-1.5">
                {rejected.map((idea) => (
                  <li key={idea.id} className="text-soft">
                    <span className="font-semibold text-text">{idea.ticker}</span>: <Words>{idea.reason ?? "sin motivo registrado"}</Words>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </Panel>
  );
}
