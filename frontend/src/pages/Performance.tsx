import { api, type Stats } from "../api";
import { useFetch } from "../live";
import * as f from "../format";
import { Money } from "../privacy";
import { Empty, Panel, Stat } from "../components/ui";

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
      <Panel id="calibracion" title="Calibración (Brier y diagrama de confiabilidad)">
        <Empty>{data.brier == null ? "Llega con la Fase 8: compara la probabilidad que dio la IA con lo que pasó de verdad." : `Brier ${data.brier.toFixed(3)}`}</Empty>
      </Panel>
    </div>
  );
}
