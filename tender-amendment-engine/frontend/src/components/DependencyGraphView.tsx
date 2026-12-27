import { useMemo, useState } from 'react'
import { AlertTriangle, GitFork, Network, ShieldAlert } from 'lucide-react'
import type { ClauseGraphNode, ClauseRelationType, DependencyGraphResponse } from '../types'

const REL_COLOR: Record<ClauseRelationType, string> = {
  REFERENCES: '#14b8a6',
  DEPENDS_ON: '#f59e0b',
  SUPPORTS: '#34d399',
  CONTRADICTS: '#ef4444',
  QUALIFIES: '#a78bfa',
  REQUIRES_DOCUMENTATION_FOR: '#38bdf8',
}

const REL_BADGE: Record<ClauseRelationType, string> = {
  REFERENCES: 'border-teal-200 bg-teal-50 text-teal-900',
  DEPENDS_ON: 'border-amber-200 bg-amber-50 text-amber-900',
  SUPPORTS: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  CONTRADICTS: 'border-red-200 bg-red-50 text-red-800',
  QUALIFIES: 'border-slate-300 bg-slate-100 text-slate-800',
  REQUIRES_DOCUMENTATION_FOR: 'border-teal-200 bg-teal-50 text-teal-900',
}

function layoutNodes(nodes: ClauseGraphNode[]) {
  const width = 760
  const height = 430
  const cx = width / 2
  const cy = height / 2
  const coords = new Map<string, { x: number; y: number }>()

  if (nodes.length === 1) {
    coords.set(nodes[0].clause_id, { x: cx, y: cy })
    return { width, height, coords }
  }

  // Group into concentric rings: DIRECT inner, INDIRECT middle, NONE outer
  const direct = nodes.filter((n) => n.impact_type === 'DIRECT')
  const indirect = nodes.filter((n) => n.impact_type === 'INDIRECT')
  const other = nodes.filter((n) => n.impact_type === 'NONE')

  const placeRing = (group: ClauseGraphNode[], rx: number, ry: number, phase = -Math.PI / 2) => {
    if (group.length === 0) return
    if (group.length === 1 && rx < 120) {
      coords.set(group[0].clause_id, { x: cx, y: cy })
      return
    }
    group.forEach((n, idx) => {
      const angle = phase + (2 * Math.PI * idx) / group.length
      coords.set(n.clause_id, {
        x: Math.round(cx + rx * Math.cos(angle)),
        y: Math.round(cy + ry * Math.sin(angle)),
      })
    })
  }

  if (direct.length === 0 && indirect.length === 0) {
    placeRing(other, 270, 155)
  } else {
    placeRing(direct, direct.length <= 2 ? 95 : 115, direct.length <= 2 ? 55 : 70)
    placeRing(indirect, 225, 130, -Math.PI / 3)
    placeRing(other, 320, 175, -Math.PI / 5)
  }

  return { width, height, coords }
}

function shortId(id: string): string {
  return id.length > 16 ? `${id.slice(0, 14)}…` : id
}

