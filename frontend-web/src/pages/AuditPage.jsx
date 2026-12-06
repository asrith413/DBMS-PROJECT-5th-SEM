import { useEffect, useState } from 'react'
import { ArrowRight, FileClock, Link2 } from 'lucide-react'

import AuditFilters from '../components/audit/AuditFilters'
import AuditLogTable from '../components/audit/AuditLogTable'
import AuditVerificationPanel from '../components/audit/AuditVerificationPanel'
import PageHeader from '../components/common/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../components/common/States'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api } from '../services/api'

const initialFilters = { incidentId: '', limit: '200' }

export default function AuditPage() {
  const { user } = useAuth()
  const { notify } = useToast()
  const isAdmin = user.role === 'ADMIN'
  const [incidents, setIncidents] = useState([])
  const [incidentsLoading, setIncidentsLoading] = useState(true)
  const [incidentsError, setIncidentsError] = useState(null)
  const [incidentRevision, setIncidentRevision] = useState(0)
  const [filters, setFilters] = useState(initialFilters)
  const [appliedFilters, setAppliedFilters] = useState(initialFilters)
  const [records, setRecords] = useState([])
  const [recordsLoading, setRecordsLoading] = useState(isAdmin)
  const [recordsError, setRecordsError] = useState(null)
  const [recordsRevision, setRecordsRevision] = useState(0)
  const [verification, setVerification] = useState(null)
  const [verifying, setVerifying] = useState(false)

  useEffect(() => {
    let active = true
    setIncidentsLoading(true)
    setIncidentsError(null)
    api.incidents.list({ limit: 200 })
      .then((data) => {
        if (!active) return
        setIncidents(data)
        if (!isAdmin) {
          const availableIds = new Set(data.map((incident) => String(incident.incident_id)))
          setFilters((current) => ({
            ...current,
            incidentId: availableIds.has(current.incidentId) ? current.incidentId : String(data[0]?.incident_id || ''),
          }))
          setAppliedFilters((current) => ({
            ...current,
            incidentId: availableIds.has(current.incidentId) ? current.incidentId : String(data[0]?.incident_id || ''),
          }))
        }
      })
      .catch((error) => {
        if (active) setIncidentsError(error)
      })
      .finally(() => {
        if (active) setIncidentsLoading(false)
      })
    return () => { active = false }
  }, [incidentRevision, isAdmin])

  useEffect(() => {
    if (!isAdmin && !appliedFilters.incidentId) {
      setRecords([])
      setRecordsLoading(false)
      setRecordsError(null)
      return undefined
    }

    let active = true
    setRecordsLoading(true)
    setRecordsError(null)
    api.audit.list({
      incident_id: appliedFilters.incidentId ? Number(appliedFilters.incidentId) : undefined,
      limit: Number(appliedFilters.limit),
    })
      .then((data) => {
        if (active) setRecords(data)
      })
      .catch((error) => {
        if (active) setRecordsError(error)
      })
      .finally(() => {
        if (active) setRecordsLoading(false)
      })
    return () => { active = false }
  }, [appliedFilters, isAdmin, recordsRevision])

  const applyFilters = () => {
    const limit = Number(filters.limit)
    if (!Number.isInteger(limit) || limit < 1 || limit > 1000) {
      notify('Result limit must be a whole number from 1 to 1000.', 'error')
      return
    }
    if (!isAdmin && !filters.incidentId) {
      notify('Analysts must select an assigned incident.', 'error')
      return
    }
    setAppliedFilters({ ...filters, limit: String(limit) })
  }

  const clearFilters = () => {
    const cleared = { ...initialFilters, incidentId: isAdmin ? '' : filters.incidentId }
    setFilters(cleared)
    setAppliedFilters(cleared)
  }

  const verifyChain = async () => {
    setVerifying(true)
    try {
      const result = await api.audit.verify()
      setVerification(result)
      notify(
        result.integrity_valid ? 'Audit chain verification passed.' : 'Audit chain verification found an integrity failure.',
        result.integrity_valid ? 'success' : 'error',
      )
    } catch (error) {
      notify(error.message, 'error')
    } finally {
      setVerifying(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Tamper-evident history"
        title="Audit Trail"
        description="Review role-scoped incident activity and inspect the complete evidence stored in each chained record."
      />

      {isAdmin && <AuditVerificationPanel result={verification} loading={verifying} onVerify={verifyChain} />}

      {incidentsError && (
        <div className="mb-5">
          <ErrorState error={incidentsError} title="Unable to load accessible incidents" onRetry={() => setIncidentRevision((value) => value + 1)} />
        </div>
      )}

      <section className="panel mb-5">
        <div className="panel-header">
          <div>
            <h2 className="font-semibold text-white">Audit scope</h2>
            <p className="mt-1 text-xs text-slate-500">Administrators may query the full chain; analysts must scope the query to an assigned incident.</p>
          </div>
          <FileClock className="h-5 w-5 text-cyan-400" />
        </div>
        <div className="p-5">
          {incidentsLoading && !incidents.length ? (
            <LoadingState compact label="Loading accessible incidents..." />
          ) : (
            <AuditFilters
              role={user.role}
              incidents={incidents}
              values={filters}
              loading={recordsLoading}
              onChange={setFilters}
              onApply={applyFilters}
              onClear={clearFilters}
            />
          )}
        </div>
      </section>

      {!recordsLoading && !recordsError && records.length > 0 && (
        <section className="panel mb-5 p-4" aria-label="Hash-chain block preview">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Link2 className="h-4 w-4 text-cyan-400" />
              <h2 className="font-mono text-xs font-bold uppercase tracking-[0.14em] text-slate-300">
                Cryptographic Hash-Chain Topology (Latest {Math.min(records.length, 4)} Blocks)
              </h2>
            </div>
            <span className="font-mono text-[11px] text-slate-500">H(n) = SHA-256(H(n-1) + CanonicalJSON)</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {[...records].slice(0, 4).reverse().map((block, idx, arr) => (
              <div key={block.log_id} className="flex items-center gap-2">
                <div className="rounded border border-slate-700/80 bg-navy-900/90 px-3 py-2 font-mono text-[11px]">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-bold text-cyan-300">LOG #{block.log_id}</span>
                    <span className="text-[10px] text-slate-400">{block.action_type}</span>
                  </div>
                  <p className="mt-1 text-[10px] text-slate-500">prev: {String(block.prev_hash || '').slice(0, 10)}…</p>
                  <p className="text-[10px] text-emerald-300">hash: {String(block.hash || '').slice(0, 10)}…</p>
                </div>
                {idx < arr.length - 1 && <ArrowRight className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="table-shell">
        <div className="panel-header">
          <div>
            <h2 className="font-semibold text-white">Ordered audit records</h2>
            <p className="mt-1 text-xs text-slate-500">{recordsLoading ? 'Loading chain records...' : `${records.length} record${records.length === 1 ? '' : 's'} returned`}</p>
          </div>
        </div>
        {recordsLoading ? (
          <LoadingState label="Loading audit trail..." />
        ) : recordsError ? (
          <div className="p-5"><ErrorState error={recordsError} title="Audit query failed" onRetry={() => setRecordsRevision((value) => value + 1)} /></div>
        ) : !isAdmin && !incidents.length ? (
          <EmptyState title="No assigned incidents" message="An incident assignment is required before an analyst can review its audit history." />
        ) : records.length === 0 ? (
          <EmptyState title="No audit records found" message="No chained activity exists for the selected scope." />
        ) : (
          <AuditLogTable records={records} incidents={incidents} />
        )}
      </section>
    </div>
  )
}
