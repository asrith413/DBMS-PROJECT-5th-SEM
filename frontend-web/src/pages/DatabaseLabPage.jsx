import { useEffect, useState } from 'react'
import {
  Activity,
  Cpu,
  Database,
  GitBranch,
  HardDrive,
  Layers,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Table2,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'

import Button from '../components/common/Button'
import PageHeader from '../components/common/PageHeader'
import StatCard from '../components/common/StatCard'
import { ErrorState, LoadingState } from '../components/common/States'
import IsolationDemo from '../components/lab/IsolationDemo'
import { api } from '../services/api'

const LAB_TABS = [
  { id: 'overview', label: 'A. Overview', icon: Database },
  { id: 'er', label: 'B. ER Diagram', icon: GitBranch },
  { id: 'schema', label: 'C. Schema Explorer', icon: Table2 },
  { id: 'normalization', label: 'D. Normalization Lab', icon: Layers },
  { id: 'playground', label: 'E. SQL Playground', icon: Play },
  { id: 'profiler', label: 'F. Query Profiler', icon: Cpu },
  { id: 'tx', label: 'G. Transaction Sim', icon: Activity },
  { id: 'concurrency', label: 'H. Concurrency Lab', icon: RefreshCw },
  { id: 'integrity', label: 'I. Integrity Lab', icon: ShieldAlert },
  { id: 'security', label: 'J. Security & RLS', icon: Lock },
  { id: 'hybrid', label: 'K. Hybrid Explorer', icon: HardDrive },
  { id: 'backup', label: 'L. Backup Lab', icon: ShieldCheck },
]

const NORMALIZATION_STEPS = [
  {
    stage: 'UNF -> 1NF',
    title: 'Eliminate Repeating Groups & Non-Atomic Lists',
    fd: '{incident_id} -> {title, status, reported_date, ...}',
    explanation: 'Comma-separated asset IDs, analyst names, and threat actors are decomposed into atomic rows in incident_assets, incident_assignment, and incident_threat_actors.',
  },
  {
    stage: '1NF -> 2NF',
    title: 'Remove Partial Functional Dependencies',
    fd: '{incident_id, asset_id} -> impact_type  |  asset_id -> {name, ip_address}',
    explanation: 'In composite-key junction tables, asset attributes depend only on asset_id and stay in assets; impact_type depends on the full composite key (incident_id, asset_id).',
  },
  {
    stage: '2NF -> 3NF',
    title: 'Eliminate Transitive Dependencies',
    fd: 'incident_id -> severity_id -> {response_sla_hours, resolution_sla_hours}',
    explanation: 'Lookup tables (incident_types, severity, departments, expertise, asset_types, assignment_roles) and versioned sla_policies ensure non-key attributes depend only on the primary key.',
  },
  {
    stage: '3NF -> BCNF',
    title: 'Every Determinant is a Candidate Key',
    fd: 'All non-trivial FDs X -> Y have superkey X',
    explanation: 'Separating analysts (1:0..1 subtype), users.email (unique), and partial unique index uq_incident_assignment_active_analyst guarantees Boyce-Codd Normal Form.',
  },
]

// Same colours as Badge, which index.css adapts for light mode.
const normalFormStyle = (normalForm) => (
  normalForm.startsWith('2NF')
    ? 'border-yellow-500/40 bg-yellow-500/10 text-yellow-200'
    : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
)

export default function DatabaseLabPage() {
  const [activeTab, setActiveTab] = useState('overview')
  const [overview, setOverview] = useState(null)
  const [schema, setSchema] = useState([])
  const [relationships, setRelationships] = useState([])
  const [normalization, setNormalization] = useState(null)
  const [selectedNormTable, setSelectedNormTable] = useState('users')
  const [selectedEntity, setSelectedEntity] = useState('incidents')
  const [erZoom, setErZoom] = useState(1)
  const [presets, setPresets] = useState([])
  const [selectedPreset, setSelectedPreset] = useState('inner_join_3_tables')
  const [playgroundResult, setPlaygroundResult] = useState(null)
  const [txSim, setTxSim] = useState(null)
  const [concurrencySim, setConcurrencySim] = useState(null)
  const [integrityResult, setIntegrityResult] = useState(null)
  const [hybridData, setHybridData] = useState(null)
  const [backupsData, setBackupsData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    Promise.all([api.dbLab.overview(), api.dbLab.schema(), api.dbLab.presets(), api.dbLab.normalization()])
      .then(([ov, sc, pr, nm]) => {
        if (!active) return
        setOverview(ov)
        setSchema(sc.entities || [])
        setRelationships(sc.relationships || [])
        setPresets(pr || [])
        setNormalization(nm || null)
      })
      .catch((err) => { if (active) setError(err) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (activeTab === 'hybrid' && !hybridData) {
      api.dbLab.hybrid().then(setHybridData).catch(() => {})
    } else if (activeTab === 'backup' && !backupsData) {
      api.dbLab.backups().then(setBackupsData).catch(() => {})
    }
  }, [activeTab, backupsData, hybridData])

  const runPreset = async (id = selectedPreset) => {
    setBusy(true)
    try {
      setPlaygroundResult(await api.dbLab.runPreset(id, true))
    } finally {
      setBusy(false)
    }
  }

  const runTxSim = async () => {
    setBusy(true)
    try {
      setTxSim(await api.dbLab.simulateTransaction())
    } finally {
      setBusy(false)
    }
  }

  const runConcurrency = async () => {
    setBusy(true)
    try {
      setConcurrencySim(await api.dbLab.simulateConcurrency())
    } finally {
      setBusy(false)
    }
  }

  const runIntegrity = async (scenario) => {
    setBusy(true)
    try {
      setIntegrityResult(await api.dbLab.simulateIntegrity(scenario))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <LoadingState label="Initializing Database Intelligence Lab…" />
  if (error) return <ErrorState error={error} title="Unable to load Database Intelligence Lab" />

  const currentEntity = schema.find((e) => e.table_name === selectedEntity) || schema[0]

  return (
    <div>
      <PageHeader
        eyebrow="CIMS 2.0 // Academic DBMS Workbench"
        title="Database Intelligence Lab"
        description="Live PostgreSQL 16 + MongoDB 8.0 introspection, interactive ER schema, normalization proofs, query profiler, and ACID/concurrency simulations."
      />

      <div className="mb-5 overflow-x-auto rounded-md border border-slate-700/70 bg-navy-850/90 p-1.5" role="tablist" aria-label="Database Intelligence Lab modules">
        <div className="flex min-w-max gap-1">
          {LAB_TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={activeTab === id}
              onClick={() => setActiveTab(id)}
              className={`inline-flex min-h-9 items-center gap-1.5 rounded border px-3 py-1.5 font-mono text-xs font-medium transition ${activeTab === id ? 'border-cyan-400/50 bg-cyan-400/10 text-cyan-300' : 'border-transparent text-slate-400 hover:bg-white/[0.04] hover:text-slate-100'}`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
      </div>

      {activeTab === 'overview' && overview && (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Relational Tables" value={overview.tables_count} icon={Table2} tone="cyan" detail={`${overview.relationships_count} FK relationships`} />
            <StatCard label="Total Rows (PG)" value={overview.total_records} icon={Database} tone="blue" detail={overview.db_size_bytes ? `${Math.round(overview.db_size_bytes / 1024)} KB DB size` : overview.dialect} />
            <StatCard label="Views / Triggers / Procs" value={`${overview.views_count} / ${overview.triggers_count} / ${overview.functions_count}`} icon={Cpu} tone="green" detail={`${overview.indexes_count} B-Tree/GIN indexes`} />
            <StatCard label="MongoDB Telemetry" value={overview.mongodb.documents} icon={HardDrive} tone={overview.mongodb.status === 'available' ? 'green' : 'red'} detail={`${overview.mongodb.status} (${overview.mongodb.indexes} indexes)`} />
          </div>

          <div className="grid gap-5 lg:grid-cols-3">
            <section className="panel p-4">
              <h2 className="font-mono text-xs font-bold uppercase tracking-wider text-cyan-300">Active SQL Views ({overview.views_count})</h2>
              <ul className="mt-3 space-y-1.5 font-mono text-xs text-slate-300">
                {overview.views.map((v) => <li key={v}>• {v}</li>)}
              </ul>
            </section>
            <section className="panel p-4">
              <h2 className="font-mono text-xs font-bold uppercase tracking-wider text-emerald-300">Active Triggers ({overview.triggers_count})</h2>
              <ul className="mt-3 space-y-1.5 font-mono text-xs text-slate-300">
                {overview.triggers.map((t) => <li key={t}>• {t}</li>)}
              </ul>
            </section>
            <section className="panel p-4">
              <h2 className="font-mono text-xs font-bold uppercase tracking-wider text-amber-300">Stored Procedures &amp; Functions ({overview.functions_count})</h2>
              <ul className="mt-3 max-h-48 space-y-1.5 overflow-y-auto font-mono text-xs text-slate-300">
                {overview.functions.map((f) => <li key={f}>• {f}()</li>)}
              </ul>
            </section>
          </div>
        </div>
      )}

      {activeTab === 'er' && (
        <section className="panel space-y-5 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-white">Interactive ER Schema Map ({schema.length} Entities · {relationships.length} FK Relationships)</h2>
              <p className="text-xs text-slate-400">Click any entity card to inspect its PK/FK columns or review the live foreign-key relationship graph below.</p>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="secondary" icon={ZoomOut} onClick={() => setErZoom((z) => Math.max(0.7, Number((z - 0.1).toFixed(1))))}>Zoom Out</Button>
              <span className="font-mono text-xs text-slate-300">{Math.round(erZoom * 100)}%</span>
              <Button variant="secondary" icon={ZoomIn} onClick={() => setErZoom((z) => Math.min(1.3, Number((z + 0.1).toFixed(1))))}>Zoom In</Button>
            </div>
          </div>
          <div className="overflow-auto rounded border border-slate-700/70 bg-navy-950 p-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" style={{ transform: `scale(${erZoom})`, transformOrigin: 'top left' }}>
              {schema.map((entity) => (
                <button
                  key={entity.table_name}
                  type="button"
                  onClick={() => { setSelectedEntity(entity.table_name); setActiveTab('schema') }}
                  className={`rounded border p-3 text-left transition ${selectedEntity === entity.table_name ? 'border-cyan-400 bg-cyan-400/10' : 'border-slate-700 bg-navy-900 hover:border-slate-500'}`}
                >
                  <div className="flex items-center justify-between border-b border-slate-700/70 pb-1.5">
                    <span className="font-mono text-xs font-bold text-white">{entity.table_name}</span>
                    <span className="font-mono text-[10px] text-slate-400">{entity.row_count} rows</span>
                  </div>
                  <div className="mt-2 space-y-0.5 font-mono text-[10px]">
                    {entity.columns.slice(0, 5).map((c) => (
                      <p key={c.name} className="truncate text-slate-300">
                        {c.is_pk ? '🔑 ' : c.fk_target ? '🔗 ' : '· '}
                        {c.name}: <span className="text-slate-500">{c.type}</span>
                      </p>
                    ))}
                    {entity.columns.length > 5 && <p className="text-slate-500">+{entity.columns.length - 5} more…</p>}
                  </div>
                </button>
              ))}
            </div>
          </div>
          {relationships.length > 0 && (
            <div className="rounded border border-slate-700/70 bg-navy-950 p-4">
              <p className="mb-3 font-mono text-xs font-bold uppercase tracking-wider text-cyan-300">
                Connected Foreign Key Relationships ({relationships.length})
              </p>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {relationships.map((rel, idx) => (
                  <div key={`${rel.from_table}-${rel.to_table}-${idx}`} className="flex items-center justify-between rounded border border-slate-800 bg-navy-900 px-3 py-2 font-mono text-[11px]">
                    <span className="text-slate-200">{rel.from_table}.{rel.from_columns.join(',')}</span>
                    <span className="px-2 text-cyan-400">──({rel.cardinality})──▶</span>
                    <span className="text-emerald-300">{rel.to_table}.{rel.to_columns.join(',')}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {activeTab === 'schema' && currentEntity && (
        <div className="grid gap-5 lg:grid-cols-12">
          <aside className="panel p-3 lg:col-span-4">
            <p className="mb-2 px-2 font-mono text-[11px] font-bold uppercase tracking-wider text-slate-400">Tables ({schema.length})</p>
            <div className="max-h-[460px] space-y-1 overflow-y-auto">
              {schema.map((e) => (
                <button
                  key={e.table_name}
                  type="button"
                  onClick={() => setSelectedEntity(e.table_name)}
                  className={`flex w-full items-center justify-between rounded px-3 py-2 font-mono text-xs ${selectedEntity === e.table_name ? 'bg-cyan-400/15 text-cyan-300' : 'text-slate-300 hover:bg-white/5'}`}
                >
                  <span>{e.table_name}</span>
                  <span className="text-[10px] text-slate-500">{e.row_count}</span>
                </button>
              ))}
            </div>
          </aside>
          <section className="table-shell lg:col-span-8">
            <div className="panel-header">
              <div>
                <h2 className="font-mono text-base font-bold text-white">{currentEntity.table_name}</h2>
                <p className="font-mono text-xs text-slate-400">{currentEntity.row_count} rows · {currentEntity.indexes.length} indexes · {currentEntity.foreign_keys.length} foreign keys</p>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr><th>Column</th><th>Type</th><th>Key / FK</th><th>Nullable</th></tr>
                </thead>
                <tbody>
                  {currentEntity.columns.map((c) => (
                    <tr key={c.name}>
                      <td className="font-mono text-xs font-semibold">{c.name}</td>
                      <td className="font-mono text-xs text-slate-400">{c.type}</td>
                      <td className="font-mono text-xs">
                        {c.is_pk && <span className="mr-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-amber-300">PK</span>}
                        {c.fk_target && <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-sky-300">FK → {c.fk_target}</span>}
                      </td>
                      <td className="font-mono text-xs">{c.nullable ? 'YES' : 'NOT NULL'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {activeTab === 'normalization' && normalization && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label="Application Tables" value={normalization.overview.total_tables} icon={Table2} tone="cyan" detail={normalization.overview.analysis_status} />
            <StatCard label="3NF or Higher" value={normalization.overview.three_nf_or_higher_tables} icon={Layers} tone="green" detail={`Kept in 2NF on purpose: ${normalization.overview.below_three_nf_tables.join(', ')}`} />
            <StatCard label="BCNF Verified" value={normalization.overview.bcnf_tables} icon={ShieldCheck} tone="green" detail={`${normalization.overview.documented_exceptions} justified exceptions`} />
            <StatCard label="Legacy Columns Removed" value={normalization.overview.removed_legacy_columns.length} icon={Database} tone="amber" detail="Zero redundant text/IP/SLA cols" />
          </div>

          <div className="grid gap-5 lg:grid-cols-12">
            <aside className="panel p-3 lg:col-span-4">
              <p className="mb-2 px-2 font-mono text-[11px] font-bold uppercase tracking-wider text-slate-400">
                Table-by-Table Analysis ({normalization.tables.length})
              </p>
              <div className="max-h-[420px] space-y-1 overflow-y-auto">
                {normalization.tables.map((t) => (
                  <button
                    key={t.table}
                    type="button"
                    onClick={() => setSelectedNormTable(t.table)}
                    className={`flex w-full items-center justify-between rounded px-3 py-2 font-mono text-xs ${selectedNormTable === t.table ? 'bg-cyan-400/15 text-cyan-300' : 'text-slate-300 hover:bg-white/5'}`}
                  >
                    <span>{t.table}</span>
                    <span className={`rounded border px-1.5 py-0.5 text-[10px] ${normalFormStyle(t.normal_form)}`}>{t.normal_form.split(' ')[0]}</span>
                  </button>
                ))}
              </div>
            </aside>

            {(() => {
              const info = normalization.tables.find((t) => t.table === selectedNormTable) || normalization.tables[0]
              if (!info) return null
              return (
                <section className="panel space-y-4 p-5 lg:col-span-8">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700/70 pb-3">
                    <div>
                      <h2 className="font-mono text-base font-bold text-white">{info.table}</h2>
                      <p className="text-xs text-slate-400">{info.classification} · Previous: {info.previous_nf}</p>
                    </div>
                    <span className={`rounded border px-2.5 py-1 font-mono text-xs font-bold ${normalFormStyle(info.normal_form)}`}>
                      {info.normal_form}
                    </span>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 font-mono text-xs">
                    <div className="rounded bg-navy-950 p-3">
                      <p className="text-[10px] uppercase text-slate-400">Primary &amp; Candidate Keys</p>
                      <p className="mt-1 text-amber-300">PK: ({info.primary_key.join(', ')})</p>
                      <p className="mt-1 text-cyan-300">CKs: {info.candidate_keys.map((ck) => `(${ck.join(', ')})`).join(' | ')}</p>
                    </div>
                    <div className="rounded bg-navy-950 p-3">
                      <p className="text-[10px] uppercase text-slate-400">Prime vs Non-Prime Attributes</p>
                      <p className="mt-1 text-emerald-300">Prime: {info.prime_attributes.join(', ')}</p>
                      <p className="mt-1 text-slate-300">Non-Prime: {info.non_prime_attributes.length ? info.non_prime_attributes.join(', ') : 'None (all-key)'}</p>
                    </div>
                  </div>
                  <div className="rounded bg-navy-950 p-3 font-mono text-xs">
                    <p className="text-[10px] uppercase text-slate-400">Functional Dependencies &amp; Closure</p>
                    <ul className="mt-1 space-y-1 text-emerald-300">
                      {info.functional_dependencies.map((fd) => <li key={fd}>• {fd}</li>)}
                    </ul>
                    <p className="mt-2 text-cyan-300">Closure: {info.attribute_closure_example}</p>
                  </div>
                  <p className="text-xs leading-6 text-slate-300"><strong className="text-white">Changes &amp; Justification:</strong> {info.changes_made} {info.justification}</p>
                  {info.exceptions && (
                    <p className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
                      <strong>Documented Exception:</strong> {info.exceptions}
                    </p>
                  )}
                </section>
              )
            })()}
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {normalization.examples.map((ex) => (
              <article key={ex.stage} className="panel p-4">
                <span className="rounded border border-cyan-400/40 bg-cyan-400/10 px-2 py-0.5 font-mono text-[11px] font-bold text-cyan-300">{ex.stage}</span>
                <h3 className="mt-2 text-sm font-semibold text-white">{ex.title}</h3>
                <p className="mt-2 rounded bg-navy-950 px-3 py-2 font-mono text-[11px] text-rose-300">Before: {ex.before}</p>
                <p className="mt-2 rounded bg-navy-950 px-3 py-2 font-mono text-[11px] text-emerald-300">After: {ex.after}</p>
                <p className="mt-2 text-xs text-slate-400">{ex.reason}</p>
              </article>
            ))}
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            {normalization.anomalies.map((an) => (
              <article key={an.type} className="panel p-4">
                <h3 className="font-mono text-xs font-bold uppercase text-amber-300">{an.type}</h3>
                <p className="mt-2 text-xs text-rose-300">{an.unnormalized}</p>
                <p className="mt-2 text-xs text-emerald-300">{an.normalized_fix}</p>
              </article>
            ))}
          </div>

          {normalization.live_lossless_check && (
            <section className="panel p-5">
              <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-cyan-300">Live Lossless Join &amp; Dependency Preservation Verification</h3>
              <div className="mt-3 grid gap-3 sm:grid-cols-2 font-mono text-xs">
                <div className="rounded bg-navy-950 p-3">
                  <p className="text-slate-400">incidents ⋈ incident_types ⋈ severity ⋈ sla_policies</p>
                  <p className="mt-1 text-emerald-300">
                    Base: {normalization.live_lossless_check.incidents_base_count} · Reconstructed: {normalization.live_lossless_check.incidents_reconstructed_count} · Lossless: {String(normalization.live_lossless_check.incidents_lossless)}
                  </p>
                </div>
                <div className="rounded bg-navy-950 p-3">
                  <p className="text-slate-400">assets ⋈ asset_types ⋈ departments</p>
                  <p className="mt-1 text-emerald-300">
                    Base: {normalization.live_lossless_check.assets_base_count} · Reconstructed: {normalization.live_lossless_check.assets_reconstructed_count} · Lossless: {String(normalization.live_lossless_check.assets_lossless)}
                  </p>
                </div>
              </div>
            </section>
          )}
        </div>
      )}

      {(activeTab === 'playground' || activeTab === 'profiler') && (
        <div className="space-y-5">
          <section className="panel p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-2">
                {presets.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => { setSelectedPreset(p.id); runPreset(p.id) }}
                    className={`rounded border px-3 py-1.5 font-mono text-xs ${selectedPreset === p.id ? 'border-cyan-400 bg-cyan-400/10 text-cyan-300' : 'border-slate-700 bg-navy-900 text-slate-300'}`}
                  >
                    {p.title}
                  </button>
                ))}
              </div>
              <Button icon={Play} loading={busy} onClick={() => runPreset(selectedPreset)}>Execute &amp; Profile</Button>
            </div>
          </section>
          {playgroundResult && (
            <div className="space-y-5">
              <section className="panel p-5">
                <p className="font-mono text-xs font-bold uppercase text-cyan-300">{playgroundResult.concept}</p>
                <p className="mt-1 text-sm text-slate-300">{playgroundResult.explanation}</p>
                <pre className="mt-3 overflow-x-auto rounded bg-navy-950 p-3 font-mono text-xs text-amber-200">{playgroundResult.sql}</pre>
                {playgroundResult.explain_plan?.length > 0 && (
                  <div className="mt-4">
                    <p className="mb-1.5 font-mono text-xs font-bold text-emerald-300">PostgreSQL EXPLAIN (ANALYZE, BUFFERS) Plan ({playgroundResult.execution_ms} ms)</p>
                    <pre className="max-h-56 overflow-auto rounded bg-navy-950 p-3 font-mono text-[11px] text-emerald-200">{playgroundResult.explain_plan.join('\n')}</pre>
                  </div>
                )}
              </section>
              <section className="table-shell">
                <div className="panel-header"><h3 className="font-mono text-xs font-bold text-white">Rows ({playgroundResult.row_count})</h3></div>
                <div className="overflow-x-auto">
                  <table className="data-table">
                    <thead><tr>{playgroundResult.columns.map((c) => <th key={c} className="font-mono text-xs">{c}</th>)}</tr></thead>
                    <tbody>
                      {playgroundResult.rows.map((r, i) => (
                        <tr key={i}>{r.map((cell, j) => <td key={j} className="font-mono text-xs">{cell ?? 'NULL'}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}
        </div>
      )}

      {activeTab === 'tx' && (
        <section className="panel p-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-white">ACID &amp; SAVEPOINT Transaction Simulator</h2>
              <p className="text-xs text-slate-400">Executes an isolated BEGIN → INSERT → SAVEPOINT → ROLLBACK TO SAVEPOINT → ROLLBACK sequence.</p>
            </div>
            <Button icon={Play} loading={busy} onClick={runTxSim}>Run Transaction Demo</Button>
          </div>
          {txSim && (
            <div className="space-y-2">
              {txSim.steps.map((s) => (
                <div key={s.step} className="rounded border border-slate-700 bg-navy-900 p-3 font-mono text-xs">
                  <span className="font-bold text-cyan-300">STEP {s.step}:</span> <span className="text-amber-200">{s.sql}</span>
                  <p className="mt-1 text-slate-300">{s.detail}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {activeTab === 'concurrency' && (
        <div className="space-y-5">
          <section className="panel p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="font-semibold text-white">Two-Session Row Locking &amp; Isolation Simulator</h2>
                <p className="text-xs text-slate-400">Demonstrates PostgreSQL FOR UPDATE row locking across two independent database sessions.</p>
              </div>
              <Button icon={Play} loading={busy} onClick={runConcurrency}>Simulate Concurrent Lock</Button>
            </div>
            {concurrencySim && (
              <div className="space-y-3">
                <p className="rounded border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">{concurrencySim.isolation_note}</p>
                {concurrencySim.timeline.map((t, idx) => (
                  <div key={idx} className="rounded border border-slate-700 bg-navy-900 p-3 font-mono text-xs">
                    <span className="font-bold text-cyan-300">[{t.session}]</span> {t.action}
                    {t.error && <p className="mt-1 text-red-300">{t.error}</p>}
                  </div>
                ))}
              </div>
            )}
          </section>
          <IsolationDemo />
        </div>
      )}

      {activeTab === 'integrity' && (
        <section className="panel p-5">
          <h2 className="font-semibold text-white">Rollback-Protected Constraint Violation Lab</h2>
          <p className="mt-1 text-xs text-slate-400">Test real PostgreSQL constraint rejections safely without modifying operational data.</p>
          <div className="mt-4 flex flex-wrap gap-2">
            {[
              ['duplicate_pk', 'Duplicate Primary Key'],
              ['invalid_fk', 'Invalid Foreign Key'],
              ['check_sla', 'CHECK Constraint (SLA)'],
              ['not_null', 'NOT NULL Violation'],
              ['audit_immutable', 'Audit Immutability Trigger'],
            ].map(([key, label]) => (
              <Button key={key} variant="secondary" loading={busy} onClick={() => runIntegrity(key)}>{label}</Button>
            ))}
          </div>
          {integrityResult && (
            <div className="mt-4 rounded border border-red-500/30 bg-navy-950 p-4 font-mono text-xs">
              <p className="font-bold text-cyan-300">Rule: {integrityResult.rule}</p>
              <p className="mt-1 text-slate-400">SQL: {integrityResult.sql}</p>
              <p className="mt-2 text-red-300">PostgreSQL Error: {integrityResult.error}</p>
            </div>
          )}
        </section>
      )}

      {activeTab === 'security' && (
        <section className="panel p-5 space-y-3">
          <h2 className="font-semibold text-white">PostgreSQL Roles, Least-Privilege &amp; Row-Level Security (RLS)</h2>
          <p className="text-xs leading-6 text-slate-400">
            Database roles configured: <code className="font-mono text-cyan-300">cims_app</code>, <code className="font-mono text-cyan-300">cims_readonly</code>, <code className="font-mono text-cyan-300">cims_auditor</code>, <code className="font-mono text-cyan-300">cims_reporting</code>.
            Row-level security policy <code className="font-mono text-emerald-300">p_incidents_rbac</code> is active on <code className="font-mono text-white">incidents</code>, and <code className="font-mono text-white">UPDATE/DELETE/TRUNCATE</code> on <code className="font-mono text-white">audit_logs</code> are revoked + trigger-blocked.
          </p>
        </section>
      )}

      {activeTab === 'hybrid' && hybridData && (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="PG Incidents" value={hybridData.postgresql_incidents} tone="cyan" />
            <StatCard label="MongoDB Telemetry Docs" value={hybridData.mongodb_logs} tone="green" detail={hybridData.mongodb_status} />
            <StatCard label="Outbox Events" value={hybridData.outbox_events.length} tone="yellow" />
          </div>
          <section className="table-shell">
            <div className="panel-header"><h2 className="font-semibold text-white">Transactional Outbox (event_outbox)</h2></div>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead><tr><th>ID</th><th>Incident</th><th>Event</th><th>Status</th><th>Retries</th></tr></thead>
                <tbody>
                  {hybridData.outbox_events.map((e) => (
                    <tr key={e.event_id}>
                      <td className="font-mono text-xs">{e.event_id}</td>
                      <td className="font-mono text-xs">#{e.aggregate_id}</td>
                      <td className="font-mono text-xs">{e.event_type}</td>
                      <td className="font-mono text-xs">{e.status}</td>
                      <td className="font-mono text-xs">{e.retry_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {activeTab === 'backup' && backupsData && (
        <section className="panel p-5">
          <h2 className="font-semibold text-white">Backup &amp; Recovery Manifests</h2>
          <p className="mt-1 font-mono text-xs text-slate-400">Backup directory: {backupsData.backup_directory}</p>
          {backupsData.manifests.length === 0 ? (
            <p className="mt-4 text-xs text-slate-400">Run <code className="font-mono text-cyan-300">scripts/backup_databases.py</code> to generate timestamped PostgreSQL + MongoDB backups.</p>
          ) : (
            <pre className="mt-4 overflow-auto rounded bg-navy-950 p-4 font-mono text-xs text-emerald-200">{JSON.stringify(backupsData.manifests, null, 2)}</pre>
          )}
        </section>
      )}
    </div>
  )
}
