import { type FormEvent, useCallback, useEffect, useState } from "react";
import { AuditHistoryPage } from "./features/audit/AuditHistoryPage";
import { AuthScreen } from "./features/auth/AuthScreen";
import { EvidenceGraphPage } from "./features/graph/EvidenceGraphPage";
import { TeamSettingsPage } from "./features/admin/TeamSettingsPage";
import { InvestigationsPage } from "./features/investigations/InvestigationsPage";
import { UploadPage } from "./features/onboarding/UploadPage";
import { QualityRecordsPage } from "./features/records/QualityRecordsPage";
import { HistoricalSearchPage } from "./features/search/HistoricalSearchPage";
import { AssistantPage } from "./features/assistant/AssistantPage";
import { OverviewPage } from "./features/overview/OverviewPage";
import { createOrganization, fetchHealth, fetchMe } from "./services/api";
import type { AuthTokenResponse, HealthStatus, MembershipSummary, UserSummary } from "./types/api";

type ActiveTab =
  | "overview"
  | "records"
  | "investigations"
  | "graph"
  | "search"
  | "assistant"
  | "onboarding"
  | "team"
  | "audit"
  | "foundation";

export function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("sqip_token"));
  const [user, setUser] = useState<UserSummary | null>(null);
  const [memberships, setMemberships] = useState<MembershipSummary[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string | null>(() =>
    localStorage.getItem("sqip_org_id")
  );
  const [activeTab, setActiveTab] = useState<ActiveTab>("overview");

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");
  const [isTestTenant, setIsTestTenant] = useState(false);
  const [orgError, setOrgError] = useState<string | null>(null);

  const activeMembership = memberships.find((m) => m.organization_id === activeOrgId) ?? null;

  const loadHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : "Backend health check unreachable");
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    void (async () => {
      try {
        const me = await fetchMe(token);
        if (cancelled) return;
        setUser(me.user);
        setMemberships(me.memberships);
        if (
          me.memberships.length > 0 &&
          !me.memberships.some((m) => m.organization_id === activeOrgId)
        ) {
          const firstOrg = me.memberships[0].organization_id;
          setActiveOrgId(firstOrg);
          localStorage.setItem("sqip_org_id", firstOrg);
        }
      } catch {
        if (cancelled) return;
        localStorage.removeItem("sqip_token");
        localStorage.removeItem("sqip_org_id");
        setToken(null);
        setUser(null);
        setMemberships([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [token, activeOrgId]);

  function handleAuthenticated(auth: AuthTokenResponse) {
    localStorage.setItem("sqip_token", auth.access_token);
    setToken(auth.access_token);
    setUser(auth.user);
    setMemberships(auth.memberships);
    if (auth.memberships.length > 0) {
      const firstId = auth.memberships[0].organization_id;
      setActiveOrgId(firstId);
      localStorage.setItem("sqip_org_id", firstId);
    }
  }

  function handleSignOut() {
    localStorage.removeItem("sqip_token");
    localStorage.removeItem("sqip_org_id");
    setToken(null);
    setUser(null);
    setMemberships([]);
    setActiveOrgId(null);
  }

  async function handleCreateOrg(e: FormEvent) {
    e.preventDefault();
    if (!token) return;
    setOrgError(null);
    try {
      const created = await createOrganization(token, {
        name: orgName,
        slug: orgSlug,
        is_test_tenant: isTestTenant,
        retention_days: 365,
      });
      const me = await fetchMe(token);
      setMemberships(me.memberships);
      setActiveOrgId(created.id);
      localStorage.setItem("sqip_org_id", created.id);
      setOrgName("");
      setOrgSlug("");
      setIsTestTenant(false);
    } catch (err) {
      setOrgError(err instanceof Error ? err.message : "Failed to create workspace");
    }
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <a href="#main-content" className="skip-link visually-hidden">
          Skip to main content
        </a>
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-300 bg-slate-900 font-mono text-xs font-semibold text-white">
              SQ
            </span>
            <div>
              <p className="text-sm font-semibold tracking-tight text-slate-900">
                Product Defect Investigation Intelligence Platform
              </p>
              <p className="text-xs text-slate-500">
                Milestone 3 · Curated NHTSA Onboarding &amp; Quality Records Explorer
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {user && memberships.length > 0 && (
              <div className="flex items-center gap-2">
                <label htmlFor="workspace-select" className="text-xs font-medium text-slate-600">
                  Workspace:
                </label>
                <select
                  id="workspace-select"
                  value={activeOrgId ?? ""}
                  onChange={(e) => {
                    setActiveOrgId(e.target.value);
                    localStorage.setItem("sqip_org_id", e.target.value);
                  }}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-900"
                >
                  {memberships.map((m) => (
                    <option key={m.organization_id} value={m.organization_id}>
                      {m.organization_name} ({m.role})
                      {m.is_test_tenant ? " [TEST]" : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {user && (
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-600">{user.email}</span>
                <button
                  type="button"
                  onClick={handleSignOut}
                  className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Sign Out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 gap-6 px-6 py-6">
        {user && (
          <aside className="w-60 shrink-0 hidden md:block">
            <nav aria-label="Primary" className="rounded-md border border-slate-200 bg-white p-2">
              <ul className="space-y-1">
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("overview")}
                    aria-current={activeTab === "overview" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "overview"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Overview
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("records")}
                    aria-current={activeTab === "records" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "records"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Quality Records
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("investigations")}
                    aria-current={activeTab === "investigations" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "investigations"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Investigations (8D)
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("graph")}
                    aria-current={activeTab === "graph" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "graph"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Evidence Graph
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("search")}
                    aria-current={activeTab === "search" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "search"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Historical Search
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("assistant")}
                    aria-current={activeTab === "assistant" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "assistant"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Investigation Assistant
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("onboarding")}
                    aria-current={activeTab === "onboarding" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "onboarding"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Data Onboarding
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("team")}
                    aria-current={activeTab === "team" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "team"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Team &amp; Settings
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("audit")}
                    aria-current={activeTab === "audit" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "audit"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    Audit History
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setActiveTab("foundation")}
                    aria-current={activeTab === "foundation" ? "page" : undefined}
                    className={`w-full text-left rounded px-3 py-2 text-sm font-medium ${
                      activeTab === "foundation"
                        ? "bg-slate-900 text-white"
                        : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    System Health
                  </button>
                </li>
              </ul>
            </nav>
          </aside>
        )}

        <main className="flex-1 space-y-6">
          {!token || !user ? (
            <AuthScreen onAuthenticated={handleAuthenticated} />
          ) : activeTab === "foundation" ? (
            <section className="rounded-md border border-slate-200 bg-white p-4 space-y-4">
              <div className="flex items-center justify-between">
                <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
                  System Foundation Status
                </h1>
                <button
                  type="button"
                  onClick={() => void loadHealth()}
                  disabled={healthLoading}
                  className="rounded border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
                >
                  {healthLoading ? "Checking..." : "Re-check"}
                </button>
              </div>
              {healthError && (
                <p role="alert" className="text-sm text-rose-800">{healthError}</p>
              )}
              {health && (
                <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  <div className="rounded border border-slate-200 p-3">
                    <dt className="text-xs text-slate-500">Status</dt>
                    <dd className="mt-1 font-mono font-medium">{health.status}</dd>
                  </div>
                  <div className="rounded border border-slate-200 p-3">
                    <dt className="text-xs text-slate-500">DB Role</dt>
                    <dd className="mt-1 font-mono font-medium">{health.database_role ?? "none"}</dd>
                  </div>
                  <div className="rounded border border-slate-200 p-3">
                    <dt className="text-xs text-slate-500">pgvector</dt>
                    <dd className="mt-1 font-mono font-medium">{health.pgvector_version ?? "none"}</dd>
                  </div>
                  <div className="rounded border border-slate-200 p-3">
                    <dt className="text-xs text-slate-500">Alembic Revision</dt>
                    <dd className="mt-1 font-mono text-xs font-medium">
                      {health.alembic_revision ?? "none"}
                    </dd>
                  </div>
                </dl>
              )}
            </section>
          ) : !activeMembership ? (
            <section className="mx-auto max-w-lg rounded-md border border-slate-200 bg-white p-6">
              <h1 id="main-content" tabIndex={-1} className="text-lg font-semibold text-slate-900">
                Create or Join an Organization Workspace
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Your account has no active workspace memberships yet. Create a workspace below.
              </p>
              <form onSubmit={handleCreateOrg} className="mt-4 space-y-4">
                <div>
                  <label htmlFor="org-name" className="block text-sm font-medium text-slate-700">
                    Organization Name
                  </label>
                  <input
                    id="org-name"
                    type="text"
                    required
                    minLength={2}
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="org-slug" className="block text-sm font-medium text-slate-700">
                    Slug (lowercase letters, digits, hyphens)
                  </label>
                  <input
                    id="org-slug"
                    type="text"
                    required
                    pattern="^[a-z0-9-]+$"
                    value={orgSlug}
                    onChange={(e) => setOrgSlug(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <input
                    id="org-is-test"
                    type="checkbox"
                    checked={isTestTenant}
                    onChange={(e) => setIsTestTenant(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  <label htmlFor="org-is-test" className="text-sm text-slate-700">
                    Mark as isolated test tenant (Security QA)
                  </label>
                </div>
                {orgError && (
                  <p role="alert" className="text-sm text-rose-800">{orgError}</p>
                )}
                <button
                  type="submit"
                  className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
                >
                  Create Workspace
                </button>
              </form>
            </section>
          ) : activeTab === "overview" ? (
            <OverviewPage
              token={token}
              organizationId={activeMembership.organization_id}
              onNavigate={(tab) => setActiveTab(tab)}
            />
          ) : activeTab === "records" ? (
            <QualityRecordsPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "investigations" ? (
            <InvestigationsPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "graph" ? (
            <EvidenceGraphPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "search" ? (
            <HistoricalSearchPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "assistant" ? (
            <AssistantPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "onboarding" ? (
            <UploadPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : activeTab === "team" ? (
            <TeamSettingsPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          ) : (
            <AuditHistoryPage
              token={token}
              organizationId={activeMembership.organization_id}
              currentUserRole={activeMembership.role}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
