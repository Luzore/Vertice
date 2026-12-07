import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type Gate, type Lesson, type Performance } from "./api";
import PerformancePage from "./pages/Performance";
import { LessonsPanel, effectLabel } from "./panels/Lessons";
import { PrivacyProvider } from "./privacy";

vi.mock("./panels/Equity", () => ({ default: () => <section data-panel="curva">curva contra SPY</section> }));

const stats = { count: 0, wins: 0, losses: 0, win_rate_pct: null, expectancy_r: null, profit_factor: null, net_usd: 0, avg_cost_r: null };

const performance = {
  all: stats, followed: stats, not_followed: stats, by_setup: {}, by_regime: {},
  max_drawdown_pct: null, return_pct: { real: 4, system: 6, spy: 2 },
  brier: 0.2031, calibration_samples: 4, calibration_method: "shrink", calibration_needed: 50,
  reliability: [
    { band: "0.3–0.4", count: 2, predicted: 0.365, observed: 0.5 },
    { band: "0.7–0.8", count: 1, predicted: 0.72, observed: 1 },
  ],
  missed: [{ idea_id: 4, plan_date: "2026-11-10", ticker: "LOW", setup: "RUPTURA", best_r: 2.4, reason: "puntaje 40" }],
  note: "barras diarias",
} as unknown as Performance;

const gate: Gate = {
  as_of: "2026-12-15", start: "2026-11-10", open: false, met: 6, total: 7,
  verdict: "Todavía no: se cumplen 6 de 7 criterios. Falta: brier de la ia. Sigue en papel.",
  criteria: [
    { key: "period", label: "Periodo en papel", needed: "≥ 4 semanas", value: "35 días, 25 de mercado (desde el 2026-11-10)", passed: true, note: "" },
    { key: "brier", label: "Brier de la IA", needed: "< 0.24", value: "0.250 en 60 ideas", passed: false, note: "Decir siempre 50% da 0.250; más bajo es mejor." },
  ],
  report: ["Periodo: del 2026-11-10 al 2026-12-15.", "Comprar SPY y no hacer nada habría rendido más."],
};

const lesson: Lesson = {
  id: "L-001", kind: "pattern", statement: "Las rupturas en NEUTRAL terminan en stop", scope: { setup: "RUPTURA", regime: "NEUTRAL" },
  test: { metric: "hit_stop_before_target", holds_if: "== true" }, effect: { type: "screener_weight", component: "calidad_setup", delta: -5 },
  status: "active", pinned: false, note: null, cases_total: 22, cases_forward: 11, cases_needed: 20, confidence: 0.66,
  confidence_needed: 0.6, progress: 1, proposed_at: "2026-10-01T21:00:00Z", activated_at: "2026-11-20T22:00:00Z", closed_at: null,
  decisions: 3,
};

afterEach(() => vi.restoreAllMocks());

describe("performance page", () => {
  it("shows the Brier score, the reliability table and the missed opportunities", async () => {
    vi.spyOn(api, "performance").mockResolvedValue(performance);
    vi.spyOn(api, "gate").mockResolvedValue(gate);
    render(
      <PrivacyProvider>
        <MemoryRouter>
          <PerformancePage />
        </MemoryRouter>
      </PrivacyProvider>,
    );
    expect(await screen.findByText("0.203")).toBeTruthy();
    expect(screen.getByText("Mejor que decir siempre 50% (0.250).")).toBeTruthy();
    expect(screen.getByRole("img", { name: /Diagrama de confiabilidad/ })).toBeTruthy();
    expect(screen.getByText("0.3–0.4")).toBeTruthy();
    expect(screen.getByText(/p encogida hacia 50% hasta tener 50 resultados/)).toBeTruthy();
    expect(screen.getByText("LOW")).toBeTruthy();
    expect(screen.getByText("puntaje 40")).toBeTruthy();
    expect(await screen.findByText("curva contra SPY")).toBeTruthy();
  });
});

describe("gate to real money", () => {
  it("lists every criterion, what it needs and the honest report", async () => {
    vi.spyOn(api, "performance").mockResolvedValue(performance);
    vi.spyOn(api, "gate").mockResolvedValue(gate);
    render(
      <PrivacyProvider>
        <MemoryRouter>
          <PerformancePage />
        </MemoryRouter>
      </PrivacyProvider>,
    );
    // The title shows while the gate loads: wait for what only comes with the data.
    expect(await screen.findByText("6 de 7")).toBeTruthy();
    expect(screen.getByText("Puerta para dinero real")).toBeTruthy();
    expect(screen.getByText("Periodo en papel")).toBeTruthy();
    expect(screen.getByText(": no se cumple")).toBeTruthy();
    expect(screen.getByText("0.250 en 60 ideas")).toBeTruthy();
    expect(screen.getByText("necesita < 0.24")).toBeTruthy();
    expect(screen.getByText(gate.verdict)).toBeTruthy();
    expect(screen.getByText("Reporte honesto contra SPY")).toBeTruthy();
    expect(screen.getByText("Comprar SPY y no hacer nada habría rendido más.")).toBeTruthy();
  });
});

describe("lessons panel", () => {
  it("describes the effect and lets you pin or retire a lesson", async () => {
    const pin = vi.spyOn(api, "pinLesson").mockResolvedValue({ id: "L-001", pinned: true });
    const retire = vi.spyOn(api, "retireLesson").mockResolvedValue({ id: "L-001", status: "retired" });
    const changed = vi.fn();
    render(<LessonsPanel lessons={{ learning: [], learned: [lesson], closed: [], explanation: "" }} onChanged={changed} />);

    expect(effectLabel(lesson)).toBe("−5 puntos a «calidad setup» del filtro");
    expect(screen.getByText(/Aplica a setup RUPTURA · régimen NEUTRAL/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Fijar" }));
    await waitFor(() => expect(pin).toHaveBeenCalledWith("L-001", true));
    fireEvent.click(screen.getByRole("button", { name: "Retirar" }));
    fireEvent.change(screen.getByPlaceholderText(/ya no me convence/), { target: { value: "no me convence" } });
    fireEvent.click(screen.getByRole("button", { name: "Retirarla", hidden: true })); // jsdom does not open <dialog>
    await waitFor(() => expect(retire).toHaveBeenCalledWith("L-001", "no me convence"));
    expect(changed).toHaveBeenCalledTimes(2);
  });
});
