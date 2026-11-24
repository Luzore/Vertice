import { useState, type FormEvent } from "react";
import { api } from "../api";
import { Button, inputClass } from "../components/ui";

export function Login({ configured, onLoggedIn }: { configured: boolean; onLoggedIn: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(password);
      onLoggedIn();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "no se pudo entrar");
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="grid min-h-screen place-items-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl border border-line bg-panel p-6">
        <div className="text-[19px] font-semibold tracking-[0.14em]">VERTICE</div>
        <p className="mt-1 text-[14px] text-soft">Asesor de swing trading. Solo recomienda: nunca envía órdenes.</p>
        {configured ? (
          <>
            <label className="mt-5 block">
              <span className="mb-1 block text-[13px] font-medium">Contraseña</span>
              <input type="password" autoComplete="current-password" autoFocus className={inputClass} value={password} onChange={(e) => setPassword(e.target.value)} required />
            </label>
            {error ? (
              <p role="alert" className="mt-3 text-[14px] text-loss">
                {error}
              </p>
            ) : null}
            <Button type="submit" variant="primary" className="mt-4 w-full" disabled={busy || !password}>
              {busy ? "Entrando…" : "Entrar"}
            </Button>
          </>
        ) : (
          <p className="mt-5 rounded-lg border border-warn/40 bg-warn-soft px-3 py-2 text-[14px] text-warn">
            Falta la contraseña del dashboard. Escribe <code className="num">DASHBOARD_PASSWORD=</code> con una contraseña larga en el archivo <code className="num">.env</code> y reinicia el servidor.
          </p>
        )}
      </form>
    </main>
  );
}
