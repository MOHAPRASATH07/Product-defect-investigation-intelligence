import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { OverviewPage } from "../features/overview/OverviewPage";
import type { OverviewResponse } from "../types/api";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mockJsonResponse(body: unknown) {
  const serialized = JSON.stringify(body);
  return {
    ok: true,
    status: 200,
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => serialized,
  };
}

describe("SQIP Frontend Core Regression Checks", () => {
  it("renders AuthScreen and probes backend health on unauthenticated boot", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      mockJsonResponse({
        status: "ok",
        environment: "test",
        database_connected: true,
        database_role: "sqip_app",
        pgvector_version: "1.0.0",
        alembic_revision: "0010_m7_assistant_model_runs",
        detail: null,
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(await screen.findByText(/Sign in to SQIP Workspace/i)).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  });

  it("renders SQL overview counts cleanly and preserves N/A verified CAPA honesty", async () => {
    const payload: OverviewResponse = {
      organization_id: "11111111-1111-1111-1111-111111111111",
      open_investigations_count: 2,
      pending_hypothesis_approvals_count: 1,
      overdue_corrective_actions_count: 0,
      total_quality_records: 496,
      total_recall_campaigns: 49,
      total_evidence_items: 551,
      total_graph_edges: 240,
      total_model_runs: 14,
      unresolved_validation_warnings_count: 3,
      verified_capa_count: 0,
      verified_capa_effectiveness_rate: null,
      verified_capa_status_label: "Not Applicable / No Verified Records",
      recent_incidents: [],
      recent_import_batches: [],
      recent_investigations: [],
      recent_audit_events: [],
    };
    const fetchMock = vi.fn().mockResolvedValue(mockJsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);

    const onNavigate = vi.fn();
    render(
      <OverviewPage
        token="test-token"
        organizationId={payload.organization_id}
        onNavigate={onNavigate}
      />
    );

    expect(await screen.findByText("Not Applicable / No Verified Records")).toBeInTheDocument();
    expect(screen.getByText("496")).toBeInTheDocument();
    expect(screen.getByText(/49\s+recall campaigns/i)).toBeInTheDocument();
  });
});
