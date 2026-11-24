// How numbers read everywhere in the dashboard. Prices never carry a "$": the sign is
// reserved for the user's own amounts, which the presentation mode hides.

const usd = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whole = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export const MINUS = "−";
export const HIDDEN = "•••";

export function price(value: number | null | undefined): string {
  return value == null ? "—" : usd.format(value);
}

export function money(value: number | null | undefined, digits = 2): string {
  if (value == null) return "—";
  const body = digits === 0 ? whole.format(Math.abs(value)) : usd.format(Math.abs(value));
  return `${value < 0 ? MINUS : ""}$${body}`;
}

export function signedMoney(value: number | null | undefined): string {
  if (value == null) return "—";
  return `${value < 0 ? MINUS : "+"}$${usd.format(Math.abs(value))}`;
}

export function pct(value: number | null | undefined, digits = 1): string {
  if (value == null) return "—";
  return `${value < 0 ? MINUS : "+"}${Math.abs(value).toFixed(digits)}%`;
}

export function plainPct(value: number | null | undefined, digits = 0): string {
  return value == null ? "—" : `${value.toFixed(digits)}%`;
}

export function r(value: number | null | undefined, digits = 2): string {
  if (value == null) return "—";
  return `${value < 0 ? MINUS : "+"}${Math.abs(value).toFixed(digits)}R`;
}

export function qty(value: number | null | undefined): string {
  if (value == null) return "—";
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}

/** Green for a gain, red for a loss, neutral for zero or unknown. */
export function tone(value: number | null | undefined): string {
  if (value == null || value === 0) return "text-soft";
  return value > 0 ? "text-gain" : "text-loss";
}

// Free text written by the system or the AI can mention amounts ("efectivo $491.00") and
// sizes ("5 acciones"). In presentation mode both are blanked out.
const AMOUNT = /[−-]?\$\s?\d[\d,]*(\.\d+)?/g;
const SHARES = /\d[\d,]*(\.\d+)?(?=\s+acci[oó]n(es)?\b)/g;

export function maskText(text: string): string {
  return text.replace(AMOUNT, HIDDEN).replace(SHARES, HIDDEN);
}

export function verdictLabel(verdict: string): string {
  return verdict.replace("_", " ");
}

export function timeLabel(iso: string | null | undefined, zone = "America/New_York"): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("es-MX", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(iso));
}

export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = iso.length === 10 ? new Date(`${iso}T12:00:00Z`) : new Date(iso);
  return new Intl.DateTimeFormat("es-MX", {
    timeZone: "America/New_York",
    weekday: "short",
    day: "numeric",
    month: "short",
  }).format(date);
}

export function agoLabel(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "sin datos";
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `hace ${seconds} s`;
  if (seconds < 3600) return `hace ${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `hace ${Math.round(seconds / 3600)} h`;
  return `hace ${Math.round(seconds / 86400)} d`;
}
