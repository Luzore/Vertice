import { lazy, Suspense, useState } from "react";
import { Link } from "react-router-dom";
import { api, type MissedIdea, type Performance, type ReliabilityBand, type Stats } from "../api";
import { useFetch } from "../live";
import * as f from "../format";
import { Money, Words } from "../privacy";
import { Empty, Panel, Pill, Stat } from "../components/ui";

function StatsRow({ label, stats }: { label: string; stats: Stats }) {
  return (
    <tr className="border-b border-line-soft/60">
      <th className="py-1.5 pr-3 text-left font-medium text-text">{label}</th>
      <td className="num text-right">{stats.count}</td>
      <td className="num text-right">{f.plainPct(stats.win_rate_pct)}</td>
      <td className={`num text-right ${f.tone(stats.expectancy_r)}`}>{f.r(stats.expectancy_r)}</td>
      <td className="num text-right">{stats.profit_factor == null ? "—" : stats.profit_factor.toFixed(2)}</td>
      <td className={`text-right ${f.tone(stats.net_usd)}`}>
        <Money value={stats.net_usd} signed />
      </td>
      <td className="num text-right text-soft">{stats.avg_cost_r == null ? "—" : `${stats.avg_cost_r.toFixed(2)}R`}</td>
    </tr>
  );
}

function StatsTable({ rows }: { rows: [string, Stats][] }) {
  if (rows.length === 0) return <Empty>Sin operaciones cerradas todavía.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-[13px]">
        <thead className="text-muted">
          <tr className="border-b border-line-soft">
            <th className="py-1.5 text-left font-medium">Grupo</th>
            <th className="text-right font-medium">Operaciones</th>
            <th className="text-right font-medium">Acierto</th>
            <th className="text-right font-medium">Expectativa</th>
            <th className="text-right font-medium">Profit factor</th>
            <th className="text-right font-medium">Neto</th>
            <th className="text-right font-medium">Costo/op</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, stats]) => (
            <StatsRow key={label} label={label} stats={stats} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

// The capital curve against SPY, the same one as the main view.
const EquityPanel = lazy(() => import("../panels/Equity"));

const SIZE = 240;
const LEFT = 50; // room for the tick labels and the axis title
const RIGHT = 12;
const TOP = 12;
const BOTTOM = 40;
const sx = (value: number) => LEFT + value * (SIZE - LEFT - RIGHT);
const sy = (value: number) => SIZE - BOTTOM - value * (SIZE - BOTTOM - TOP);

/** Probability the AI gave (x) against how often it happened (y), one dot per band. */
function ReliabilityDiagram({ bands }: { bands: ReliabilityBand[] }) {
  const [hover, setHover] = useState<ReliabilityBand | null>(null);
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  return (
    <figure className="min-w-0">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="w-full max-w-[320px]" role="img" aria-label="Diagrama de confiabilidad: probabilidad que dio la IA contra lo que pasó">
        {ticks.map((tick) => (
          <g key={tick} className="text-muted">
            <line x1={sx(0)} x2={sx(1)} y1={sy(tick)} y2={sy(tick)} stroke="var(--color-line-soft)" strokeWidth={1} />
            <text x={LEFT - 6} y={sy(tick) + 3} textAnchor="end" fontSize={9} fill="currentColor">{`${tick * 100}%`}</text>
            <text x={sx(tick)} y={sy(0) + 14} textAnchor="middle" fontSize={9} fill="currentColor">{`${tick * 100}%`}</text>
          </g>
        ))}
        <line x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(1)} stroke="var(--color-muted)" strokeWidth={1.5} strokeDasharray="4 4" />
        <text x={sx(0.62)} y={sy(0.9)} textAnchor="end" fontSize={9} fill="var(--color-muted)">calibración perfecta</text>
        {bands.length > 1 ? (
          <polyline
            points={bands.map((b) => `${sx(b.predicted)},${sy(b.observed)}`).join(" ")}
            fill="none"
            stroke="var(--color-accent)"
            strokeWidth={2}
            strokeLinejoin="round"
          />
        ) : null}
        {bands.map((band) => (
          <g key={band.band} onMouseEnter={() => setHover(band)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(band)} onBlur={() => setHover(null)} tabIndex={0}>
            <circle cx={sx(band.predicted)} cy={sy(band.observed)} r={14} fill="transparent" />
            <circle cx={sx(band.predicted)} cy={sy(band.observed)} r={5} fill="var(--color-accent)" stroke="var(--color-panel)" strokeWidth={2} />
          </g>
        ))}
        <text x={sx(0.5)} y={SIZE - 8} textAnchor="middle" fontSize={10} fill="var(--color-soft)">probabilidad que dio la IA</text>
        <text x={10} y={sy(0.5)} textAnchor="middle" fontSize={10} fill="var(--color-soft)" transform={`rotate(-90 10 ${sy(0.5)})`}>lo que pasó</text>
      </svg>
      <figcaption className="num min-h-5 text-[12px] text-soft" aria-live="polite">
        {hover
          ? `Tramo ${hover.band}: ${hover.count} ideas · dijo ${f.plainPct(hover.predicted * 100)} · pasó ${f.plainPct(hover.observed * 100)}`
          : "Encima de la diagonal, la IA se quedó corta; debajo, fue optimista."}
      </figcaption>
    </figure>
  );
}

