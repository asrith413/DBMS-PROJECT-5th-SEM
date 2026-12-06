import { useState } from 'react'
import { Database, Play, ShieldCheck, Terminal } from 'lucide-react'

import Button from '../components/common/Button'
import PageHeader from '../components/common/PageHeader'
import { EmptyState, ErrorState } from '../components/common/States'
import { api } from '../services/api'

const PRESET_QUERIES = [
  {
    label: '3-Table JOIN (Incidents)',
    sql: `SELECT i.incident_id, i.title, it.name AS incident_type, s.level AS severity, i.status
FROM incidents i
JOIN incident_types it ON it.type_id = i.type_id
JOIN severity s ON s.severity_id = i.severity_id
ORDER BY i.incident_id;`,
  },
  {
    label: 'View: Incident Overview',
    sql: `SELECT incident_id, title, severity_level, status, response_deadline, resolution_deadline
FROM v_incident_overview
ORDER BY incident_id;`,
  },
  {
    label: 'View: Active Assignments',
    sql: `SELECT incident_id, incident_title, analyst_name, assignment_role, workload
FROM v_active_assignments
ORDER BY incident_id;`,
  },
  {
    label: 'View & Function: SLA Breaches',
    sql: `SELECT incident_id, title, severity_level, sla_breached, fn_incident_sla_breached(incident_id) AS fn_check
FROM v_sla_breach_report
ORDER BY incident_id;`,
  },
  {
    label: 'SHA-256 Audit Chain',
    sql: `SELECT log_id, incident_id, action_type, LEFT(prev_hash, 12) AS prev_hash, LEFT(hash, 12) AS hash, timestamp
FROM audit_logs
ORDER BY log_id DESC
LIMIT 10;`,
  },
  {
    label: 'Schema & Views Catalog',
    sql: `SELECT table_name, table_type
FROM information_schema.tables
WHERE table_schema = 'public'
ORDER BY table_type, table_name;`,
  },
]

function formatCell(value) {
  if (value === null || value === undefined) {
    return <span className="italic text-slate-500">NULL</span>
  }
  if (typeof value === 'boolean') {
    return value ? 'true' : 'false'
  }
  if (typeof value === 'object') {
    return JSON.stringify(value)
  }
  return String(value)
}

export default function SqlConsolePage() {
  const [query, setQuery] = useState(PRESET_QUERIES[0].sql)
  const [maxRows, setMaxRows] = useState('100')
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  const runQuery = async () => {
    const trimmed = query.trim()
    if (!trimmed) return
    setRunning(true)
    setError(null)
    try {
      const response = await api.sqlConsole.query({
        query: trimmed,
        max_rows: Number(maxRows) || 100,
      })
      setResult(response)
    } catch (requestError) {
      setResult(null)
      setError(requestError)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="ADMIN / DBMS Query Console"
        title="SQL Console"
        description="Execute read-only PostgreSQL SELECT queries and inspect live 3NF joins, SQL views, and PL/pgSQL functions."
      />

      <section className="panel mb-5 p-4" aria-label="Read-only SQL guardrails">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-xs text-slate-300">
            <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-400" />
            <span>
              Enforced read-only sandbox: <code className="font-mono text-cyan-300">SET TRANSACTION READ ONLY</code>,
              {' '}<code className="font-mono text-cyan-300">3000ms</code> timeout, single <code className="font-mono text-cyan-300">SELECT / WITH</code> statements only,
              and <code className="font-mono text-cyan-300">password_hash</code> blocked.
            </span>
          </div>
          <span className="rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
            ADMIN ONLY
          </span>
        </div>
      </section>

      <section className="panel mb-5">
        <div className="panel-header">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-cyan-400" />
            <h2 className="font-semibold text-white">Query editor</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="sql-max-rows" className="font-mono text-[11px] uppercase tracking-wider text-slate-400">
              Max rows
            </label>
            <select
              id="sql-max-rows"
              value={maxRows}
              onChange={(event) => setMaxRows(event.target.value)}
              className="rounded-md border border-slate-600 bg-navy-900 px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
            >
              <option value="50">50</option>
              <option value="100">100</option>
              <option value="200">200</option>
            </select>
            <Button icon={Play} loading={running} onClick={runQuery}>
              Run query
            </Button>
          </div>
        </div>

        <div className="p-5">
          <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Preset DBMS queries">
            {PRESET_QUERIES.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => setQuery(preset.sql)}
                className="rounded border border-slate-700/80 bg-navy-900/90 px-2.5 py-1.5 font-mono text-[11px] text-slate-300 transition hover:border-cyan-400/50 hover:text-cyan-300"
              >
                {preset.label}
              </button>
            ))}
          </div>

          <label htmlFor="sql-query-input" className="field-label">
            PostgreSQL SELECT statement (Ctrl + Enter to run)
          </label>
          <textarea
            id="sql-query-input"
            rows={6}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                event.preventDefault()
                runQuery()
              }
            }}
            spellCheck={false}
            className="field-input font-mono text-xs leading-6"
            placeholder="SELECT * FROM v_incident_overview;"
          />
        </div>
      </section>

      {error && (
        <div className="mb-5">
          <ErrorState error={error} title="Query rejected or failed" />
        </div>
      )}

      <section className="table-shell">
        <div className="panel-header">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-cyan-400" />
            <div>
              <h2 className="font-semibold text-white">Query results</h2>
              <p className="mt-0.5 font-mono text-xs text-slate-400">
                {result
                  ? `${result.row_count} row${result.row_count === 1 ? '' : 's'} returned in ${result.execution_ms} ms${result.truncated ? ' (truncated to limit)' : ''}`
                  : 'Run a query above to inspect live PostgreSQL rows.'}
              </p>
            </div>
          </div>
        </div>

        {!result ? (
          <EmptyState
            title="No query executed yet"
            message="Choose a preset DBMS query or write a read-only SELECT statement above and click Run query."
          />
        ) : result.rows.length === 0 ? (
          <EmptyState
            title="0 rows returned"
            message={`The query executed cleanly in ${result.execution_ms} ms and returned no matching rows.`}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  {result.columns.map((column) => (
                    <th key={column} className="font-mono text-xs">{column}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {row.map((cell, cellIndex) => (
                      <td key={`${rowIndex}-${cellIndex}`} className="max-w-md truncate font-mono text-xs">
                        {formatCell(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
