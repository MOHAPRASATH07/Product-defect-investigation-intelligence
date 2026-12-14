import { useCallback, useEffect, useMemo, useState } from "react";
import {
  confirmGraphEdge,
  getDocumentPages,
  getGraphNeighborhood,
  listGraphAnchors,
  rebuildOrganizationGraph,
} from "../../services/api";
import type {
  DocumentPagesResponse,
  GraphAnchorSummary,
  GraphEdgeResponse,
  GraphNeighborhoodResponse,
  GraphNodeResponse,
  Role,
} from "../../types/api";

const FILTERABLE_EDGE_TYPES = [
  "INVESTIGATION_HAS_CAMPAIGN",
  "SUPPORTED_BY",
  "SUPERSEDES",
  "RELATED_TO",
  "SUPPLIES",
  "HAS_RECALL_REMEDY",
  "MANUFACTURES",
  "AFFECTS_COMPONENT",
  "AFFECTS_PART",
  "HAS_INCIDENT",
  "CONFIRMED_AS",
  "HAS_HYPOTHESIS",
];

interface EvidenceGraphPageProps {
  token: string;
  organizationId: string;
  currentUserRole: Role;
}

export function EvidenceGraphPage({
  token,
  organizationId,
  currentUserRole,
}: EvidenceGraphPageProps) {
  const canRebuild =
    currentUserRole === "org_admin" || currentUserRole === "quality_manager";
  const canConfirmEdges =
    currentUserRole === "quality_engineer" || currentUserRole === "quality_manager";

  const [anchors, setAnchors] = useState<GraphAnchorSummary[]>([]);
  const [totalOrgEdges, setTotalOrgEdges] = useState(0);
  const [anchorKey, setAnchorKey] = useState<string>("");
  const [depth, setDepth] = useState<1 | 2>(2);
  const [includeCandidates, setIncludeCandidates] = useState(true);
  const [selectedRelTypes, setSelectedRelTypes] = useState<string[]>([
    "INVESTIGATION_HAS_CAMPAIGN",
    "SUPPORTED_BY",
    "SUPERSEDES",
    "RELATED_TO",
    "SUPPLIES",
    "HAS_RECALL_REMEDY",
    "MANUFACTURES",
    "AFFECTS_COMPONENT",
    "AFFECTS_PART",
    "CONFIRMED_AS",
  ]);

  const [graph, setGraph] = useState<GraphNeighborhoodResponse | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<GraphEdgeResponse | null>(null);
  const [selectedNode, setSelectedNode] = useState<GraphNodeResponse | null>(null);
  const [edgeReviewNote, setEdgeReviewNote] = useState("");
  const [docPages, setDocPages] = useState<DocumentPagesResponse | null>(null);
  const [loadingAnchors, setLoadingAnchors] = useState(true);
  const [loadingGraph, setLoadingGraph] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAnchors = useCallback(async () => {
    setLoadingAnchors(true);
    setError(null);
    try {
      const res = await listGraphAnchors(token, organizationId);
      setAnchors(res.anchors);
      setTotalOrgEdges(res.total_edges);
      if (res.anchors.length > 0 && !anchorKey) {
        const preferred =
          res.anchors.find((a) => a.label === "PE22004") ??
          res.anchors.find((a) => a.label === "23V236000") ??
          res.anchors[0];
        setAnchorKey(`${preferred.entity_type}:${preferred.entity_id}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load graph anchors");
    } finally {
      setLoadingAnchors(false);
    }
  }, [token, organizationId, anchorKey]);

  useEffect(() => {
    setAnchorKey("");
    setGraph(null);
    setSelectedEdge(null);
    setSelectedNode(null);
  }, [organizationId]);

  useEffect(() => {
    void loadAnchors();
  }, [loadAnchors]);

  const loadNeighborhood = useCallback(async () => {
    if (!anchorKey) return;
    const sep = anchorKey.indexOf(":");
    if (sep <= 0) return;
    const entityType = anchorKey.slice(0, sep);
    const entityId = anchorKey.slice(sep + 1);

    setLoadingGraph(true);
    setError(null);
    setDocPages(null);
    try {
      const res = await getGraphNeighborhood(token, organizationId, entityType, entityId, {
        depth,
        maxNodes: 40,
        relationshipTypes: selectedRelTypes.length > 0 ? selectedRelTypes : undefined,
        includeCandidates,
      });
      setGraph(res);
      setSelectedNode(res.anchor);
      setSelectedEdge(res.edges[0] ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load graph neighborhood");
    } finally {
      setLoadingGraph(false);
    }
  }, [token, organizationId, anchorKey, depth, selectedRelTypes, includeCandidates]);

  useEffect(() => {
    if (anchorKey) {
      void loadNeighborhood();
    }
  }, [anchorKey, loadNeighborhood]);

  function toggleRelType(rel: string) {
    setSelectedRelTypes((prev) =>
      prev.includes(rel) ? prev.filter((r) => r !== rel) : [...prev, rel]
    );
  }

  async function handleRebuildGraph() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const summary = await rebuildOrganizationGraph(token, organizationId);
      setNotice(
        `Evidence graph rebuilt cleanly (${summary.total_edges} total edges: ${summary.edges_created} created, ${summary.edges_updated} updated).`
      );
      await loadAnchors();
      await loadNeighborhood();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to rebuild graph");
    } finally {
      setBusy(false);
    }
  }

  async function handleReviewEdge(edgeId: string, decision: "human_confirmed" | "rejected") {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await confirmGraphEdge(token, organizationId, edgeId, {
        decision,
        review_notes: edgeReviewNote.trim() || undefined,
      });
      setSelectedEdge(updated);
      setEdgeReviewNote("");
      setNotice(`Graph edge marked ${updated.verification_status}.`);
      await loadNeighborhood();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to review graph edge");
    } finally {
      setBusy(false);
    }
  }

  async function handleInspectDoc(docId: string) {
    setError(null);
    try {
      const res = await getDocumentPages(token, organizationId, docId);
      setDocPages(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inspect source PDF");
    }
  }

  // Deterministic hop-column layout for clean, readable SVG visualization
  const layout = useMemo(() => {
    if (!graph) {
      return {
        width: 820,
        height: 420,
        positions: new Map<string, { x: number; y: number }>(),
      };
    }
    const cols: Record<number, GraphNodeResponse[]> = { 0: [], 1: [], 2: [] };
    for (const node of graph.nodes) {
      const h = Math.min(2, Math.max(0, node.hop_distance));
      cols[h].push(node);
    }
    const maxColCount = Math.max(1, cols[0].length, cols[1].length, cols[2].length);
    const height = Math.max(360, maxColCount * 76 + 60);
    const width = 840;
    const xByHop: Record<number, number> = { 0: 120, 1: 420, 2: 710 };
    const positions = new Map<string, { x: number; y: number }>();

    for (const h of [0, 1, 2]) {
      const list = cols[h];
      const spacing = height / (list.length + 1);
      list.forEach((n, idx) => {
        positions.set(n.node_key, { x: xByHop[h], y: spacing * (idx + 1) });
      });
    }
    return { width, height, positions };
  }, [graph]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 id="main-content" tabIndex={-1} className="text-xl font-semibold text-slate-900">
            Evidence Graph Explorer (Screen 13)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Provenance-backed neighborhood traversal (`depth &le; 2`). Administrative joins,
            supersessions (`SUPERSEDES`), related campaigns (`RELATED_TO`), candidate suppliers
            (`SUPPLIES`), and verified root causes (`CONFIRMED_AS`) remain explicitly typed.
          </p>
        </div>

        {canRebuild && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleRebuildGraph()}
            className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {busy ? "Rebuilding…" : `Rebuild Graph (${totalOrgEdges} edges)`}
          </button>
        )}
      </div>

      {/* Controls & Edge Filters */}
      <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[260px]">
            <label htmlFor="graph-anchor-select" className="block text-xs font-medium text-slate-700">
              Starting Anchor Node ({anchors.length} available)
            </label>
            <select
              id="graph-anchor-select"
              value={anchorKey}
              disabled={loadingAnchors || anchors.length === 0}
              onChange={(e) => setAnchorKey(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              {anchors.length === 0 ? (
                <option value="">No graph anchors found</option>
              ) : (
                anchors.map((a) => (
                  <option
                    key={`${a.entity_type}:${a.entity_id}`}
                    value={`${a.entity_type}:${a.entity_id}`}
                  >
                    [{a.entity_type}] {a.label} {a.subtitle ? `— ${a.subtitle.slice(0, 55)}` : ""}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="graph-depth-select" className="block text-xs font-medium text-slate-700">
              Bounded Hop Depth
            </label>
            <select
              id="graph-depth-select"
              value={depth}
              onChange={(e) => setDepth(Number(e.target.value) as 1 | 2)}
              className="mt-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value={1}>1 hop</option>
              <option value={2}>2 hops (CTE max)</option>
            </select>
          </div>

          <label className="flex items-center gap-2 rounded border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800">
            <input
              type="checkbox"
              checked={includeCandidates}
              onChange={(e) => setIncludeCandidates(e.target.checked)}
            />
            Include Candidate Links (`candidate`)
          </label>
        </div>

        <div>
          <span className="block text-xs font-medium text-slate-700 mb-1.5">
            Filter Relationship Types (leave all unchecked for unrestricted)
          </span>
          <div className="flex flex-wrap gap-2">
            {FILTERABLE_EDGE_TYPES.map((rel) => {
              const checked = selectedRelTypes.includes(rel);
              return (
                <label
                  key={rel}
                  className={`flex items-center gap-1.5 rounded border px-2 py-1 text-xs font-mono cursor-pointer ${
                    checked
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleRelType(rel)}
                    className="sr-only"
                  />
                  <span>{rel}</span>
                </label>
              );
            })}
          </div>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {loadingGraph ? (
        <p className="text-sm text-slate-600">Running bounded recursive CTE traversal…</p>
      ) : !graph ? (
        <div className="rounded-md border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Select an anchor or rebuild the organization evidence graph to explore connections.
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left: Interactive Hop Graph SVG + Edge List */}
          <div className="lg:col-span-8 space-y-4">
            <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <span>
                  Anchor: <strong className="font-mono text-slate-900">{graph.anchor.label}</strong>{" "}
                  · {graph.nodes.length} nodes · {graph.edges.length} edges
                  {graph.truncated ? " (capped at max_nodes=40)" : ""}
                </span>
                <div className="flex flex-wrap gap-2">
                  <span className="inline-flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-slate-700" /> Structural / Official
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> Candidate
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-full bg-emerald-700" /> Confirmed / Causal
                  </span>
                </div>
              </div>

              <div className="overflow-x-auto rounded border border-slate-200 bg-slate-50">
                <svg
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  className="w-full min-w-[640px] h-auto"
                  role="img"
                  aria-label={`Evidence graph centered on ${graph.anchor.label}`}
                >
                  <defs>
                    <marker
                      id="sqip-arrow"
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
                    </marker>
                  </defs>

                  {graph.edges.map((edge) => {
                    const p1 = layout.positions.get(`${edge.source_type}:${edge.source_id}`);
                    const p2 = layout.positions.get(`${edge.target_type}:${edge.target_id}`);
                    if (!p1 || !p2) return null;
                    const isSelected = selectedEdge?.id === edge.id;
                    const stroke = edge.is_causal
                      ? "#047857"
                      : edge.verification_status === "candidate"
                      ? "#d97706"
                      : isSelected
                      ? "#0f172a"
                      : "#64748b";
                    const mx = (p1.x + p2.x) / 2;
                    const my = (p1.y + p2.y) / 2 - 6;
                    return (
                      <g
                        key={edge.id}
                        className="cursor-pointer"
                        onClick={() => setSelectedEdge(edge)}
                      >
                        <line
                          x1={p1.x}
                          y1={p1.y}
                          x2={p2.x}
                          y2={p2.y}
                          stroke={stroke}
                          strokeWidth={isSelected ? 3 : 1.75}
                          strokeDasharray={
                            edge.verification_status === "candidate" ? "5,4" : undefined
                          }
                          markerEnd="url(#sqip-arrow)"
                        />
                        <text
                          x={mx}
                          y={my}
                          textAnchor="middle"
                          fontSize="9"
                          fontFamily="monospace"
                          fill={isSelected ? "#0f172a" : "#334155"}
                          fontWeight={isSelected ? "700" : "500"}
                        >
                          {edge.relationship_type}
                        </text>
                      </g>
                    );
                  })}

                  {graph.nodes.map((node) => {
                    const pos = layout.positions.get(node.node_key);
                    if (!pos) return null;
                    const isSelected = selectedNode?.node_key === node.node_key;
                    const fill = node.is_anchor
                      ? "#0f172a"
                      : node.verification_status === "candidate"
                      ? "#fef3c7"
                      : node.verification_status === "human_confirmed"
                      ? "#d1fae5"
                      : "#ffffff";
                    const textColor = node.is_anchor ? "#ffffff" : "#0f172a";
                    const border = isSelected
                      ? "#0f172a"
                      : node.verification_status === "candidate"
                      ? "#d97706"
                      : "#94a3b8";
                    return (
                      <g
                        key={node.node_key}
                        className="cursor-pointer"
                        onClick={() => setSelectedNode(node)}
                      >
                        <rect
                          x={pos.x - 86}
                          y={pos.y - 20}
                          width={172}
                          height={40}
                          rx={6}
                          fill={fill}
                          stroke={border}
                          strokeWidth={isSelected || node.is_anchor ? 2.5 : 1.25}
                        />
                        <text
                          x={pos.x}
                          y={pos.y - 3}
                          textAnchor="middle"
                          fontSize="10"
                          fontFamily="monospace"
                          fontWeight="600"
                          fill={textColor}
                        >
                          {node.label.slice(0, 22)}
                        </text>
                        <text
                          x={pos.x}
                          y={pos.y + 11}
                          textAnchor="middle"
                          fontSize="8.5"
                          fill={node.is_anchor ? "#cbd5e1" : "#64748b"}
                        >
                          {node.entity_type} (hop {node.hop_distance})
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            </div>

            {/* Accessible Provenance Edge Table */}
            <div className="rounded-md border border-slate-200 bg-white overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-xs">
                <caption className="sr-only">
                  Traversed evidence graph edges for anchor {graph.anchor.label}
                </caption>
                <thead className="bg-slate-50">
                  <tr>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Source
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Relationship
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Target
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium text-slate-700">
                      Verification
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-slate-700">
                      Inspect
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {graph.edges.map((edge) => (
                    <tr
                      key={edge.id}
                      className={selectedEdge?.id === edge.id ? "bg-slate-100" : "hover:bg-slate-50"}
                    >
                      <td className="px-3 py-2 font-mono text-slate-900">
                        {edge.source_label ?? edge.source_type}
                      </td>
                      <td className="px-3 py-2 font-mono font-semibold text-slate-800">
                        {edge.relationship_type}
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-900">
                        {edge.target_label ?? edge.target_type}
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                            edge.verification_status === "human_confirmed"
                              ? "bg-emerald-100 text-emerald-800"
                              : edge.verification_status === "candidate"
                              ? "bg-amber-100 text-amber-800"
                              : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {edge.verification_status}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => setSelectedEdge(edge)}
                          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100"
                        >
                          Details
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right: Provenance & Evidence Inspector */}
          <div className="lg:col-span-4 space-y-4">
            {selectedNode && (
              <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700">
                      {selectedNode.entity_type}
                    </span>
                    <h2 className="mt-1 font-mono text-sm font-semibold text-slate-900">
                      {selectedNode.label}
                    </h2>
                  </div>
                  {!selectedNode.is_anchor && (
                    <button
                      type="button"
                      onClick={() =>
                        setAnchorKey(`${selectedNode.entity_type}:${selectedNode.entity_id}`)
                      }
                      className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                    >
                      Pivot Anchor
                    </button>
                  )}
                </div>
                {selectedNode.subtitle && (
                  <p className="text-xs text-slate-600">{selectedNode.subtitle}</p>
                )}
                {selectedNode.entity_type === "document" && (
                  <button
                    type="button"
                    onClick={() => void handleInspectDoc(selectedNode.entity_id)}
                    className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
                  >
                    Inspect Source PDF Text
                  </button>
                )}
              </div>
            )}

            <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">Selected Edge Provenance</h2>
              {!selectedEdge ? (
                <p className="text-xs text-slate-500">
                  Click any graph edge or table row to inspect provenance and verification rules.
                </p>
              ) : (
                <dl className="space-y-2 text-xs">
                  <div>
                    <dt className="text-slate-500">Relationship</dt>
                    <dd className="font-mono font-semibold text-slate-900">
                      {selectedEdge.source_label ?? selectedEdge.source_type} &rarr;{" "}
                      {selectedEdge.relationship_type} &rarr;{" "}
                      {selectedEdge.target_label ?? selectedEdge.target_type}
                    </dd>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-800">
                      Status: {selectedEdge.verification_status}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 font-medium ${
                        selectedEdge.is_causal
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      Causal Proof: {selectedEdge.is_causal ? "Yes (Confirmed)" : "No"}
                    </span>
                  </div>
                  <div>
                    <dt className="text-slate-500">Verification Rule</dt>
                    <dd className="font-mono text-slate-800 break-words">
                      {selectedEdge.verification_rule}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Source Field</dt>
                    <dd className="font-mono text-slate-800">{selectedEdge.source_field}</dd>
                  </div>
                  {selectedEdge.source_url_or_file && (
                    <div>
                      <dt className="text-slate-500">Source File / URL</dt>
                      <dd className="font-mono text-slate-800 break-all">
                        {selectedEdge.source_url_or_file}
                      </dd>
                    </div>
                  )}
                  {selectedEdge.evidence_excerpt && (
                    <div>
                      <dt className="text-slate-500">Evidence Excerpt</dt>
                      <dd className="mt-1 rounded border-l-4 border-slate-300 bg-slate-50 p-2 text-slate-800">
                        {selectedEdge.evidence_excerpt}
                      </dd>
                    </div>
                  )}
                  {selectedEdge.target_type === "document" && (
                    <button
                      type="button"
                      onClick={() => void handleInspectDoc(selectedEdge.target_id)}
                      className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
                    >
                      Inspect Linked PDF Pages
                    </button>
                  )}

                  {canConfirmEdges && selectedEdge.verification_status === "candidate" && (
                    <div className="space-y-2 border-t border-slate-200 pt-2">
                      <label htmlFor="edge-review-note" className="block text-xs font-medium text-slate-700">
                        Review Candidate Edge
                      </label>
                      <input
                        id="edge-review-note"
                        type="text"
                        value={edgeReviewNote}
                        onChange={(e) => setEdgeReviewNote(e.target.value)}
                        placeholder="Verification note…"
                        className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleReviewEdge(selectedEdge.id, "human_confirmed")}
                          className="rounded bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                        >
                          Confirm Link
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleReviewEdge(selectedEdge.id, "rejected")}
                          className="rounded border border-rose-300 bg-white px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                        >
                          Reject
                        </button>
                      </div>
                    </div>
                  )}
                </dl>
              )}
            </div>

            {docPages && (
              <div className="rounded-md border border-slate-200 bg-white p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-mono text-xs font-semibold text-slate-900">
                    {docPages.document.original_filename} ({docPages.total_pages} pages)
                  </h3>
                  <button
                    type="button"
                    onClick={() => setDocPages(null)}
                    className="text-xs text-slate-600 hover:text-slate-900"
                  >
                    Close
                  </button>
                </div>
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {docPages.pages.map((p) => (
                    <div key={p.id} className="rounded border border-slate-200 bg-slate-50 p-2 text-xs">
                      <p className="font-mono font-semibold text-slate-700">Page {p.page_number}</p>
                      <pre className="mt-1 whitespace-pre-wrap font-sans text-xs text-slate-800">
                        {p.extracted_text}
                      </pre>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
