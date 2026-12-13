export interface HealthStatus {
  status: string;
  environment: string;
  database_connected: boolean;
  database_role: string | null;
  pgvector_version: string | null;
  alembic_revision: string | null;
  detail: string | null;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/v1/health", {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });

  const payload = (await response.json()) as HealthStatus;
  if (!response.ok && payload.status !== "degraded") {
    throw new Error(`Unexpected health response (${response.status})`);
  }
  return payload;
}
