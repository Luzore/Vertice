import { useState } from "react";
import { api, type Lesson, type Lessons } from "../api";
import * as f from "../format";
import { Button, Dialog, Empty, Field, Panel, Pill, inputClass, useAction } from "../components/ui";
import { Words } from "../privacy";

const KIND: Record<string, string> = { pattern: "patrón", own_error: "error propio", reasoning: "razonamiento" };

const SCOPE: Record<string, string> = { setup: "setup", regime: "régimen", sector_etf: "sector" };

/** What a lesson changes once it is in force, in words. */
export function effectLabel(lesson: Lesson): string {
  const effect = lesson.effect ?? {};
  if (effect.type === "screener_weight") {
    const delta = Number(effect.delta ?? 0);
    return `${delta > 0 ? "+" : "−"}${Math.abs(delta)} puntos a «${(effect.component ?? "").replace(/_/g, " ")}» del filtro`;
  }
  if (effect.type === "control") {
    return effect.control_kind === "B" ? "control que bloquea la compra" : "control que reduce el tamaño a la mitad";
  }
  return "texto en el dossier de la IA";
}

function scopeLabel(scope: Record<string, string>): string {
  const parts = Object.entries(scope ?? {}).map(([key, value]) => `${SCOPE[key] ?? key} ${String(value).replace(/_/g, " ")}`);
  return parts.length ? parts.join(" · ") : "todas las ideas";
}

function RetireDialog({ lesson, onClose, onDone }: { lesson: Lesson; onClose: () => void; onDone: () => void }) {
  const [note, setNote] = useState("");
  const action = useAction();
  return (
    <Dialog
      title={`Retirar ${lesson.id}`}
      submitLabel="Retirarla"
      danger
      busy={action.busy}
      error={action.error}
      onClose={onClose}
      onSubmit={() => action.run(() => api.retireLesson(lesson.id, note.trim()), onDone)}
    >
      <p>Deja de influir desde el próximo Plan del día. Su historial se conserva.</p>
      <Field label="Motivo (opcional)">
        <input className={inputClass} value={note} onChange={(event) => setNote(event.target.value)} placeholder="por ejemplo: ya no me convence" />
      </Field>
    </Dialog>
  );
}

function LessonCard({ lesson, explanation, active, onChanged }: { lesson: Lesson; explanation: string; active: boolean; onChanged: () => void }) {
  const [retiring, setRetiring] = useState(false);
  const pin = useAction();
  const confidenceOk = lesson.confidence >= lesson.confidence_needed;
  return (
    <li className={`rounded-xl border p-3 ${active ? "border-gain/35 bg-gain-soft/20" : "border-warn/30 bg-warn-soft/15"}`} title={active ? undefined : explanation}>
      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        <span className="num text-muted">{lesson.id}</span>
        <Pill tone={active ? "ok" : "warn"}>{KIND[lesson.kind] ?? lesson.kind}</Pill>
        {lesson.pinned ? <Pill tone="info" title="No se retira sola aunque baje su confianza">fijada</Pill> : null}
        <span className="text-muted">propuesta {f.dateLabel(lesson.proposed_at)}</span>
        {active && lesson.activated_at ? <span className="text-muted">· confirmada {f.dateLabel(lesson.activated_at)}</span> : null}
      </div>
      <p className="mt-1.5 text-[14px] text-text">
        <Words>{lesson.statement}</Words>
      </p>
      <p className="mt-1 text-[12px] text-soft">
        Aplica a {scopeLabel(lesson.scope)} · efecto: {effectLabel(lesson)}
      </p>
      {active ? (
        <p className="num mt-1 text-[12px] text-soft">
          {lesson.cases_total} casos · confianza {lesson.confidence.toFixed(2)} · ha entrado en {lesson.decisions} decisiones
        </p>
      ) : (
        <>
          <div className="mt-2 h-1.5 rounded-full bg-line" aria-hidden="true">
            <div className="h-full rounded-full bg-warn" style={{ width: `${Math.round(lesson.progress * 100)}%` }} />
          </div>
          <p className="num mt-1 text-[12px] text-soft">
            {lesson.cases_total} de {lesson.cases_needed} casos ({lesson.cases_forward} posteriores) · confianza{" "}
            <span className={confidenceOk ? "text-gain" : "text-warn"}>{lesson.confidence.toFixed(2)}</span> de {lesson.confidence_needed.toFixed(2)}
          </p>
        </>
      )}
      <div className="mt-2 flex flex-wrap gap-2">
        {active ? (
          <Button
            variant="quiet"
            disabled={pin.busy}
            onClick={() => void pin.run(() => api.pinLesson(lesson.id, !lesson.pinned), onChanged)}
          >
            {lesson.pinned ? "Quitar fijación" : "Fijar"}
          </Button>
        ) : null}
        <Button variant="quiet" onClick={() => setRetiring(true)}>
          Retirar
        </Button>
      </div>
      {pin.error ? <p role="alert" className="mt-1 text-[12px] text-loss">{pin.error}</p> : null}
      {retiring ? (
        <RetireDialog
          lesson={lesson}
          onClose={() => setRetiring(false)}
          onDone={() => {
            setRetiring(false);
            onChanged();
          }}
        />
      ) : null}
    </li>
  );
}

export function LessonsPanel({ lessons, onChanged = () => {} }: { lessons: Lessons; onChanged?: () => void }) {
  const closed = lessons.closed ?? [];
  return (
    <Panel id="lecciones" title="Lo que va aprendiendo y lo que ha aprendido" hint="Una suposición no influye en nada hasta que la base de datos la confirma.">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <h3 className="label mb-2">Lo que va aprendiendo</h3>
          {lessons.learning.length === 0 ? (
            <Empty>Sin suposiciones todavía. La IA las propone en la revisión nocturna.</Empty>
          ) : (
            <ul className="space-y-2">
              {lessons.learning.map((lesson) => (
                <LessonCard key={lesson.id} lesson={lesson} explanation={lessons.explanation} active={false} onChanged={onChanged} />
              ))}
            </ul>
          )}
          <p className="mt-2 text-[12px] text-muted">{lessons.explanation}</p>
        </div>
        <div>
          <h3 className="label mb-2">Lo que ha aprendido</h3>
          {lessons.learned.length === 0 ? (
            <Empty>Ninguna lección confirmada todavía.</Empty>
          ) : (
            <ul className="space-y-2">
              {lessons.learned.map((lesson) => (
                <LessonCard key={lesson.id} lesson={lesson} explanation={lessons.explanation} active onChanged={onChanged} />
              ))}
            </ul>
          )}
        </div>
      </div>
      {closed.length > 0 ? (
        <details className="mt-4">
          <summary className="cursor-pointer text-[13px] text-soft">Retiradas y refutadas ({closed.length})</summary>
          <ul className="mt-2 space-y-1.5 text-[13px]">
            {closed.map((lesson) => (
              <li key={lesson.id} className="rounded-lg border border-line-soft px-3 py-2">
                <span className="num text-muted">{lesson.id}</span>{" "}
                <Pill tone="neutral">{lesson.status === "refuted" ? "refutada" : "retirada"}</Pill>{" "}
                <span className="text-text">
                  <Words>{lesson.statement}</Words>
                </span>
                <p className="mt-0.5 text-[12px] text-muted">
                  {lesson.closed_at ? `${f.dateLabel(lesson.closed_at)} · ` : ""}
                  <Words>{lesson.note}</Words>
                </p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Panel>
  );
}
