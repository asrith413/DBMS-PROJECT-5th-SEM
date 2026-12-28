import { useEffect, useState } from 'react'
import { ArrowUpRight, ScanSearch } from 'lucide-react'
import { Link } from 'react-router-dom'

import Badge from '../common/Badge'
import { ErrorState, LoadingState } from '../common/States'
import { api } from '../../services/api'
import { formatHours } from '../../utils/format'

export default function SimilarIncidents({ incidentId, revision }) {
  const [matches, setMatches] = useState(null)
  const [error, setError] = useState(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    setMatches(null)
    setError(null)
    api.incidents.similar(incidentId)
      .then((data) => { if (active) setMatches(data) })
      .catch((requestError) => { if (active) setError(requestError) })
    return () => { active = false }
  }, [incidentId, revision, attempt])

  return (
    <section className="panel mt-5">
      <div className="panel-header">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 rounded-lg border border-cyan-500/20 bg-cyan-400/[0.06] p-2 text-cyan-300">
            <ScanSearch className="h-4 w-4" />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Similar incidents</h2>
            <p className="mt-1 text-xs leading-5 text-slate-500">Incidents you can open whose wording is closest to this one.</p>
          </div>
        </div>
      </div>
      {error ? (
        <div className="p-5"><ErrorState error={error} title="Unable to find similar incidents" onRetry={() => setAttempt((value) => value + 1)} /></div>
      ) : matches === null ? (
        <LoadingState compact label="Comparing incidents..." />
      ) : matches.length === 0 ? (
        <p className="p-5 text-sm text-slate-400">No similar incidents found.</p>
      ) : (
        <ul className="divide-y divide-slate-700/60">
          {matches.map((match) => (
            <li key={match.incident_id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <Link to={`/incidents/${match.incident_id}`} className="inline-flex min-w-0 items-center gap-1.5 text-sm font-semibold text-slate-100 hover:text-cyan-300">
                  <span className="break-words">#{match.incident_id} {match.title}</span>
                  <ArrowUpRight className="h-4 w-4 shrink-0" />
                </Link>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge value={match.severity} kind="severity" />
                  <Badge value={match.status} kind="status" />
                </div>
              </div>
              <p className="mt-2 text-xs leading-5 text-slate-400">
                {match.incident_type} · {Math.round(match.similarity * 100)}% text match
                {match.resolution_hours !== null && ` · resolved in ${formatHours(match.resolution_hours)}`}
              </p>
              {match.shared_words.length > 0 && (
                <p className="mt-1 break-words text-xs leading-5 text-slate-400">Words in common: {match.shared_words.join(', ')}</p>
              )}
              {match.last_action && (
                <p className="mt-2 break-words text-sm leading-6 text-slate-300">
                  <span className="font-semibold">Last action taken:</span> {match.last_action}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
