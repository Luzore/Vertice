// The dashboard's only way to the server: every panel reads from here, and the few
// actions (confirmations, settings) go out from here. The session travels in a cookie
// the scripts cannot read.

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Unauthorized = () => void;
let onUnauthorized: Unauthorized = () => {};
export function setUnauthorizedHandler(handler: Unauthorized): void {
  onUnauthorized = handler;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    credentials: "same-origin",
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    ...init,
  });
  if (response.status === 401 && path !== "/login") onUnauthorized();
  if (!response.ok) {
    let detail = `error ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = "revisa los datos: hay un campo inválido";
    } catch {
      /* not JSON: keep the status */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

const get = <T>(path: string) => request<T>(path);
const send = <T>(method: string, path: string, body?: unknown) =>
  request<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

// --- shapes ------------------------------------------------------------------------------------

export type Verdict = "COMPRAR" | "VIGILAR" | "NO_HOY";
export type Tone = "ok" | "warn" | "bad";

export interface ControlResult {
  id: string;
  result: "pass" | "warn" | "fail";
  reason: string | null;
}

export interface Idea {
  id: number;
  ticker: string;
  name: string | null;
  sector_etf: string | null;
  setup: string | null;
  score: number;
  breakdown: Record<string, number> | null;
  verdict: Verdict;
  reason: string | null;
  state: string;
  no_ai: boolean;
  probability: number | null;
  entry: { type: string | null; min: number | null; max: number | null; no_chase_above: number | null };
  stop: number | null;
  targets: number[] | null;
  targets_r: number[] | null;
  horizon_days: number | null;
  watch_trigger: string | null;
  shares: number | null;
  amount_usd: number | null;
  risk_usd: number | null;
  ev_r: number | null;
  multipliers: Record<string, number> | null;
  limited_by: string | null;
  notes: string[];
  warnings: string[];
  thesis: string | null;
  reasons: string[];
  risks: string[];
  invalidation: string | null;
  lessons_applied: string[];
  corrections: string[];
  controls?: ControlResult[];
}

export interface Plan {
  plan_date: string;
  run_id: number;
  published_at: string;
  published_at_label: string;
  regime: string;
  market_reading: string | null;
  regime_reasons: string[] | null;
  events_today: { name: string; at: string; impact: string }[] | null;
  screened: number | null;
  with_setup: number | null;
  ai: { status: string; label: string; note: string; reading: string | null } | null;
  rotations: { sell: string; buy: string; edge_r: number; text: string }[] | null;
  brake: { state: string; reasons: string[] } | null;
  streak_note: string | null;
  ideas: Idea[];
  stale: boolean;
}

export interface AlertData {
  ticker: string;
  rule_name: string;
  kind: string;
  action: string;
  explanation: string;
  consequence: string;
  price: number;
  price_source: string;
  price_at: string;
  qty_open: number;
  pnl_usd: number;
  pnl_pct: number;
  r_now: number;
  sell_qty: number | null;
  new_stop: number | null;
  stop: number;
}

export interface Alert {
  id: number;
  position_id: number;
  rule: string;
  rule_name: string;
  kind: "sell" | "stop" | "either" | "suggest";
  urgency: "ALTA" | "MEDIA" | "BAJA";
  message: string;
  data: AlertData;
  created_at: string;
  created_at_label: string;
  notified_count: number;
}

export interface Position {
  id: number;
  idea_id: number;
  ticker: string;
  name: string | null;
  setup: string | null;
  is_shadow: boolean;
  state: string;
  pending_confirmation: boolean;
  qty_open: number;
  avg_price: number;
  last_price: number;
  value_usd: number;
  pnl_usd: number;
  pnl_pct: number;
  r_now: number;
  stop: number;
  initial_stop: number;
  stop_raised: boolean;
  targets: number[];
  next_target: number | null;
  progress: number | null;
  entry_progress: number | null;
  days_held: number;
  horizon_days: number;
  opened_at: string;
  alert_ids: number[];
}

export interface ClosedTrade {
  position_id: number;
  idea_id: number;
  ticker: string;
  kind: "real" | "sombra";
  setup: string | null;
  closed_at: string;
  closed_at_label: string;
  net_usd: number;
  r_multiple: number;
  reason: string;
}

export interface Lesson {
  id: string;
  kind: string;
  statement: string;
  scope: Record<string, string>;
  test: { metric?: string; holds_if?: string; min_cases?: number };
  effect: { type?: string; component?: string; delta?: number; control_kind?: string };
  status: string;
  pinned: boolean;
  note: string | null;
  cases_total: number;
  cases_forward: number;
  cases_needed: number;
  confidence: number;
  confidence_needed: number;
  progress: number;
  proposed_at: string;
  activated_at: string | null;
  closed_at: string | null;
  decisions: number;
}

export interface FlowSource {
  id: string;
  label: string;
  status: string;
  critical: boolean;
  message: string | null;
  latency_ms: number | null;
  updated_at: string | null;
}

export interface Flow {
  sources: FlowSource[];
  layers: { id: string; label: string; sources: string[]; status: string; latency_ms: number | null; updated_at: string | null }[];
  engine: { id: string; label: string; status: string };
  pipeline: { id: string; label: string; detail: string }[];
  plan_published_at: string | null;
}

export interface Header {
  name: string;
  state: string;
  state_label: string;
  tone: Tone;
  mode: "recommend" | "watch_only" | "paused";
  aggressiveness: number;
  profile: { risk_pct: number; max_positions: number; max_position_pct: number; min_score: number; min_probability: number };
  capital_usd: number;
  cash_usd: number;
  capital_mxn: number | null;
  usd_mxn: number | null;
  day_pct: number;
  spy_day_pct: number | null;
  week_pct: number;
  drawdown_pct: number;
  ideas: { followed: number; proposed: number };
  ai: { used: number; limit: number; state: string; enabled: boolean };
  brier: number | null;
  cost_per_trade_r: number | null;
  clock: { new_york: string; user: string; user_city: string; date: string; market: "open" | "premarket" | "closed" };
}

export interface Status {
  state: string;
  label: string;
  tone: Tone;
  text: string;
  action: string | null;
  problems: string[];
  incidents: { component: string; message: string; since: string }[];
  brake: { state: string; reasons: string[]; active: string[]; needs_user: boolean };
  mode: string;
}

export interface ControlsGrid {
  controls: { id: string; name: string }[];
  rows: { ticker: string; verdict: Verdict; results: Record<string, { result: string; reason: string | null }> }[];
}

export interface Dashboard {
  header: Header;
  status: Status;
  alerts: Alert[];
  plan: Plan | null;
  positions: Position[];
  shadows: Position[];
  closed: ClosedTrade[];
  lessons: Lessons;
  flow: Flow;
  controls: ControlsGrid;
  generated_at: string;
}

export interface Stats {
  count: number;
  wins: number;
  win_rate_pct: number | null;
  expectancy_r: number | null;
  profit_factor: number | null;
  total_r: number;
  net_usd: number;
  best_r: number | null;
  worst_r: number | null;
  avg_cost_r: number | null;
}

export interface Lessons {
  learning: Lesson[];
  learned: Lesson[];
  closed: Lesson[];
  explanation: string;
}

export interface ReliabilityBand {
  band: string;
  count: number;
  predicted: number;
  observed: number;
}

export interface MissedIdea {
  idea_id: number;
  plan_date: string;
  ticker: string;
  setup: string | null;
  best_r: number;
  reason: string | null;
}

export interface Performance {
  all: Stats;
  followed: Stats;
  not_followed: Stats;
  by_setup: Record<string, Stats>;
  by_regime: Record<string, Stats>;
  max_drawdown_pct: number | null;
  return_pct: { real: number | null; system: number | null; spy: number | null };
  brier: number | null;
  calibration_samples: number;
  calibration_method: "shrink" | "isotonic";
  calibration_needed: number;
  reliability: ReliabilityBand[];
  missed: MissedIdea[];
  note: string;
}

export interface GateCriterion {
  key: string;
  label: string;
  needed: string;
  value: string;
  passed: boolean;
  note: string;
}

export interface Gate {
  as_of: string;
  start: string | null;
  open: boolean;
  met: number;
  total: number;
  verdict: string;
  criteria: GateCriterion[];
  report: string[];
}

export interface Equity {
  series: { day: string; real: number | null; system: number | null; spy: number | null; equity_real_usd: number | null }[];
  marks: { day: string; side: "buy" | "sell"; ticker: string; gain: boolean | null }[];
}

export interface HistoryRow {
  id: number;
  plan_date: string;
  ticker: string;
  setup: string | null;
  score: number | null;
  verdict: Verdict;
  state: string;
  no_ai: boolean;
  probability: number | null;
  ev_r: number | null;
  reason: string | null;
}

export interface Audit {
  idea: Idea;
  plan_date: string;
  regime: string | null;
  ai_call: { id: number; model: string; status: string; cost_usd: number | null; duration_ms: number | null; created_at: string } | null;
  dossier: string | null;
  ai_answer: Record<string, unknown> | null;
  transitions: { what: string; from: string | null; to: string; at: string; at_label: string; actor: string; reason: string | null }[];
  confirmations: { id: number; kind: string; corrects_id: number | null; data: Record<string, unknown> | null; note: string | null; at: string }[];
}

export interface LogEvent {
  at: string;
  at_label: string;
  kind: string;
  actor: string;
  text: string;
}

export interface Candle {
  time: string | number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface ChartData {
  ticker: string;
  name: string | null;
  daily: Candle[];
  intraday: Candle[];
  levels: {
    plan_date: string;
    verdict: Verdict;
    entry_min: number | null;
    entry_max: number | null;
    no_chase_above: number | null;
    stop: number | null;
    targets: number[] | null;
  } | null;
}

export interface ConfigView {
  editable: { path: string; label: string; value: string | number | boolean }[];
  read_only: Record<string, string>;
  sources: { source: string; label: string; configured: boolean; critical: boolean; status: string; message: string | null }[];
  ai_login: string;
  password_set: boolean;
}

export interface Explanation {
  available: boolean;
  reason?: string;
  explicacion?: string;
  conceptos?: { termino: string; significado: string }[];
  que_vigilar?: string[];
}

// --- calls -------------------------------------------------------------------------------------

export const api = {
  session: () => get<{ configured: boolean; authenticated: boolean }>("/session"),
  login: (password: string) => send<{ authenticated: boolean }>("POST", "/login", { password }),
  logout: () => send<{ authenticated: boolean }>("POST", "/logout"),

  dashboard: () => get<Dashboard>("/dashboard"),
  equity: () => get<Equity>("/equity"),
  performance: () => get<Performance>("/performance"),
  gate: () => get<Gate>("/gate"),
  history: (ticker: string, offset: number) =>
    get<{ total: number; ideas: HistoryRow[] }>(
      `/history?limit=50&offset=${offset}${ticker ? `&ticker=${encodeURIComponent(ticker)}` : ""}`,
    ),
  audit: (ideaId: number) => get<Audit>(`/history/${ideaId}`),
  log: (kind: string) => get<{ kinds: string[]; events: LogEvent[] }>(`/log${kind ? `?kind=${kind}` : ""}`),
  chart: (ticker: string) => get<ChartData>(`/chart/${encodeURIComponent(ticker)}`),
  config: () => get<ConfigView>("/config"),
  updateConfig: (changes: Record<string, unknown>) => send<ConfigView>("PUT", "/config", { changes }),
  pause: () => send<{ mode: string }>("POST", "/system/pause"),

  bought: (ideaId: number, body: { price: number; qty: number; commission?: number; filled_at?: string; note?: string }) =>
    send<unknown>("POST", `/ideas/${ideaId}/bought`, body),
  declined: (ideaId: number, reason: string) => send<unknown>("POST", `/ideas/${ideaId}/declined`, { reason }),
  sold: (positionId: number, body: { price: number; qty: number; commission?: number; reason?: string; alert_id?: number }) =>
    send<unknown>("POST", `/positions/${positionId}/sold`, body),
  stopRaised: (positionId: number, body: { new_stop?: number; alert_id?: number }) =>
    send<unknown>("POST", `/positions/${positionId}/stop-raised`, body),
  ignoreAlert: (alertId: number, reason: string) => send<unknown>("POST", `/alerts/${alertId}/ignore`, { reason }),
  explain: (ideaId: number) => send<Explanation>("POST", `/ideas/${ideaId}/explain`),
  resolveIncident: (component: string) => send<unknown>("POST", "/status/incidents/resolve", { component, note: "revisado en el dashboard" }),
  retireLesson: (id: string, note: string) => send<{ id: string; status: string }>("POST", `/lessons/${id}/retire`, { note }),
  pinLesson: (id: string, pinned: boolean) => send<{ id: string; pinned: boolean }>("POST", `/lessons/${id}/pin`, { pinned }),
  liftBrake: (name: string) => send<unknown>("POST", `/brakes/${name}/lift`, { note: "reactivado en el dashboard" }),
};
