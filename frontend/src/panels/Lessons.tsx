import type { Lesson } from "../api";
import * as f from "../format";
import { Empty, Panel, Pill } from "../components/ui";

const KIND: Record<string, string> = { pattern: "patrón", own_error: "error propio", reasoning: "razonamiento" };

function LessonCard({ lesson, explanation, active }: { lesson: Lesson; explanation: string; active: boolean }) {
  const confidenceOk = lesson.confidence >= lesson.confidence_needed;
  return (
    <li className={`rounded-xl border p-3 ${active ? "border-gain/35 bg-gain-soft/20" : "border-warn/30 bg-warn-soft/15"}`} title={active ? undefined : explanation}>
      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        <span className="num text-muted">{lesson.id}</span>
        <Pill tone={active ? "ok" : "warn"}>{KIND[lesson.kind] ?? lesson.kind}</Pill>
        <span className="text-muted">propuesta {f.dateLabel(lesson.proposed_at)}</span>
        {active && lesson.activated_at ? <span className="text-muted">· confirmada {f.dateLabel(lesson.activated_at)}</span> : null}
      </div>
      <p className="mt-1.5 text-[14px] text-text">{lesson.statement}</p>
      {active ? (
        <p className="mt-1 text-[12px] text-soft">Ha entrado en {lesson.decisions} decisiones.</p>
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
    </li>
  );
}

export function LessonsPanel({ lessons }: { lessons: { learning: Lesson[]; learned: Lesson[]; explanation: string } }) {
  return (
    <Panel id="lecciones" title="Lo que va aprendiendo y lo que ha aprendido" hint="Una suposición no influye en nada hasta que la base de datos la confirma.">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <h3 className="label mb-2">Lo que va aprendiendo</h3>
          {lessons.learning.length === 0 ? (
            <Empty>Sin suposiciones todavía. Aparecen tras la revisión nocturna (Fase 8).</Empty>
          ) : (
            <ul className="space-y-2">
              {lessons.learning.map((lesson) => (
                <LessonCard key={lesson.id} lesson={lesson} explanation={lessons.explanation} active={false} />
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
                <LessonCard key={lesson.id} lesson={lesson} explanation={lessons.explanation} active />
              ))}
            </ul>
          )}
        </div>
      </div>
    </Panel>
  );
}
