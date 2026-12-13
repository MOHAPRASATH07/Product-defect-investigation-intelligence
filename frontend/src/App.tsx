import { useCallback, useEffect, useState } from "react";
import { fetchHealth, type HealthStatus } from "./services/health";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; data: HealthStatus }
  | { kind: "error"; message: string };

const NAV_SECTIONS = [
  { label: "Foundation Status", active: true },
  { label: "Data Onboarding (M2–M4)", active: false },
  { label: "Quality Records (M4)", active: false },
  { label: "Investigations (M5)", active: false },
  { label: "Evidence Graph (M6)", active: false },
  { label: "Search & Assistant (M7–M8)", active: false },
];

export function App() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  const load = useCallback(async (signal?: AbortSignal) => {
    setState({ kind: "loading" });
    try {
      const data = await fetchHealth(signal);
      setState({ kind: "ready", data });
    } catch (err) {
      if (signal?.aborted) return;
      const message = err instanceof Error ? err.message : "Unable to reach backend API";
      setState({ kind: "error", message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <a href="#main-content" className="skip-link visually-hidden">
          Skip to main content
        </a>
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-300 bg-slate-900 font-mono text-xs font-semibold text-white">
              SQ
            </span>
            <div>
              <p className="text-sm font-semibold tracking-tight text-slate-900">
                Product Defect Investigation Intelligence Platform
              </p>
              <p className="text-xs text-slate-500">
                Milestone 0 · Engineering Foundation &amp; Runtime Verification
              </p>
            </div>
          </div>
          <span className="rounded border border-slate-200 bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-700">
            Zero-Synthetic-Data Policy
          </span>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 gap-6 px-6 py-6">
        <aside className="w-60 shrink-0 hidden md:block">
          <nav aria-label="Primary" className="rounded-md border border-slate-200 bg-white p-2">
            <ul className="space-y-1">
              {NAV_SECTIONS.map((item) => (
                <li key={item.label}>
                  {item.active ? (
                    <a
                      href="#main-content"
                      aria-current="page"
                      className="block rounded px-3 py-2 text-sm font-medium bg-slate-900 text-white"
                    >
                      {item.label}
                    </a>
                  ) : (
                    <span className="block rounded px-3 py-2 text-sm text-slate-400">
                      {item.label}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        </aside>

        <main className="flex-1 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
                System Foundation Connectivity
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Live status from <code className="font-mono text-xs">/api/v1/health</code> verifying
                PostgreSQL, pgvector, Alembic schema revision, and the non-owner runtime role.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void load()}
              disabled={state.kind === "loading"}
              className="rounded border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              {state.kind === "loading" ? "Checking..." : "Re-check Connection"}
            </button>
          </div>

          <section className="rounded-md border border-slate-200 bg-white">
            <div className="border-b border-slate-200 px-4 py-3">
              <h2 className="text-sm font-semibold text-slate-900">Backend &amp; Database Checks</h2>
            </div>

            <div className="p-4" aria-live="polite">
              {state.kind === "loading" && (
                <p className="text-sm text-slate-600">Querying FastAPI health endpoint...</p>
              )}

              {state.kind === "error" && (
                <div className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900">
                  <p className="font-medium">Backend API unreachable</p>
                  <p className="mt-1 font-mono text-xs">{state.message}</p>
                </div>
              )}

              {state.kind === "ready" && (
                <div className="space-y-4">
                  <div className="flex items-center gap-2">
                    <span
                      className={
                        state.data.status === "ok"
                          ? "inline-flex items-center rounded border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800"
                          : "inline-flex items-center rounded border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-900"
                      }
                    >
                      Status: {state.data.status.toUpperCase()}
                    </span>
                    <span className="text-xs text-slate-500">
                      Environment: <span className="font-mono">{state.data.environment}</span>
                    </span>
                  </div>

                  <table className="w-full border-collapse text-left text-sm">
                    <caption className="visually-hidden">
                      Live database and extension verification results
                    </caption>
                    <thead>
                      <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Component
                        </th>
                        <th scope="col" className="py-2 font-medium">
                          Observed Value
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      <tr>
                        <th scope="row" className="py-2.5 pr-4 font-medium text-slate-700">
                          PostgreSQL Connection
                        </th>
                        <td className="py-2.5 font-mono text-xs text-slate-900">
                          {state.data.database_connected ? "connected" : "disconnected"}
                        </td>
                      </tr>
                      <tr>
                        <th scope="row" className="py-2.5 pr-4 font-medium text-slate-700">
                          Runtime DB Role
                        </th>
                        <td className="py-2.5 font-mono text-xs text-slate-900">
                          {state.data.database_role ?? "Unknown"}
                        </td>
                      </tr>
                      <tr>
                        <th scope="row" className="py-2.5 pr-4 font-medium text-slate-700">
                          pgvector Extension
                        </th>
                        <td className="py-2.5 font-mono text-xs text-slate-900">
                          {state.data.pgvector_version ?? "Not Installed"}
                        </td>
                      </tr>
                      <tr>
                        <th scope="row" className="py-2.5 pr-4 font-medium text-slate-700">
                          Alembic Revision
                        </th>
                        <td className="py-2.5 font-mono text-xs text-slate-900">
                          {state.data.alembic_revision ?? "Not Applied"}
                        </td>
                      </tr>
                    </tbody>
                  </table>

                  {state.data.detail && (
                    <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      <span className="font-semibold">Detail: </span>
                      <span className="font-mono">{state.data.detail}</span>
                    </div>
                  )}
                </div>
              )}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}

export default App;
