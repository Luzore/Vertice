import { useState } from "react";
import { Link } from "react-router-dom";
import type { Position } from "../api";
import * as f from "../format";
import { Money, Price, Qty } from "../privacy";
import { Button, Empty, Panel, Pill } from "../components/ui";
import { SellDialog } from "./Alerts";

/** Where the price sits between the stop and the next target, with the entry marked. */
function Distance({ position }: { position: Position }) {
  if (position.progress == null) return null;
  const at = Math.round(position.progress * 100);
  const entry = position.entry_progress == null ? null : Math.round(position.entry_progress * 100);
  return (
    <div className="mt-3" title={`El precio está al ${at}% del camino entre el stop y el objetivo`}>
      <div className="relative h-2 rounded-full bg-gradient-to-r from-loss/50 via-line to-gain/50">
        {entry != null ? <span className="absolute top-[-3px] h-[14px] w-px bg-soft" style={{ left: `${entry}%` }} aria-hidden="true" /> : null}
        <span
          className={`absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-ink ${position.r_now >= 0 ? "bg-gain" : "bg-loss"}`}
          style={{ left: `${at}%` }}
          aria-hidden="true"
        />
      </div>
      <div className="mt-1 flex justify-between text-[12px] text-muted">
        <span>
          stop <Price value={position.stop} className="text-loss" />
        </span>
        <span>
          entrada <Price value={position.avg_price} />
        </span>
        <span>
          objetivo <Price value={position.next_target} className="text-gain" />
        </span>
      </div>
    </div>
  );
}

function PositionCard({ position, onChanged }: { position: Position; onChanged: () => void }) {
  const [selling, setSelling] = useState(false);
  return (
    <article data-position={position.ticker} className={`rounded-xl border p-4 ${position.pending_confirmation ? "border-loss/50 bg-loss-soft/25" : "border-line bg-deep/60"}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link to={`/ticker/${position.ticker}`} className="text-[18px] font-semibold tracking-tight hover:text-accent">
          {position.ticker}
        </Link>
        <span className="min-w-0 truncate text-[14px] text-soft">{position.name}</span>
        {position.pending_confirmation ? <Pill tone="bad">pendiente de tu confirmación</Pill> : null}
        {position.state === "PARTIALLY_CLOSED" ? <Pill tone="info">vendida en parte</Pill> : null}
        <span className={`num ml-auto text-[17px] font-medium ${f.tone(position.r_now)}`}>{f.r(position.r_now)}</span>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[14px] sm:grid-cols-4">
        <div>
          <dt className="label">Precio</dt>
          <dd>
            <Price value={position.last_price} />
          </dd>
        </div>
        <div>
          <dt className="label">Ganancia</dt>
          <dd className={f.tone(position.pnl_usd)}>
            <Money value={position.pnl_usd} signed /> <span className="num">· {f.pct(position.pnl_pct)}</span>
          </dd>
        </div>
        <div>
          <dt className="label">Tienes</dt>
          <dd>
            <Qty value={position.qty_open} /> <span className="text-muted">a</span> <Price value={position.avg_price} />
          </dd>
        </div>
        <div>
          <dt className="label">Días</dt>
          <dd className="num">
            {position.days_held} <span className="text-muted">de {position.horizon_days}</span>
          </dd>
        </div>
      </dl>
      <Distance position={position} />
      {position.stop_raised ? (
        <p className="mt-2 text-[13px] text-warn">
          El stop subió de <Price value={position.initial_stop} /> a <Price value={position.stop} />: actualízalo en tu casa de bolsa.
        </p>
      ) : null}
      <div className="mt-3">
        <Button onClick={() => setSelling(true)}>Vendí</Button>
      </div>
      {selling ? (
        <SellDialog
          ticker={position.ticker}
          positionId={position.id}
          alertId={position.alert_ids[0]}
          suggestedQty={position.qty_open}
          maxQty={position.qty_open}
          suggestedPrice={position.last_price}
          onClose={() => setSelling(false)}
          onDone={() => {
            setSelling(false);
            onChanged();
          }}
        />
      ) : null}
    </article>
  );
}

export function PositionsPanel({ positions, shadows, onChanged }: { positions: Position[]; shadows: Position[]; onChanged: () => void }) {
  return (
    <Panel
      id="posiciones"
      title="Tus posiciones abiertas"
      hint="Solo lo que confirmaste que compraste. El vigilante las revisa mientras el mercado está abierto."
      aside={<span>{positions.length} abiertas</span>}
    >
      {positions.length === 0 ? (
        <Empty>No tienes posiciones abiertas. Aparecen aquí cuando confirmas una compra con «La compré».</Empty>
      ) : (
        <div className="grid gap-3 xl:grid-cols-2">
          {positions.map((position) => (
            <PositionCard key={position.id} position={position} onChanged={onChanged} />
          ))}
        </div>
      )}
      {shadows.length > 0 ? (
        <details className="mt-4 text-[14px]">
          <summary className="cursor-pointer text-soft">
            {shadows.length} sombras abiertas (ideas que no compraste, seguidas de forma virtual)
          </summary>
          <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
            {shadows.map((shadow) => (
              <li key={shadow.id} className="flex items-center justify-between rounded-lg border border-line-soft bg-deep/50 px-3 py-1.5">
                <Link to={`/ticker/${shadow.ticker}`} className="font-medium hover:text-accent">
                  {shadow.ticker}
                </Link>
                <span className="text-[13px] text-muted">
                  entrada <Price value={shadow.avg_price} /> · stop <Price value={shadow.stop} />
                </span>
                <span className={`num ${f.tone(shadow.r_now)}`}>{f.r(shadow.r_now)}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Panel>
  );
}
