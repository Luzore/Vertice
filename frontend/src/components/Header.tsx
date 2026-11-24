import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { api, type Header as HeaderData } from "../api";
import * as f from "../format";
import { Money, usePrivacy } from "../privacy";
import { Button, Dialog, Pill, useAction } from "./ui";

const MARKET = { open: "Mercado abierto", premarket: "Premercado", closed: "Mercado cerrado" };
const NAV = [
  ["/", "Principal"],
  ["/rendimiento", "Rendimiento"],
  ["/historial", "Historial"],
  ["/configuracion", "Configuración"],
  ["/registro", "Registro"],
] as const;

function Metric({ label, title, children }: { label: string; title?: string; children: React.ReactNode }) {
  return (
    <div className="shrink-0 border-l border-line-soft pl-3 first:border-l-0 first:pl-0" title={title}>
      <div className="label">{label}</div>
      <div className="num text-[15px] font-medium leading-tight">{children}</div>
    </div>
  );
}

function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
      {off ? <path d="M4 4l16 16" /> : null}
    </svg>
  );
}

export function Header({
  header,
  link,
  onChanged,
  onLogout,
}: {
  header: HeaderData;
  link: "live" | "reconnecting";
  onChanged: () => void;
  onLogout: () => void;
}) {
  const { hidden, toggle } = usePrivacy();
  const [level, setLevel] = useState(header.aggressiveness);
  const [confirmPause, setConfirmPause] = useState(false);
  const action = useAction();
  useEffect(() => setLevel(header.aggressiveness), [header.aggressiveness]);

  const change = (changes: Record<string, unknown>) => action.run(() => api.updateConfig(changes), onChanged);
  const watching = header.mode !== "recommend";
  const versusSpy = header.spy_day_pct == null ? null : header.day_pct - header.spy_day_pct;

  return (
    // Fixed on top on a wide screen; on a phone it scrolls away so the alerts, the plan
    // and the positions get the whole screen.
    <header className="z-30 border-b border-line bg-ink/92 backdrop-blur lg:sticky lg:top-0">
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2.5 sm:px-5">
        <div className="flex items-center gap-2.5">
          <span className="text-[17px] font-semibold tracking-[0.14em]">{header.name}</span>
          <span data-testid="system-state">
            <Pill tone={header.tone}>{header.state_label}</Pill>
          </span>
        </div>

        <div className="order-last flex w-full items-center gap-3 lg:order-none lg:w-auto">
          <div role="group" aria-label="Modo" className="flex rounded-lg border border-line bg-deep p-0.5 text-[13px]">
            <button
              type="button"
              aria-pressed={!watching}
              onClick={() => change({ "system.mode": "recommend" })}
              className={`rounded-md px-2.5 py-1 ${!watching ? "bg-accent text-ink font-semibold" : "text-soft hover:text-text"}`}
            >
              Recomendar
            </button>
            <button
              type="button"
              aria-pressed={header.mode === "watch_only"}
              onClick={() => change({ "system.mode": "watch_only" })}
              className={`rounded-md px-2.5 py-1 ${header.mode === "watch_only" ? "bg-warn text-ink font-semibold" : "text-soft hover:text-text"}`}
            >
              Solo vigilar
            </button>
          </div>
          <label className="flex min-w-0 flex-1 items-center gap-2 text-[13px] text-soft lg:w-56 lg:flex-none" title={`Riesgo ${header.profile.risk_pct}% por idea · máx. ${header.profile.max_positions} posiciones · puntaje mínimo ${header.profile.min_score}`}>
            <span className="hidden sm:inline">Prudente</span>
            <input
              type="range"
              min={1}
              max={10}
              step={1}
              value={level}
              aria-label="Agresividad, de 1 (prudente) a 10 (agresivo)"
              onChange={(event) => setLevel(Number(event.target.value))}
              onPointerUp={() => level !== header.aggressiveness && change({ "system.aggressiveness": level })}
              onKeyUp={() => level !== header.aggressiveness && change({ "system.aggressiveness": level })}
              className="min-w-0 flex-1"
            />
            <span className="hidden sm:inline">Agresivo</span>
            <span className="num w-5 text-right text-text">{level}</span>
          </label>
        </div>

        <div className="ml-auto flex items-center gap-3">
          <div className="text-right leading-tight" title={header.clock.date}>
            <div className="num text-[14px]">
              {header.clock.new_york} <span className="text-muted">NY</span>
              <span className="mx-1.5 text-line">·</span>
              {header.clock.user} <span className="text-muted">{header.clock.user_city}</span>
            </div>
            <div className="flex items-center justify-end gap-1.5 text-[12px] text-muted">
              <span className={`inline-block size-1.5 rounded-full ${header.clock.market === "open" ? "bg-gain" : header.clock.market === "premarket" ? "bg-warn" : "bg-muted"}`} />
              {MARKET[header.clock.market]}
              <span className="text-line">·</span>
              <span className={link === "live" ? "text-gain" : "text-warn"}>{link === "live" ? "en vivo" : "reconectando"}</span>
            </div>
          </div>
          <button
            type="button"
            onClick={toggle}
            aria-pressed={hidden}
            title={hidden ? "Modo presentación activo: los montos están ocultos" : "Modo presentación: ocultar montos en $"}
            aria-label="Modo presentación"
            className={`grid size-9 place-items-center rounded-lg border ${hidden ? "border-warn/60 bg-warn-soft text-warn" : "border-line bg-raised text-soft hover:text-text"}`}
          >
            <EyeIcon off={hidden} />
          </button>
          <Button variant="danger" onClick={() => setConfirmPause(true)} disabled={header.mode === "paused"} title="Poner el sistema en pausa">
            Parar
          </Button>
        </div>
      </div>

      <div className="mx-auto flex max-w-[1500px] items-center gap-3 overflow-x-auto px-3 pb-2.5 sm:px-5" aria-label="Métricas">
        <Metric label="Capital" title={header.capital_mxn && !hidden ? `≈ ${f.money(header.capital_mxn, 0)} MXN (tipo de cambio ${header.usd_mxn})` : "Efectivo más posiciones"}>
          <Money value={header.capital_usd} />
          <span className="ml-1.5 text-[12px] text-muted">
            efectivo <Money value={header.cash_usd} digits={0} />
          </span>
        </Metric>
        <Metric label="Hoy" title="Resultado del día y diferencia contra SPY">
          <span className={f.tone(header.day_pct)}>{f.pct(header.day_pct, 2)}</span>
          {versusSpy != null ? <span className="ml-1.5 text-[12px] text-muted">vs SPY {f.pct(versusSpy, 2)}</span> : null}
        </Metric>
        <Metric label="Caída" title="Caída desde el máximo del capital">
          <span className={header.drawdown_pct > 0 ? "text-loss" : "text-soft"}>{header.drawdown_pct > 0 ? `${f.MINUS}${header.drawdown_pct.toFixed(1)}%` : "0.0%"}</span>
        </Metric>
        <Metric label="Ideas" title="Seguidas / propuestas hoy">
          {header.ideas.followed} / {header.ideas.proposed}
        </Metric>
        <Metric label="Consultas IA" title="Usadas / límite del día">
          <span className={header.ai.state === "SIN_CUOTA" ? "text-warn" : ""}>
            {header.ai.enabled ? `${header.ai.used} / ${header.ai.limit}` : "apagada"}
          </span>
        </Metric>
        <Metric label="Calibración" title="Brier score: qué tan bien acierta la IA sus probabilidades (menor es mejor)">
          {header.brier == null ? <span className="text-muted">sin datos</span> : header.brier.toFixed(3)}
        </Metric>
        <Metric label="Costo/op" title="Costo promedio por operación, en R">
          {header.cost_per_trade_r == null ? <span className="text-muted">sin datos</span> : `${header.cost_per_trade_r.toFixed(2)}R`}
        </Metric>
        <nav className="ml-auto flex shrink-0 items-center gap-1 pl-4 text-[13px]" aria-label="Páginas">
          {NAV.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) => `rounded-md px-2.5 py-1 ${isActive ? "bg-raised text-text" : "text-soft hover:text-text"}`}
            >
              {label}
            </NavLink>
          ))}
          <button type="button" onClick={onLogout} className="rounded-md px-2.5 py-1 text-muted hover:text-text">
            Salir
          </button>
        </nav>
      </div>
      {action.error ? (
        <p role="alert" className="border-t border-loss/40 bg-loss-soft px-5 py-1.5 text-[13px] text-loss">
          {action.error}
        </p>
      ) : null}

      {confirmPause ? (
        <Dialog
          title="¿Poner el sistema en pausa?"
          submitLabel="Sí, parar"
          danger
          busy={action.busy}
          error={action.error}
          onClose={() => setConfirmPause(false)}
          onSubmit={() =>
            action.run(
              () => api.pause(),
              () => {
                setConfirmPause(false);
                onChanged();
              },
            )
          }
        >
          <p>
            No propondrá compras nuevas hasta que cambies el modo a «Recomendar». El vigilante sigue
            cuidando tus posiciones abiertas y avisando cuándo vender.
          </p>
        </Dialog>
      ) : null}
    </header>
  );
}
