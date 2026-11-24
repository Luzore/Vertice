import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type Explanation, type Idea, type Plan } from "../api";
import * as f from "../format";
import { Money, Price, Qty, Words, usePrivacy } from "../privacy";
import { Button, Dialog, Empty, Field, Panel, Pill, inputClass, parseNumber, useAction } from "../components/ui";

const DECLINE_REASONS = ["sin efectivo", "no me convenció", "llegué tarde", "otro"];
const VERDICT_TONE = { COMPRAR: "ok", VIGILAR: "warn", NO_HOY: "neutral" } as const;
const STATE_LABEL: Record<string, string> = {
  BOUGHT: "La compraste",
  DECLINED: "No la compraste",
  SHADOW: "Se sigue como sombra",
  EXPIRED: "Sin respuesta",
  NOT_FILLABLE: "No ejecutable",
};
const COMPONENTS: Record<string, string> = {
  tendencia: "Tendencia",
  momentum: "Momentum",
  volumen: "Volumen",
  volatilidad: "Volatilidad",
  catalizador: "Catalizador",
  calidad_setup: "Calidad del setup",
};

function BoughtDialog({ idea, onClose, onDone }: { idea: Idea; onClose: () => void; onDone: () => void }) {
  const { hidden } = usePrivacy();
  const middle = idea.entry.min != null && idea.entry.max != null ? (idea.entry.min + idea.entry.max) / 2 : 0;
  const [priceText, setPriceText] = useState(middle ? middle.toFixed(2) : "");
  const [qtyText, setQtyText] = useState(!hidden && idea.shares ? f.qty(idea.shares) : "");
  const [commission, setCommission] = useState("");
  const action = useAction();
  return (
    <Dialog
      title={`La compré: ${idea.ticker}`}
      submitLabel="Registrar la compra"
      busy={action.busy}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.run(
          () =>
            api.bought(idea.id, {
              price: parseNumber(priceText),
              qty: parseNumber(qtyText),
              commission: commission ? parseNumber(commission) : 0,
            }),
          onDone,
        )
      }
    >
      <p>
        Anota lo que compraste en tu casa de bolsa. Con tu precio real se recalcula el riesgo (R). El
        sistema nunca compra por ti.
      </p>
      <Field label="Precio promedio al que compraste" hint={`Zona del plan: ${f.price(idea.entry.min)}–${f.price(idea.entry.max)} · stop ${f.price(idea.stop)}`}>
        <input className={inputClass} inputMode="decimal" value={priceText} onChange={(e) => setPriceText(e.target.value)} required autoFocus />
      </Field>
      <Field label="Acciones compradas" hint={!hidden && idea.shares ? `El plan sugería ${f.qty(idea.shares)}.` : undefined}>
        <input className={inputClass} inputMode="decimal" value={qtyText} onChange={(e) => setQtyText(e.target.value)} required />
      </Field>
      <Field label="Comisión pagada (opcional)" hint="Con IVA, en dólares. La hora se registra ahora.">
        <input className={inputClass} inputMode="decimal" value={commission} onChange={(e) => setCommission(e.target.value)} />
      </Field>
    </Dialog>
  );
}

function ScoreBar({ breakdown }: { breakdown: Record<string, number> }) {
  const parts = Object.entries(breakdown);
  return (
    <ul className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1 text-[12px] sm:grid-cols-3">
      {parts.map(([name, points]) => (
        <li key={name} className="flex justify-between gap-2 text-soft">
          <span className="truncate">{COMPONENTS[name] ?? name.replace(/_/g, " ")}</span>
          <span className={`num ${points < 0 ? "text-loss" : "text-text"}`}>{points > 0 ? `+${points.toFixed(0)}` : points.toFixed(0)}</span>
        </li>
      ))}
    </ul>
  );
}

