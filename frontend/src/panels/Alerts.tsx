import { useState } from "react";
import { api, type Alert } from "../api";
import * as f from "../format";
import { Money, Price, Qty, Words, usePrivacy } from "../privacy";
import { Button, Dialog, Field, Pill, inputClass, parseNumber, useAction } from "../components/ui";

const IGNORE_REASONS = ["prefiero esperar", "no estoy de acuerdo", "ya lo resolví", "otro"];
const TONE = { ALTA: "bad", MEDIA: "warn", BAJA: "info" } as const;
const BORDER = {
  ALTA: "border-loss/60 bg-loss-soft/50 alert-high",
  MEDIA: "border-warn/50 bg-warn-soft/50",
  BAJA: "border-accent/40 bg-accent-soft/30",
};

export function SellDialog({
  ticker,
  positionId,
  alertId,
  suggestedQty,
  maxQty,
  suggestedPrice,
  onClose,
  onDone,
}: {
  ticker: string;
  positionId: number;
  alertId?: number;
  suggestedQty: number;
  maxQty: number;
  suggestedPrice: number;
  onClose: () => void;
  onDone: () => void;
}) {
  const { hidden } = usePrivacy();
  const [priceText, setPriceText] = useState(suggestedPrice.toFixed(2));
  const [qtyText, setQtyText] = useState(hidden ? "" : f.qty(suggestedQty));
  const [commission, setCommission] = useState("");
  const action = useAction();
  return (
    <Dialog
      title={`Vendí ${ticker}`}
      submitLabel="Registrar la venta"
      busy={action.busy}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.run(
          () =>
            api.sold(positionId, {
              price: parseNumber(priceText),
              qty: parseNumber(qtyText),
              commission: commission ? parseNumber(commission) : 0,
              alert_id: alertId,
            }),
          onDone,
        )
      }
    >
      <p>Anota lo que hiciste en tu casa de bolsa. El sistema solo lo registra: nunca vende por ti.</p>
      <Field label="Precio al que vendiste">
        <input className={inputClass} inputMode="decimal" value={priceText} onChange={(e) => setPriceText(e.target.value)} required autoFocus />
      </Field>
      <Field label="Acciones vendidas" hint={hidden ? undefined : `Tienes ${f.qty(maxQty)}.`}>
        <input className={inputClass} inputMode="decimal" value={qtyText} onChange={(e) => setQtyText(e.target.value)} required />
      </Field>
      <Field label="Comisión pagada (opcional)" hint="Con IVA, en dólares.">
        <input className={inputClass} inputMode="decimal" value={commission} onChange={(e) => setCommission(e.target.value)} />
      </Field>
    </Dialog>
  );
}