function CalibrationPanel({ data }: { data: Performance }) {
  const method =
    data.calibration_method === "isotonic"
      ? "isotónica (se re-entrena cada semana)"
      : `p encogida hacia 50% hasta tener ${data.calibration_needed} resultados`;
  return (
    <Panel id="calibracion" title="Calibración de la IA" hint="Compara la probabilidad que dio la IA de tocar el objetivo antes que el stop con lo que pasó. Cuentan reales y sombras.">
      {data.brier == null ? (
        <Empty>Todavía no hay ideas con probabilidad de la IA y resultado. Aparecen tras la revisión nocturna.</Empty>
      ) : (
        <div className="grid gap-6 md:grid-cols-[minmax(0,320px)_1fr]">
          <ReliabilityDiagram bands={data.reliability} />
          <div className="min-w-0 space-y-3">
            <div className="grid grid-cols-2 gap-4">
              <Stat label="Brier" title="Promedio de (p − resultado)². Menor es mejor; decir siempre 50% da 0.250">
                {data.brier.toFixed(3)}
              </Stat>
              <Stat label="Resultados">{data.calibration_samples}</Stat>
            </div>
            <p className="text-[13px] text-soft">
              {data.brier < 0.25 ? "Mejor" : "Peor"} que decir siempre 50% (0.250).
            </p>
            <p className="text-[13px] text-soft">Calibración que usa el tamaño de posición: {method}.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <caption className="sr-only">Tabla del diagrama de confiabilidad</caption>
                <thead className="text-muted">
                  <tr className="border-b border-line-soft">
                    <th className="py-1.5 text-left font-medium">Tramo</th>
                    <th className="text-right font-medium">Ideas</th>
                    <th className="text-right font-medium">Dijo la IA</th>
                    <th className="text-right font-medium">Pasó</th>
                  </tr>
                </thead>
                <tbody>
                  {data.reliability.map((band) => (
                    <tr key={band.band} className="border-b border-line-soft/60">
                      <th className="num py-1.5 text-left font-medium text-text">{band.band}</th>
                      <td className="num text-right">{band.count}</td>
                      <td className="num text-right">{f.plainPct(band.predicted * 100)}</td>
                      <td className="num text-right">{f.plainPct(band.observed * 100)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}

function MissedPanel({ missed }: { missed: MissedIdea[] }) {
  return (
    <Panel id="perdidas" title="Oportunidades perdidas" hint="Ideas NO HOY de los últimos 30 días que habrían llegado a +2R. No es un error en sí: sirve para revisar si un control es demasiado estricto.">
      {missed.length === 0 ? (
        <Empty>Ninguna idea rechazada llegó a +2R en los últimos 30 días.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-muted">
              <tr className="border-b border-line-soft">
                <th className="py-1.5 pr-3 text-left font-medium">Día</th>
                <th className="pr-3 text-left font-medium">Ticker</th>
                <th className="pr-3 text-left font-medium">Setup</th>
                <th className="whitespace-nowrap text-right font-medium">Llegó a</th>
                <th className="pl-3 text-left font-medium">Por qué no</th>
              </tr>
            </thead>
            <tbody>
              {missed.map((idea) => (
                <tr key={idea.idea_id} className="border-b border-line-soft/60 align-top">
                  <td className="num whitespace-nowrap py-1.5 pr-3 text-soft">{f.dateLabel(idea.plan_date)}</td>
                  <td className="pr-3 font-medium">
                    <Link to={`/ticker/${idea.ticker}`} className="text-accent hover:underline">{idea.ticker}</Link>
                  </td>
                  <td className="pr-3 text-soft">{idea.setup ?? "—"}</td>
                  <td className="num text-right text-gain">{f.r(idea.best_r)}</td>
                  <td className="pl-3 text-soft">{idea.reason ? <Words>{idea.reason}</Words> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function GatePanel() {
  const { data, error, loading } = useFetch(() => api.gate(), []);
  const hint =
    "Después de al menos 4 semanas siguiendo las ideas sin dinero real, todas deben cumplirse. Los umbrales son fijos: no se relajan si los números decepcionan.";
  if (loading) return <Panel id="puerta" title="Puerta para dinero real" hint={hint}><div className="h-32 animate-pulse rounded-xl bg-deep/60" /></Panel>;
  if (error || !data) return <Panel id="puerta" title="Puerta para dinero real" hint={hint}><Empty>{error ?? "sin datos"}</Empty></Panel>;
  return (
    <Panel
      id="puerta"
      title="Puerta para dinero real"
      hint={hint}
      aside={<Pill tone={data.open ? "ok" : "warn"}>{data.open ? "abierta" : `${data.met} de ${data.total}`}</Pill>}
    >
      <ul className="divide-y divide-line-soft/60">
        {data.criteria.map((c) => (
          <li key={c.key} className="flex items-start gap-3 py-2">
            <span aria-hidden="true" className={`mt-0.5 w-4 text-center font-semibold ${c.passed ? "text-gain" : "text-loss"}`}>
              {c.passed ? "✓" : "✗"}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className="font-medium">
                  {c.label}
                  <span className="sr-only">{c.passed ? ": se cumple" : ": no se cumple"}</span>
                </span>
                <span className="text-[12px] text-muted">necesita {c.needed}</span>
              </div>
              <div className="num text-[13px] text-soft"><Words>{c.value}</Words></div>
              {c.note ? <div className="text-[12px] text-muted"><Words>{c.note}</Words></div> : null}
            </div>
          </li>
        ))}
      </ul>
      <p className={`mt-3 text-[14px] ${data.open ? "text-gain" : "text-text"}`}>{data.verdict}</p>
      <details className="mt-3">
        <summary className="cursor-pointer text-[13px] text-accent">Reporte honesto contra SPY</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px] text-soft">
          {data.report.map((line, i) => (
            <li key={i}><Words>{line}</Words></li>
          ))}
        </ul>
      </details>
    </Panel>
  );
}

export default function PerformancePage() {
  const { data, error, loading } = useFetch(() => api.performance(), []);
  if (loading) return <Panel id="rendimiento" title="Rendimiento"><div className="h-40 animate-pulse rounded-xl bg-deep/60" /></Panel>;
  if (error || !data) return <Panel id="rendimiento" title="Rendimiento"><Empty>{error ?? "sin datos"}</Empty></Panel>;
  const vsSpy = data.return_pct.real != null && data.return_pct.spy != null ? data.return_pct.real - data.return_pct.spy : null;
  return (
    <div className="space-y-4">
      <Panel id="rendimiento" title="Rendimiento" hint="Todo medido contra SPY y contra las sombras (las ideas que no compraste).">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-7">
          <Stat label="Acierto">{f.plainPct(data.all.win_rate_pct)}</Stat>
          <Stat label="Expectativa">{f.r(data.all.expectancy_r)}</Stat>
          <Stat label="Profit factor">{data.all.profit_factor == null ? "—" : data.all.profit_factor.toFixed(2)}</Stat>
          <Stat label="Caída máxima">{data.max_drawdown_pct == null ? "—" : `${data.max_drawdown_pct.toFixed(1)}%`}</Stat>
          <Stat label="Tu cuenta">{f.pct(data.return_pct.real, 2)}</Stat>
          <Stat label="SPY">{f.pct(data.return_pct.spy, 2)}</Stat>
          <Stat label="Contra SPY">
            <span className={f.tone(vsSpy)}>{vsSpy == null ? "—" : `${f.pct(vsSpy, 2)}`}</span>
          </Stat>
        </div>
        <p className="mt-3 text-[13px] text-muted">{data.note}</p>
      </Panel>
      <GatePanel />
      <Suspense fallback={<Panel id="curva" title="Curva de capital"><div className="h-64 animate-pulse rounded-xl bg-deep/60" /></Panel>}>
        <EquityPanel version="rendimiento" />
      </Suspense>
      <Panel id="seguidas" title="Ideas seguidas contra no seguidas">
        <StatsTable rows={[["Todas", data.all], ["Seguidas (reales)", data.followed], ["No seguidas (sombras)", data.not_followed]].filter(([, s]) => (s as Stats).count > 0) as [string, Stats][]} />
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel id="por-setup" title="Por setup">
          <StatsTable rows={Object.entries(data.by_setup)} />
        </Panel>
        <Panel id="por-regimen" title="Por régimen">
          <StatsTable rows={Object.entries(data.by_regime)} />
        </Panel>
      </div>
      <CalibrationPanel data={data} />
      <MissedPanel missed={data.missed ?? []} />
    </div>
  );
}
