import type { ControlsGrid } from "../api";
import { useMask } from "../privacy";
import { Empty, Panel } from "../components/ui";

const CELL = {
  pass: "bg-gain/70",
  warn: "bg-warn/80",
  fail: "bg-loss/80",
};
const WORD = { pass: "pasa", warn: "aviso", fail: "bloquea" };

/** Candidate x the 22 controls: pass, warn or fail, with the reason on hover. */
export function ControlsPanel({ grid }: { grid: ControlsGrid }) {
  const mask = useMask();
  return (
    <Panel
      id="controles"
      title="Controles de seguridad"
      hint="Cada candidato contra los 22 controles. Un rojo bloquea la compra, diga lo que diga la IA."
      aside={
        <span className="flex items-center gap-3 text-[12px]">
          <span className="flex items-center gap-1"><span className={`inline-block size-2.5 rounded-sm ${CELL.pass}`} /> pasa</span>
          <span className="flex items-center gap-1"><span className={`inline-block size-2.5 rounded-sm ${CELL.warn}`} /> aviso</span>
          <span className="flex items-center gap-1"><span className={`inline-block size-2.5 rounded-sm ${CELL.fail}`} /> bloquea</span>
        </span>
      }
    >
      {grid.rows.length === 0 ? (
        <Empty>Sin candidatos todavía.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-separate border-spacing-[3px] text-[12px]">
            <thead>
              <tr>
                <th className="sticky left-0 bg-panel pr-2 text-left font-medium text-muted">Ticker</th>
                {grid.controls.map((control) => (
                  <th key={control.id} title={control.name} className="num px-0.5 font-normal text-muted">
                    {control.id.slice(1)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {grid.rows.map((row) => (
                <tr key={row.ticker}>
                  <th className="sticky left-0 bg-panel pr-2 text-left text-[13px] font-semibold text-text">{row.ticker}</th>
                  {grid.controls.map((control) => {
                    const cell = row.results[control.id];
                    const result = (cell?.result ?? "pass") as keyof typeof CELL;
                    return (
                      <td key={control.id} className="p-0">
                        <span
                          className={`block h-5 min-w-5 rounded-[4px] ${CELL[result]}`}
                          title={`${control.id} ${control.name} · ${WORD[result]}: ${mask(cell?.reason ?? "")}`}
                          aria-label={`${row.ticker} ${control.id} ${WORD[result]}`}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
