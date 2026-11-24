import { useState } from "react";
import { api } from "../api";
import { useFetch } from "../live";
import { useMask } from "../privacy";
import { Button, Empty, Panel, Pill } from "../components/ui";

const KIND_LABEL: Record<string, string> = { estado: "Estados", alerta: "Alertas", ia: "IA", corrida: "Corridas", ajuste: "Ajustes", tarea: "Tareas" };

export default function LogPage() {
  const [kind, setKind] = useState("");
  const { data, error, loading } = useFetch(() => api.log(kind), [kind]);
  const mask = useMask();
  return (
    <Panel
      id="registro"
      title="Registro"
      hint="Lo que hizo el sistema, del más reciente al más antiguo."
      aside={
        <div className="flex flex-wrap gap-1">
          <Button variant={kind === "" ? "primary" : "ghost"} onClick={() => setKind("")}>
            Todo
          </Button>
          {(data?.kinds ?? Object.keys(KIND_LABEL)).map((item) => (
            <Button key={item} variant={kind === item ? "primary" : "ghost"} onClick={() => setKind(item)}>
              {KIND_LABEL[item] ?? item}
            </Button>
          ))}
        </div>
      }
    >
      {loading ? (
        <div className="h-40 animate-pulse rounded-xl bg-deep/60" />
      ) : error || !data ? (
        <Empty>{error ?? "sin datos"}</Empty>
      ) : data.events.length === 0 ? (
        <Empty>Sin eventos.</Empty>
      ) : (
        <ol className="divide-y divide-line-soft text-[13px]">
          {data.events.map((event, index) => (
            <li key={`${event.at}-${index}`} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-1.5">
              <span className="num w-32 shrink-0 text-muted">{event.at_label}</span>
              <Pill>{KIND_LABEL[event.kind] ?? event.kind}</Pill>
              <span className="text-[12px] text-muted">{event.actor}</span>
              <span className="min-w-0 flex-1 text-soft">{mask(event.text)}</span>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}
