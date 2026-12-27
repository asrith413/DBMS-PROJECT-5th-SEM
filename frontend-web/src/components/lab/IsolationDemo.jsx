import { useState } from 'react'
import { Play } from 'lucide-react'

import { api } from '../../services/api'
import Button from '../common/Button'
import { ErrorState } from '../common/States'

function LevelResult({ result }) {
  const tone = result.rule_broken
    ? 'border-red-500/40 bg-red-500/10 text-red-300'
    : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
  return (
    <article className="min-w-0 rounded border border-slate-700 bg-navy-900 p-4">
      <h3 className="font-mono text-xs font-bold text-white">{result.level}</h3>
      <p className={`mt-2 rounded border px-3 py-2 text-xs font-semibold ${tone}`}>
        {result.rule_broken ? 'Rule broken' : 'Rule kept'}: {result.on_call_after} on call
      </p>
      <ol className="mt-3 space-y-2 font-mono text-[11px]">
        {result.steps.map((step, index) => (
          <li key={index} className="rounded bg-navy-950 p-2">
            <p className="break-words text-slate-300">
              <span className={`font-bold ${step.session === 'S1' ? 'text-cyan-300' : 'text-violet-300'}`}>[{step.session}]</span> {step.sql}
            </p>
            <p className="mt-1 text-slate-400">{step.detail}</p>
            {step.error && <p className="mt-1 break-words text-red-300">{step.error}</p>}
          </li>
        ))}
      </ol>
    </article>
  )
}

export default function IsolationDemo() {
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      setResult(await api.dbLab.simulateIsolation())
    } catch (err) {
      setResult(null)
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="max-w-3xl">
          <h2 className="font-semibold text-white">Isolation Levels: Write Skew</h2>
          <p className="mt-1 text-xs leading-5 text-slate-400">
            Rule: at least one analyst must stay on call. Two sessions each see two on call, so each signs off a different analyst.
            The same steps run at three isolation levels, on a scratch table that holds no real data.
          </p>
        </div>
        <Button icon={Play} loading={busy} onClick={run}>Compare Isolation Levels</Button>
      </div>
      {error && <ErrorState error={error} title="Unable to run the isolation demo" />}
      {result && (
        <div className="space-y-4">
          <p className="rounded border border-slate-700 bg-navy-900 p-3 text-xs leading-5 text-slate-300">{result.note}</p>
          <div className="grid gap-4 lg:grid-cols-3">
            {result.levels.map((level) => <LevelResult key={level.level} result={level} />)}
          </div>
        </div>
      )}
    </section>
  )
}
