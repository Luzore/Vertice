// Live data: the main view is fetched once, and again every time the server says the
// database changed. The WebSocket only carries that signal; if it drops, a slow timer
// keeps the page fresh until it comes back.
import { useCallback, useEffect, useRef, useState } from "react";

const RECONNECT_MS = 2000;
const FALLBACK_MS = 15000;
const DEBOUNCE_MS = 120;

export type LinkState = "live" | "reconnecting";

export function useLive<T>(fetcher: () => Promise<T>): {
  data: T | null;
  error: string | null;
  link: LinkState;
  refresh: () => Promise<void>;
} {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [link, setLink] = useState<LinkState>("reconnecting");
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const refresh = useCallback(async () => {
    try {
      setData(await fetcherRef.current());
      setError(null);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "no se pudo leer el servidor");
    }
  }, []);

  useEffect(() => {
    let closed = false;
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let debounce: number | undefined;

    const changed = () => {
      window.clearTimeout(debounce);
      debounce = window.setTimeout(refresh, DEBOUNCE_MS);
    };
    const connect = () => {
      if (closed) return;
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${window.location.host}/ws`);
      socket.onopen = () => setLink("live");
      socket.onmessage = (event) => {
        try {
          if (JSON.parse(event.data).type === "changed") changed();
        } catch {
          /* not for us */
        }
      };
      socket.onclose = () => {
        setLink("reconnecting");
        if (!closed) retry = window.setTimeout(connect, RECONNECT_MS);
      };
    };

    void refresh();
    connect();
    const fallback = window.setInterval(refresh, FALLBACK_MS);
    const keepAlive = window.setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) socket.send("ping");
    }, 25000);
    return () => {
      closed = true;
      window.clearTimeout(retry);
      window.clearTimeout(debounce);
      window.clearInterval(fallback);
      window.clearInterval(keepAlive);
      socket?.close();
    };
  }, [refresh]);

  return { data, error, link, refresh };
}

/** One request for a page that does not need to be live. */
export function useFetch<T>(fetcher: () => Promise<T>, deps: unknown[]): {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
} {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetcher()
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setError(null);
        }
      })
      .catch((problem: unknown) => {
        if (!cancelled) setError(problem instanceof Error ? problem.message : "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, version]);
  return { data, error, loading, reload: () => setVersion((v) => v + 1) };
}
