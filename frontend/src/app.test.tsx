import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { Dashboard } from "./api";
import { MainView } from "./pages/Main";
import { PrivacyProvider } from "./privacy";

vi.mock("./panels/Flow", () => ({ default: () => <section data-panel="flujo">flujo</section> }));
vi.mock("./panels/Equity", () => ({ default: () => <section data-panel="curva">curva</section> }));

const idea = {
  id: 7, ticker: "RYAN", name: "Ryan Specialty", sector_etf: "XLF", setup: "PULLBACK", score: 73,
  breakdown: { tendencia: 25 }, verdict: "COMPRAR" as const, reason: null, state: "PROPOSED", no_ai: false,
  probability: 0.52, entry: { type: "limite", min: 45.75, max: 46.55, no_chase_above: 47.35 }, stop: 44.44,
  targets: [49, 51.28], targets_r: [1.7, 3], horizon_days: 6, watch_trigger: null, shares: 10,
  amount_usd: 465.5, risk_usd: 21.1, ev_r: 0.2, multipliers: null, limited_by: null,
  notes: ["retrocede a su promedio"], warnings: [], thesis: "Tendencia alcista con 17 acciones de riesgo $21.10.",
  reasons: [], risks: ["SPY bajo su promedio"], invalidation: "cierre debajo de 44.44", lessons_applied: [], corrections: [],
};

const dashboard: Dashboard = {
  header: {
    name: "VERTICE", state: "NORMAL", state_label: "NORMAL", tone: "ok", mode: "recommend", aggressiveness: 5,
    profile: { risk_pct: 0.75, max_positions: 5, max_position_pct: 25, min_score: 70, min_probability: 0.5 },
    capital_usd: 5020, cash_usd: 4500, capital_mxn: null, usd_mxn: null, day_pct: 0.4, spy_day_pct: 0.1,
    week_pct: 0.4, drawdown_pct: 0, ideas: { followed: 1, proposed: 2 }, ai: { used: 3, limit: 40, state: "OK", enabled: true },
    brier: null, cost_per_trade_r: null,
    clock: { new_york: "10:15", user: "09:15", user_city: "Monterrey", date: "2026-11-24", market: "open" },
  },
  status: { state: "NORMAL", label: "NORMAL", tone: "ok", text: "Operando con normalidad.", action: null, problems: [], incidents: [], brake: { state: "NORMAL", reasons: [], active: [], needs_user: false }, mode: "recommend" },
  alerts: [
    {
      id: 3, position_id: 9, rule: "stop", rule_name: "Stop", kind: "sell", urgency: "ALTA", message: "BUY · Stop",
      data: { ticker: "BUY", rule_name: "Stop", kind: "sell", action: "Vender todo ya", explanation: "el precio tocó $48.10", consequence: "la pérdida deja de estar limitada", price: 48.1, price_source: "alpaca:iex", price_at: "2026-11-24T15:15:00Z", qty_open: 10, pnl_usd: -19, pnl_pct: -3.8, r_now: -1.12, sell_qty: 10, new_stop: null, stop: 48.3 },
      created_at: "2026-11-24T15:15:00Z", created_at_label: "10:15 NY · 09:15 Monterrey", notified_count: 1,
    },
  ],
  plan: { plan_date: "2026-11-24", run_id: 1, published_at: "2026-11-24T14:00:00Z", published_at_label: "09:00 NY · 08:00 Monterrey", regime: "NEUTRAL", market_reading: "Régimen NEUTRAL.", regime_reasons: [], events_today: [], screened: 2000, with_setup: 30, ai: { status: "ok", label: "con IA", note: "", reading: "Mercado sin dirección." }, rotations: [], brake: null, streak_note: null, ideas: [idea], stale: false },
  positions: [
    { id: 9, idea_id: 1, ticker: "BUY", name: "Buy Corp.", setup: "RUPTURA", is_shadow: false, state: "SELL_ALERT", pending_confirmation: true, qty_open: 10, avg_price: 50, last_price: 48.1, value_usd: 481, pnl_usd: -19, pnl_pct: -3.8, r_now: -1.12, stop: 48.3, initial_stop: 48.3, stop_raised: false, targets: [53.4, 55.1], next_target: 53.4, progress: 0, entry_progress: 0.33, days_held: 1, horizon_days: 10, opened_at: "2026-11-23T15:00:00Z", alert_ids: [3] },
  ],
  shadows: [],
  closed: [{ position_id: 2, idea_id: 2, ticker: "OLD", kind: "real", setup: "RUPTURA", closed_at: "2026-11-20T20:00:00Z", closed_at_label: "20/11 15:00 NY", net_usd: 34, r_multiple: 2, reason: "alcanzó objetivo" }],
  lessons: { learning: [], learned: [], closed: [], explanation: "No influye en ninguna decisión." },
  flow: { sources: [], layers: [], engine: { id: "motor", label: "Motor de datos", status: "NORMAL" }, pipeline: [], plan_published_at: null },
  controls: { controls: [{ id: "C01", name: "Datos frescos" }], rows: [{ ticker: "RYAN", verdict: "COMPRAR", results: { C01: { result: "pass", reason: "calidad 1.00" } } }] },
  generated_at: "2026-11-24T15:16:00Z",
};

function renderMain(hidden = false) {
  return render(
    <PrivacyProvider initial={hidden}>
      <MemoryRouter>
        <MainView data={dashboard} onChanged={() => {}} />
      </MemoryRouter>
    </PrivacyProvider>,
  );
}

describe("main view", () => {
  it("puts the alerts, the plan and the positions first on a phone", () => {
    const { container } = renderMain();
    const order = (panel: string) => {
      const wrapper = container.querySelector(`[data-panel="${panel}"]`)?.closest("div.order-1, div[class*='order-']");
      return Number(/(?:^|\s)order-(\d+)/.exec(wrapper?.className ?? "")?.[1]);
    };
    expect([order("alertas"), order("plan"), order("posiciones")]).toEqual([1, 2, 3]);
    for (const panel of ["banner", "controles", "cerradas", "lecciones", "ia"]) {
      expect(order(panel)).toBeGreaterThan(3);
    }
  });

  it("shows the purchase with its levels, size and buttons", () => {
    renderMain();
    const card = document.querySelector('[data-idea="RYAN"]') as HTMLElement;
    expect(within(card).getByText("45.75")).toBeInTheDocument();
    expect(within(card).getByText("$466")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "La compré" })).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "No la compré" })).toBeInTheDocument();
    // One on the sell alert and one on the open position.
    expect(screen.getAllByRole("button", { name: "Vendí" })).toHaveLength(2);
  });

  it("in presentation mode shows no amount in dollars but keeps %, R and prices", () => {
    const { container } = renderMain(true);
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/\$\s?\d/);
    expect(text).toContain("+0.20R");
    expect(text).toContain("−3.8%");
    expect(text).toContain("45.75");
    // Sizes are hidden too: they would give the account away.
    expect(text).not.toContain("17 acciones");
  });
});
