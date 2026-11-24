import { api, type Status } from "../api";
import { Words } from "../privacy";
import { Button, useAction } from "./ui";

const STYLE = {
  ok: "border-gain/30 bg-gain-soft/60",
  warn: "border-warn/40 bg-warn-soft/70",
  bad: "border-loss/40 bg-loss-soft/70",
};
const DOT = { ok: "bg-gain", warn: "bg-warn", bad: "bg-loss" };
const BRAKES: Record<string, string> = { week: "freno semanal", drawdown: "pausa por caída" };

/** The state of the system in plain words: what it is doing and, if something is wrong, what to do. */
export function Banner({ status, onChanged }: { status: Status; onChanged: () => void }) {
  const action = useAction();
  const lifts = status.brake.active.filter((name) => name in BRAKES);
  return (
    <section data-panel="banner" aria-label="Estado del sistema" className={`rounded-2xl border px-4 py-3 sm:px-5 ${STYLE[status.tone]}`}>
      <div className="flex items-start gap-3">
        <span className={`mt-1.5 inline-block size-2.5 shrink-0 rounded-full ${DOT[status.tone]}`} />
        <div className="min-w-0 flex-1">
          <p className="text-[15px] text-text">
            <Words>{status.text}</Words>
          </p>
          {status.action ? <p className="mt-0.5 text-[14px] text-soft">Qué hacer: {status.action}</p> : null}
          {status.problems.length > 1 ? (
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[13px] text-soft">
              {status.problems.slice(1, 5).map((problem) => (
                <li key={problem}>
                  <Words>{problem}</Words>
                </li>
              ))}
            </ul>
          ) : null}
          {status.incidents.length > 0 || lifts.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {status.incidents.map((incident) => (
                <Button
                  key={incident.component}
                  disabled={action.busy}
                  onClick={() => action.run(() => api.resolveIncident(incident.component), onChanged)}
                  title={incident.message}
                >
                  Ya lo revisé: marcar como resuelto
                </Button>
              ))}
              {lifts.map((name) => (
                <Button key={name} disabled={action.busy} onClick={() => action.run(() => api.liftBrake(name), onChanged)}>
                  Reactivar compras ({BRAKES[name]})
                </Button>
              ))}
            </div>
          ) : null}
          {action.error ? <p className="mt-1 text-[13px] text-loss">{action.error}</p> : null}
        </div>
      </div>
    </section>
  );
}