export function DependencyGraphView({
  graph,
}: {
  graph?: DependencyGraphResponse | null
}) {
  const [selectedId, setSelectedId] = useState<string | null>(
    () => graph?.nodes.find((n) => n.impact_type === 'DIRECT')?.clause_id ?? graph?.nodes[0]?.clause_id ?? null,
  )
  const [relFilter, setRelFilter] = useState<string>('ALL')
  const [impactFilter, setImpactFilter] = useState<string>('ALL')

  const visibleNodes = useMemo(() => {
    if (!graph) return []
    if (impactFilter === 'ALL') return graph.nodes
    if (impactFilter === 'IMPACTED') return graph.nodes.filter((n) => n.impact_type !== 'NONE')
    return graph.nodes.filter((n) => n.impact_type === impactFilter)
  }, [graph, impactFilter])

  const visibleNodeSet = useMemo(() => new Set(visibleNodes.map((n) => n.clause_id)), [visibleNodes])

  const visibleEdges = useMemo(() => {
    if (!graph) return []
    return graph.edges.filter((e) => {
      if (!visibleNodeSet.has(e.source_clause_id) || !visibleNodeSet.has(e.target_clause_id)) return false
      if (relFilter === 'CONTRADICTS') return e.relationship_type === 'CONTRADICTS'
      if (relFilter === 'UNCERTAIN') return e.needs_human_review
      if (relFilter !== 'ALL' && e.relationship_type !== relFilter) return false
      return true
    })
  }, [graph, visibleNodeSet, relFilter])

  const layout = useMemo(() => layoutNodes(visibleNodes), [visibleNodes])

  if (!graph || graph.nodes.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-600">
        No clause dependency graph available yet. Compare a tender and corrigendum to build relationship intelligence.
      </div>
    )
  }

  const activeId =
    selectedId && visibleNodeSet.has(selectedId)
      ? selectedId
      : visibleNodes[0]?.clause_id ?? null
  const selectedNode = graph.nodes.find((n) => n.clause_id === activeId) ?? null
  const connectedEdges = selectedNode
    ? graph.edges.filter(
        (e) => e.source_clause_id === selectedNode.clause_id || e.target_clause_id === selectedNode.clause_id,
      )
    : []

  return (
    <div className="space-y-6">
      {/* KPI row */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Clauses (nodes)</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{graph.total_nodes}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Verified links</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{graph.total_edges}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-red-700">Direct impacts</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-red-800">{graph.direct_impacts_count}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-amber-800">Indirect impacts</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-amber-900">{graph.indirect_impacts_count}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Contradictions</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{graph.contradictions_count}</p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter graph nodes">
          {[
            ['ALL', 'All clauses'],
            ['IMPACTED', 'Direct + Indirect'],
            ['DIRECT', 'Direct only'],
            ['INDIRECT', 'Indirect only'],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={impactFilter === key}
              onClick={() => setImpactFilter(key)}
              className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 aria-pressed:border-teal-600 aria-pressed:bg-teal-50 aria-pressed:text-teal-900"
            >
              {label}
            </button>
          ))}
        </div>

        <select
          aria-label="Filter relationships"
          value={relFilter}
          onChange={(e) => setRelFilter(e.target.value)}
          className="ml-auto rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700"
        >
          <option value="ALL">All relationship types</option>
          <option value="REFERENCES">REFERENCES</option>
          <option value="DEPENDS_ON">DEPENDS_ON</option>
          <option value="SUPPORTS">SUPPORTS</option>
          <option value="CONTRADICTS">CONTRADICTS</option>
          <option value="QUALIFIES">QUALIFIES</option>
          <option value="REQUIRES_DOCUMENTATION_FOR">REQUIRES_DOCUMENTATION_FOR</option>
          <option value="UNCERTAIN">Needs human review</option>
        </select>
      </div>

      {/* Main Graph + Inspector Split */}
      <div className="grid gap-4 lg:grid-cols-[1.45fr_1fr]">
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800">
              <Network className="size-4 text-teal-700" aria-hidden />
              Interactive Tender Dependency Graph
            </span>
            <span>Engine: {graph.graph_engine} · Click a clause to inspect</span>
          </div>

          <svg
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            className="h-auto w-full rounded-lg border border-slate-200 bg-slate-50"
            role="img"
            aria-label="Tender clause dependency graph"
          >
            <defs>
              {Object.entries(REL_COLOR).map(([rel, color]) => (
                <marker
                  key={rel}
                  id={`arrow-${rel}`}
                  viewBox="0 0 10 10"
                  refX="22"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill={color} />
                </marker>
              ))}
            </defs>

            {/* Edges */}
            {visibleEdges.map((edge) => {
              const p1 = layout.coords.get(edge.source_clause_id)
              const p2 = layout.coords.get(edge.target_clause_id)
              if (!p1 || !p2) return null
              const isHighlighted =
                activeId === edge.source_clause_id || activeId === edge.target_clause_id
              const opacity = activeId ? (isHighlighted ? 0.95 : 0.2) : 0.72
              const color = REL_COLOR[edge.relationship_type]
              return (
                <g key={edge.edge_id} opacity={opacity}>
                  <line
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke={color}
                    strokeWidth={isHighlighted ? 2.5 : 1.5}
                    strokeDasharray={edge.needs_human_review ? '5 4' : undefined}
                    markerEnd={`url(#arrow-${edge.relationship_type})`}
                  />
                  {isHighlighted && (
                    <text
                      x={(p1.x + p2.x) / 2}
                      y={(p1.y + p2.y) / 2 - 6}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#0f172a"
                      stroke="#f8fafc"
                      strokeWidth="3"
                      paintOrder="stroke"
                      fontWeight="600"
                    >
                      {edge.relationship_type.replace(/_/g, ' ')}
                    </text>
                  )}
                </g>
              )
            })}

            {/* Nodes */}
            {visibleNodes.map((node) => {
              const pt = layout.coords.get(node.clause_id)
              if (!pt) return null
              const isSelected = activeId === node.clause_id
              const stroke =
                node.impact_type === 'DIRECT'
                  ? '#ef4444'
                  : node.impact_type === 'INDIRECT'
                    ? '#f59e0b'
                    : '#64748b'
              const fill =
                node.impact_type === 'DIRECT'
                  ? '#321f1f'
                  : node.impact_type === 'INDIRECT'
                    ? '#322819'
                    : '#1b1d1b'
              return (
                <g
                  key={node.clause_id}
                  transform={`translate(${pt.x}, ${pt.y})`}
                  onClick={() => setSelectedId(node.clause_id)}
                  className="cursor-pointer"
                  role="button"
                  tabIndex={0}
                  aria-label={`${node.clause_id}, ${node.impact_type} impact`}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      setSelectedId(node.clause_id)
                    }
                  }}
                >
                  <circle
                    r={isSelected ? 24 : node.impact_type === 'DIRECT' ? 21 : 18}
                    fill={fill}
                    stroke={stroke}
                    strokeWidth={isSelected ? 3.5 : 2}
                    strokeDasharray={node.impact_type === 'INDIRECT' ? '4 2' : undefined}
                  />
                  <text
                    textAnchor="middle"
                    dy="3"
                    fontSize="8.5"
                    fill="#f3f6f0"
                    fontWeight="600"
                  >
                    {node.impact_type === 'DIRECT'
                      ? 'DIR'
                      : node.impact_type === 'INDIRECT'
                        ? `IND+${node.hop_distance}`
                        : `p.${node.page_number}`}
                  </text>
                  <text
                    textAnchor="middle"
                    y={32}
                    fontSize="9.5"
                    fill={isSelected ? '#0f766e' : '#334155'}
                    stroke="#f8fafc"
                    strokeWidth="2.5"
                    paintOrder="stroke"
                    fontWeight={isSelected ? '700' : '500'}
                  >
                    {shortId(node.clause_id)}
                  </text>
                </g>
              )
            })}
          </svg>

          {/* Legend */}
          <div className="mt-3 flex flex-wrap gap-3 text-[11px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-full border-2 border-red-500 bg-red-50" /> Direct impact
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-full border-2 border-dashed border-amber-500 bg-amber-50" /> Indirect impact
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-full border-2 border-slate-400 bg-slate-100" /> Unaffected
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 border-t border-dashed border-slate-400" /> Needs review
            </span>
          </div>
        </section>

        {/* Inspector Panel */}
        <aside className="rounded-xl border border-slate-200 bg-white p-5 text-xs">
          {!selectedNode ? (
            <p className="text-slate-600">Click any clause node in the graph to inspect its relationships.</p>
          ) : (
            <div className="space-y-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-slate-900">{selectedNode.clause_id}</h3>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                      selectedNode.impact_type === 'DIRECT'
                        ? 'border-red-200 bg-red-50 text-red-800'
                        : selectedNode.impact_type === 'INDIRECT'
                          ? 'border-amber-200 bg-amber-50 text-amber-900'
                          : 'border-slate-200 bg-slate-50 text-slate-600'
                    }`}
                  >
                    {selectedNode.impact_type === 'NONE'
                      ? 'Not directly affected'
                      : `${selectedNode.impact_type}${selectedNode.hop_distance > 0 ? ` (${selectedNode.hop_distance} hop)` : ''}`}
                  </span>
                </div>
                <p className="mt-1 text-slate-500">
                  {selectedNode.title || selectedNode.section_heading || 'Clause'} · Page {selectedNode.page_number}
                </p>
                {selectedNode.impact_reason && (
                  <p className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-slate-700">
                    {selectedNode.impact_reason}
                  </p>
                )}
              </div>

              {selectedNode.entities.length > 0 && (
                <div>
                  <h4 className="mb-1.5 font-semibold text-slate-700">Extracted entities</h4>
                  <div className="flex flex-wrap gap-1">
                    {selectedNode.entities.map((ent) => (
                      <span
                        key={ent}
                        className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-700"
                      >
                        {ent.replace(/_/g, ' ')}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <h4 className="mb-2 inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <GitFork className="size-3.5 text-teal-700" aria-hidden />
                  Connected clauses ({connectedEdges.length})
                </h4>
                {connectedEdges.length === 0 ? (
                  <p className="text-slate-500">
                    No contextual relationships detected for this clause (unrelated clauses are intentionally not linked).
                  </p>
                ) : (
                  <ul className="space-y-2.5">
                    {connectedEdges.map((edge) => {
                      const isOutgoing = edge.source_clause_id === selectedNode.clause_id
                      const otherId = isOutgoing ? edge.target_clause_id : edge.source_clause_id
                      return (
                        <li key={edge.edge_id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${REL_BADGE[edge.relationship_type]}`}>
                              {edge.relationship_type}
                            </span>
                            <span className="text-slate-500">{isOutgoing ? '→' : '←'}</span>
                            <button
                              type="button"
                              onClick={() => setSelectedId(otherId)}
                              className="font-semibold text-teal-700 hover:underline"
                            >
                              {otherId}
                            </button>
                            <span className="ml-auto tabular-nums text-slate-500">
                              {Math.round(edge.confidence * 100)}%
                            </span>
                          </div>
                          <p className="mt-1.5 text-slate-700">{edge.reason}</p>
                          <p className="mt-1 text-[11px] text-slate-500">
                            Evidence (p.{edge.source_page} → p.{edge.target_page}): “{edge.evidence_excerpt}”
                          </p>
                          {edge.needs_human_review && (
                            <p className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-amber-800">
                              <AlertTriangle className="size-3" aria-hidden /> Uncertain dependency — review required
                            </p>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            </div>
          )}
        </aside>
      </div>

      {/* Propagated Indirect Impacts List */}
      {graph.indirect_impacts.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2">
            <ShieldAlert className="size-4 text-amber-600" aria-hidden />
            <h3 className="text-sm font-semibold text-slate-900">
              Inferred Indirect Clause Impacts ({graph.indirect_impacts.length})
            </h3>
          </div>
          <ul className="space-y-2.5 text-xs">
            {graph.indirect_impacts.map((ind) => (
              <li
                key={`${ind.source_amended_clause_id}-${ind.affected_clause_id}-${ind.relationship_type}`}
                className="rounded-lg border border-amber-200 bg-amber-50 p-3"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedId(ind.affected_clause_id)}
                    className="font-semibold text-amber-900 hover:underline"
                  >
                    {ind.affected_clause_id}
                  </button>
                  <span className="rounded border border-amber-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                    INDIRECT · {ind.hop_distance} hop
                  </span>
                  <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                    {ind.relationship_type}
                  </span>
                  <span className="ml-auto tabular-nums text-amber-800">
                    {Math.round(ind.confidence * 100)}% conf
                    {ind.needs_human_review ? ' · review' : ''}
                  </span>
                </div>
                <p className="mt-1.5 text-amber-900">{ind.reason}</p>
                <p className="mt-1 text-[11px] text-amber-800">
                  Source p.{ind.source_page} / Target p.{ind.target_page} · “{ind.evidence_excerpt}”
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
