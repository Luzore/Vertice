import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import { api, setUnauthorizedHandler } from "./api";
import { Header } from "./components/Header";
import { Empty } from "./components/ui";
import { useLive } from "./live";
import { Login } from "./pages/Login";
import { MainView } from "./pages/Main";

const TickerPage = lazy(() => import("./pages/Ticker"));
const PerformancePage = lazy(() => import("./pages/Performance"));
const HistoryPage = lazy(() => import("./pages/History"));
const ConfigPage = lazy(() => import("./pages/Config"));
const LogPage = lazy(() => import("./pages/Log"));

function Shell({ onLogout }: { onLogout: () => void }) {
  const { data, error, link, refresh } = useLive(api.dashboard);
  const changed = useCallback(() => void refresh(), [refresh]);
  if (!data) {
    return (
      <main className="grid min-h-screen place-items-center px-4 text-soft">
        {error ? <Empty>No se pudo leer el servidor: {error}</Empty> : <span className="animate-pulse">Cargando VERTICE…</span>}
      </main>
    );
  }
  return (
    <>
      <Header header={data.header} link={link} onChanged={changed} onLogout={onLogout} />
      <main className="mx-auto max-w-[1500px] px-3 py-4 sm:px-5" data-ready="true">
        {error ? <p className="mb-3 rounded-lg border border-warn/40 bg-warn-soft px-3 py-2 text-[13px] text-warn">Sin conexión con el servidor: se muestra lo último que llegó.</p> : null}
        <Suspense fallback={<div className="h-40 animate-pulse rounded-2xl bg-panel" />}>
          <Routes>
            <Route path="/" element={<MainView data={data} onChanged={changed} />} />
            <Route path="/ticker/:ticker" element={<TickerPage />} />
            <Route path="/rendimiento" element={<PerformancePage />} />
            <Route path="/historial" element={<HistoryPage />} />
            <Route path="/configuracion" element={<ConfigPage />} />
            <Route path="/registro" element={<LogPage />} />
            <Route path="*" element={<Empty>Esta página no existe.</Empty>} />
          </Routes>
        </Suspense>
      </main>
      <footer className="mx-auto max-w-[1500px] px-3 pb-6 pt-2 text-[12px] text-muted sm:px-5">
        VERTICE solo recomienda: nunca envía órdenes a un broker. Datos de Alpaca (IEX, aproximación del precio consolidado), Finnhub, FRED y SEC EDGAR. No es asesoría financiera.
      </footer>
    </>
  );
}

export function App() {
  const [session, setSession] = useState<{ configured: boolean; authenticated: boolean } | null>(null);
  const check = useCallback(() => {
    api
      .session()
      .then(setSession)
      .catch(() => setSession({ configured: true, authenticated: false }));
  }, []);
  useEffect(() => {
    check();
    setUnauthorizedHandler(() => setSession((current) => (current ? { ...current, authenticated: false } : current)));
  }, [check]);
  if (!session) return null;
  if (!session.authenticated) return <Login configured={session.configured} onLoggedIn={check} />;
  return (
    <Shell
      onLogout={() => {
        void api.logout().finally(check);
      }}
    />
  );
}