function IdeaCard({ idea, capital, onChanged }: { idea: Idea; capital: number; onChanged: () => void }) {
  const [buying, setBuying] = useState(false);
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState(DECLINE_REASONS[0]);
  const [open, setOpen] = useState(idea.verdict === "COMPRAR");
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const action = useAction();
  const explain = useAction();
  const answered = idea.state !== "PROPOSED";
  const buyable = idea.verdict === "COMPRAR" && !answered;
  const hasLevels = idea.stop != null && idea.targets != null && idea.entry.min != null;
  const share = idea.amount_usd && capital > 0 ? (100 * idea.amount_usd) / capital : null;

  return (
    <article
      data-idea={idea.ticker}
      className={`rounded-xl border p-4 ${idea.verdict === "COMPRAR" ? "border-gain/35 bg-gain-soft/25" : idea.verdict === "VIGILAR" ? "border-warn/30 bg-warn-soft/20" : "border-line bg-deep/60"}`}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Pill tone={VERDICT_TONE[idea.verdict]}>{f.verdictLabel(idea.verdict)}</Pill>
        <Link to={`/ticker/${idea.ticker}`} className="text-[18px] font-semibold tracking-tight hover:text-accent" title="Ver la gráfica">
          {idea.ticker}
        </Link>
        <span className="min-w-0 truncate text-[14px] text-soft">{idea.name}</span>
        <span className="ml-auto flex flex-wrap items-center gap-2 text-[13px] text-soft">
          {idea.sector_etf ? <span title="ETF del sector">{idea.sector_etf}</span> : null}
          <span>{idea.setup ?? "sin setup"}</span>
          <span className="num text-text" title="Puntaje de 0 a 100">
            {idea.score.toFixed(0)} pts
          </span>
          {idea.probability != null ? (
            <span className="num text-text" title="Probabilidad de tocar el objetivo 1 antes que el stop">
              prob. {idea.probability.toFixed(2)}
            </span>
          ) : idea.no_ai ? (
            <Pill title="Veredicto por reglas, sin IA">sin IA</Pill>
          ) : null}
          {answered ? <Pill tone="info">{STATE_LABEL[idea.state] ?? idea.state}</Pill> : null}
        </span>
      </div>

      {idea.reason ? (
        <p className="mt-2 text-[14px] text-soft">
          <span className="text-muted">{idea.verdict === "NO_HOY" ? "Motivo: " : "Pendiente: "}</span>
          <Words>{idea.reason}</Words>
        </p>
      ) : null}
      {idea.watch_trigger && idea.verdict === "VIGILAR" ? (
        <p className="mt-1 text-[14px] text-soft">
          <span className="text-muted">Se activa si: </span>
          <Words>{idea.watch_trigger}</Words>
        </p>
      ) : null}

      {hasLevels && idea.verdict !== "NO_HOY" ? (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[14px] sm:grid-cols-4">
          <div>
            <dt className="label">Entrada (límite)</dt>
            <dd>
              <Price value={idea.entry.min} />–<Price value={idea.entry.max} />
            </dd>
            <dd className="text-[12px] text-muted">
              no perseguir sobre <Price value={idea.entry.no_chase_above} />
            </dd>
          </div>
          <div>
            <dt className="label">Stop (−1R)</dt>
            <dd className="text-loss">
              <Price value={idea.stop} />
            </dd>
          </div>
          <div>
            <dt className="label">Objetivos</dt>
            <dd className="text-gain">
              {(idea.targets ?? []).map((target, index) => (
                <span key={target} className="mr-2 inline-block">
                  <Price value={target} />
                  {idea.targets_r?.[index] != null ? <span className="num ml-1 text-[12px] text-muted">+{idea.targets_r[index].toFixed(1)}R</span> : null}
                </span>
              ))}
            </dd>
          </div>
          <div>
            <dt className="label">Expectativa</dt>
            <dd className={`num ${f.tone(idea.ev_r)}`} title="Valor esperado después de comisiones, IVA y deslizamiento">
              {f.r(idea.ev_r)}
            </dd>
          </div>
          {idea.verdict === "COMPRAR" ? (
            <div className="col-span-2 sm:col-span-4">
              <dt className="label">Tamaño sugerido</dt>
              <dd>
                <Qty value={idea.shares} /> <span className="text-muted">acciones ≈</span> <Money value={idea.amount_usd} digits={0} />
                {share != null ? <span className="num text-muted"> ({share.toFixed(0)}% del capital)</span> : null}
                <span className="text-muted"> · riesgo </span>
                <Money value={idea.risk_usd} digits={0} />
                {idea.limited_by ? <span className="text-[12px] text-muted"> · limitado por {idea.limited_by}</span> : null}
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}

      {open ? (
        <div className="mt-3 space-y-2 border-t border-line-soft pt-3 text-[14px]">
          {idea.thesis ? (
            <p>
              <span className="text-muted">Tesis: </span>
              <Words>{idea.thesis}</Words>
            </p>
          ) : null}
          {idea.notes.length > 0 ? (
            <p>
              <span className="text-muted">Por qué: </span>
              <Words>{idea.notes.join("; ")}</Words>
            </p>
          ) : null}
          {idea.reasons.length > 0 ? (
            <ul className="list-disc space-y-0.5 pl-5 text-soft">
              {idea.reasons.map((item) => (
                <li key={item}>
                  <Words>{item}</Words>
                </li>
              ))}
            </ul>
          ) : null}
          {idea.risks.length > 0 ? (
            <div>
              <span className="text-muted">Riesgos:</span>
              <ul className="list-disc space-y-0.5 pl-5 text-soft">
                {idea.risks.map((item) => (
                  <li key={item}>
                    <Words>{item}</Words>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {idea.invalidation ? (
            <p>
              <span className="text-muted">Se invalida si: </span>
              <Words>{idea.invalidation}</Words>
            </p>
          ) : null}
          {idea.warnings.length > 0 ? (
            <p className="text-warn">
              Avisos: <Words>{idea.warnings.join("; ")}</Words>
            </p>
          ) : null}
          {idea.corrections.length > 0 ? (
            <p className="text-[13px] text-muted">
              Corregido por el código: <Words>{idea.corrections.join("; ")}</Words>
            </p>
          ) : null}
          {idea.lessons_applied.length > 0 ? <p className="text-[13px] text-muted">Lecciones aplicadas: {idea.lessons_applied.join(", ")}</p> : null}
          {idea.breakdown ? (
            <div>
              <span className="text-muted">Desglose del puntaje</span>
              <ScoreBar breakdown={idea.breakdown} />
            </div>
          ) : null}
          {explanation ? (
            <div className="rounded-lg border border-accent/30 bg-accent-soft/25 p-3">
              {explanation.available ? (
                <>
                  <p className="text-text">
                    <Words>{explanation.explicacion}</Words>
                  </p>
                  {explanation.conceptos?.length ? (
                    <dl className="mt-2 space-y-1 text-[13px]">
                      {explanation.conceptos.map((concept) => (
                        <div key={concept.termino}>
                          <dt className="inline font-semibold text-text">{concept.termino}: </dt>
                          <dd className="inline text-soft">
                            <Words>{concept.significado}</Words>
                          </dd>
                        </div>
                      ))}
                    </dl>
                  ) : null}
                  {explanation.que_vigilar?.length ? (
                    <p className="mt-2 text-[13px] text-soft">
                      Qué vigilar: <Words>{explanation.que_vigilar.join("; ")}</Words>
                    </p>
                  ) : null}
                </>
              ) : (
                <p className="text-soft">La IA no pudo explicarla ahora: {explanation.reason}</p>
              )}
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {buyable ? (
          <>
            <Button variant="primary" onClick={() => setBuying(true)}>
              La compré
            </Button>
            <Button onClick={() => setDeclining(true)}>No la compré</Button>
          </>
        ) : null}
        <Button variant="quiet" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
          {open ? "Ocultar detalle" : "Ver detalle"}
        </Button>
        <Button
          variant="quiet"
          disabled={explain.busy}
          title="Pide a la IA una explicación más didáctica (gasta una consulta)"
          onClick={() => {
            setOpen(true);
            void explain.run(async () => setExplanation(await api.explain(idea.id)));
          }}
        >
          {explain.busy ? "Preguntando…" : "Explícame"}
        </Button>
        {explain.error ? <span className="text-[13px] text-loss">{explain.error}</span> : null}
      </div>

      {buying ? (
        <BoughtDialog
          idea={idea}
          onClose={() => setBuying(false)}
          onDone={() => {
            setBuying(false);
            onChanged();
          }}
        />
      ) : null}
      {declining ? (
        <Dialog
          title={`No la compré: ${idea.ticker}`}
          submitLabel="Registrar"
          busy={action.busy}
          error={action.error}
          onClose={() => setDeclining(false)}
          onSubmit={() =>
            action.run(
              () => api.declined(idea.id, reason),
              () => {
                setDeclining(false);
                onChanged();
              },
            )
          }
        >
          <p>Al cierre se sigue como sombra (compra virtual) si el precio tocó la zona de entrada, para medir si la idea funcionaba.</p>
          <Field label="Motivo">
            <select className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)}>
              {DECLINE_REASONS.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </Field>
        </Dialog>
      ) : null}
    </article>
  );
}

export function PlanPanel({ plan, capital, onChanged }: { plan: Plan | null; capital: number; onChanged: () => void }) {
  if (plan == null) {
    return (
      <Panel id="plan" title="Plan del día">
        <Empty>Todavía no hay ningún plan. Sale a las 9:00 de Nueva York en días de mercado.</Empty>
      </Panel>
    );
  }
  const buys = plan.ideas.filter((idea) => idea.verdict === "COMPRAR").length;
  return (
    <Panel
      id="plan"
      title="Plan del día"
      hint={`${f.dateLabel(plan.plan_date)} · régimen ${plan.regime.replace("_", " ")} · publicado ${plan.published_at_label}`}
      aside={
        <>
          {plan.stale ? <Pill tone="warn">plan anterior: hoy no hay uno nuevo</Pill> : null}
          <span>
            {buys} para comprar · {plan.ideas.length} ideas
          </span>
        </>
      }
    >
      {buys === 0 ? (
        <p className="mb-3 rounded-lg border border-line bg-deep/60 px-3 py-2 text-[14px] text-soft">
          Hoy no hay ninguna idea en COMPRAR: ninguna supera todos los controles. No comprar también es una decisión.
        </p>
      ) : null}
      <div className="space-y-3">
        {plan.ideas.map((idea) => (
          <IdeaCard key={idea.id} idea={idea} capital={capital} onChanged={onChanged} />
        ))}
      </div>
      {plan.rotations?.length ? (
        <ul className="mt-3 space-y-1 text-[14px] text-soft">
          {plan.rotations.map((rotation) => (
            <li key={rotation.text} className="rounded-lg border border-accent/30 bg-accent-soft/20 px-3 py-2">
              <span className="text-accent">Rotación propuesta: </span>
              <Words>{rotation.text}</Words>
            </li>
          ))}
        </ul>
      ) : null}
      {buys > 0 ? (
        <p className="mt-3 text-[13px] text-muted">
          Cómo entrar: orden límite dentro de la zona, nunca a mercado; no entres en los primeros 15 minutos; si puedes, deja también la orden stop en el precio indicado.
        </p>
      ) : null}
    </Panel>
  );
}
