import { Link } from "react-router-dom";
import type { ClosedTrade } from "../api";
import * as f from "../format";
import { Money } from "../privacy";
import { Empty, Panel, Pill } from "../components/ui";

export function ClosedPanel({ trades }: { trades: ClosedTrade[] }) {
  return (
    <Panel id="cerradas" title="Operaciones cerradas" hint="Reales y sombras, con su resultado después de comisiones.">
      {trades.length === 0 ? (
        <Empty>Todavía no hay operaciones cerradas.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-left text-muted">
              <tr className="border-b border-line-soft">
                <th className="py-1.5 font-medium">Cierre</th>
                <th className="font-medium">Ticker</th>
                <th className="text-right font-medium">Resultado</th>
                <th className="text-right font-medium">R</th>
                <th className="pl-3 font-medium">Motivo</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((trade) => (
                <tr key={trade.position_id} className="border-b border-line-soft/60">
                  <td className="num py-1.5 text-soft">{trade.closed_at_label}</td>
                  <td>
                    <Link to={`/ticker/${trade.ticker}`} className="font-semibold hover:text-accent">
                      {trade.ticker}
                    </Link>{" "}
                    {trade.kind === "sombra" ? <Pill>sombra</Pill> : <Pill tone="info">real</Pill>}
                  </td>
                  <td className={`text-right ${f.tone(trade.net_usd)}`}>
                    <Money value={trade.net_usd} signed />
                  </td>
                  <td className={`num text-right ${f.tone(trade.r_multiple)}`}>{f.r(trade.r_multiple)}</td>
                  <td className="pl-3 text-soft [overflow-wrap:anywhere]">{trade.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
