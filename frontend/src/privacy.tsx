// Presentation mode: for sharing the screen. It hides every amount in dollars and every
// number of shares, and keeps percentages, R and the reasons.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import * as f from "./format";

const KEY = "vertice.presentation";

interface Privacy {
  hidden: boolean;
  toggle: () => void;
}

const Context = createContext<Privacy>({ hidden: false, toggle: () => {} });

function stored(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function PrivacyProvider({ children, initial }: { children: ReactNode; initial?: boolean }) {
  const [hidden, setHidden] = useState<boolean>(initial ?? stored());
  const toggle = useCallback(() => {
    setHidden((current) => {
      try {
        window.localStorage.setItem(KEY, current ? "0" : "1");
      } catch {
        /* a private window: the choice just does not persist */
      }
      return !current;
    });
  }, []);
  const value = useMemo(() => ({ hidden, toggle }), [hidden, toggle]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function usePrivacy(): Privacy {
  return useContext(Context);
}

function Hidden() {
  return (
    <span className="num text-muted" title="Oculto en modo presentación" aria-label="oculto">
      {f.HIDDEN}
    </span>
  );
}

/** An amount of the user's money. Hidden in presentation mode. */
export function Money({
  value,
  signed = false,
  digits = 2,
  className = "",
}: {
  value: number | null | undefined;
  signed?: boolean;
  digits?: number;
  className?: string;
}) {
  const { hidden } = usePrivacy();
  if (hidden) return <Hidden />;
  return (
    <span className={`num ${className}`}>{signed ? f.signedMoney(value) : f.money(value, digits)}</span>
  );
}

/** A number of shares: it gives the size away, so it is hidden too. */
export function Qty({ value, className = "" }: { value: number | null | undefined; className?: string }) {
  const { hidden } = usePrivacy();
  if (hidden) return <Hidden />;
  return <span className={`num ${className}`}>{f.qty(value)}</span>;
}

/** A market price. Never private, and never written with a "$". */
export function Price({ value, className = "" }: { value: number | null | undefined; className?: string }) {
  return <span className={`num ${className}`}>{f.price(value)}</span>;
}

/** Text written by the system or the AI, with amounts blanked in presentation mode. */
export function Words({ children }: { children: string | null | undefined }) {
  const { hidden } = usePrivacy();
  if (!children) return null;
  return <>{hidden ? f.maskText(children) : children}</>;
}

export function useMask(): (text: string | null | undefined) => string {
  const { hidden } = usePrivacy();
  return useCallback((text) => (text ? (hidden ? f.maskText(text) : text) : ""), [hidden]);
}