function AlertCard({ alert, onChanged }: { alert: Alert; onChanged: () => void }) {
  const [selling, setSelling] = useState(false);
  const [ignoring, setIgnoring] = useState(false);
  const [reason, setReason] = useState(IGNORE_REASONS[0]);
  const action = useAction();
  const data = alert.data;
  const canSell = alert.kind !== "stop";
  const canRaise = (alert.kind === "stop" || alert.kind === "either") && data.new_stop != null;
  return (
    <article data-alert={alert.id} className={`rounded-xl border p-4 ${BORDER[alert.urgency]}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Pill tone={TONE[alert.urgency]}>{alert.urgency}</Pill>
        <span className="text-[17px] font-semibold tracking-tight">{data.ticker}</span>
        <span className="text-[14px] text-soft">{alert.rule_name}</span>
        {alert.notified_count > 1 ? <span className="text-[12px] text-muted">avisado {alert.notified_count} veces</span> : null}
        <span className="ml-auto text-[12px] text-muted">{alert.created_at_label}</span>
      </div>
      <p className="mt-2 text-[16px] font-medium text-text">
        <Words>{data.action}</Words>
      </p>
      <p className="mt-0.5 text-[14px] text-soft">
        <Words>{`Motivo: ${data.explanation}.`}</Words>
      </p>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[14px] sm:grid-cols-4">
        <div>
          <dt className="label">Precio</dt>
          <dd>
            <Price value={data.price} />
            <span className="ml-1 text-[12px] text-muted">
              {data.price_source} · {f.timeLabel(data.price_at)} NY
            </span>
          </dd>
        </div>
        <div>
          <dt className="label">Resultado</dt>
          <dd className={f.tone(data.pnl_usd)}>
            <Money value={data.pnl_usd} signed /> <span className="num">· {f.pct(data.pnl_pct)} · {f.r(data.r_now)}</span>
          </dd>
        </div>
        <div>
          <dt className="label">Tienes</dt>
          <dd>
            <Qty value={data.qty_open} /> <span className="text-muted">acciones</span>
          </dd>
        </div>
        <div>
          <dt className="label">Stop vigente</dt>
          <dd>
            <Price value={data.stop} />
            {data.new_stop != null ? (
              <span className="ml-1 text-[12px] text-warn">
                → <Price value={data.new_stop} />
              </span>
            ) : null}
          </dd>
        </div>
      </dl>
      <p className="mt-2 text-[13px] text-muted">
        <Words>{`Si no haces nada: ${data.consequence}.`}</Words>
        {alert.urgency === "ALTA" ? " La posición sigue abierta hasta que digas qué hiciste." : ""}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {canSell ? (
          <Button variant={alert.urgency === "ALTA" ? "danger" : "primary"} onClick={() => setSelling(true)}>
            Vendí
          </Button>
        ) : null}
        {canRaise ? (
          <Button
            variant={canSell ? "ghost" : "primary"}
            disabled={action.busy}
            onClick={() => action.run(() => api.stopRaised(alert.position_id, { alert_id: alert.id }), onChanged)}
          >
            Ya subí el stop
          </Button>
        ) : null}
        <Button variant="quiet" onClick={() => setIgnoring(true)}>
          Ignorar
        </Button>
        {action.error ? <span className="self-center text-[13px] text-loss">{action.error}</span> : null}
      </div>
      {selling ? (
        <SellDialog
          ticker={data.ticker}
          positionId={alert.position_id}
          alertId={alert.id}
          suggestedQty={data.sell_qty ?? data.qty_open}
          maxQty={data.qty_open}
          suggestedPrice={data.price}
          onClose={() => setSelling(false)}
          onDone={() => {
            setSelling(false);
            onChanged();
          }}
        />
      ) : null}
      {ignoring ? (
        <Dialog
          title={`Ignorar la alerta de ${data.ticker}`}
          submitLabel="Ignorar"
          busy={action.busy}
          error={action.error}
          onClose={() => setIgnoring(false)}
          onSubmit={() =>
            action.run(
              () => api.ignoreAlert(alert.id, reason),
              () => {
                setIgnoring(false);
                onChanged();
              },
            )
          }
        >
          <p>La posición queda como está. Hoy no vuelvo a avisar por esta regla; si mañana la condición sigue, sí.</p>
          <Field label="Motivo">
            <select className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)}>
              {IGNORE_REASONS.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </Field>
        </Dialog>
      ) : null}
    </article>
  );
}

/** Sell alerts, always on top. Nothing is shown when there are none. */
export function AlertsPanel({ alerts, onChanged }: { alerts: Alert[]; onChanged: () => void }) {
  if (alerts.length === 0) return null;
  return (
    <section data-panel="alertas" aria-label="Alertas de venta" className="space-y-3">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold">
        Alertas de venta <span className="num rounded-full bg-loss px-2 text-[12px] text-ink">{alerts.length}</span>
      </h2>
      {alerts.map((alert) => (
        <AlertCard key={alert.id} alert={alert} onChanged={onChanged} />
      ))}
    </section>
  );
}
