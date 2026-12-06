export default function StatCard({ label, value, icon: Icon, tone = 'cyan', detail }) {
  const tones = {
    cyan: 'border-amber-500/35 text-amber-300',
    blue: 'border-sky-500/35 text-sky-300',
    red: 'border-red-500/40 text-red-300',
    green: 'border-emerald-500/35 text-emerald-300',
    yellow: 'border-yellow-500/35 text-yellow-200',
  }
  return (
    <article className={`panel border-l-[3px] p-4 ${tones[tone] || tones.cyan}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">{label}</p>
          <p className="mt-2 font-mono text-2xl font-bold tabular-nums text-white">{value}</p>
          {detail && <p className="mt-1 text-xs text-slate-500">{detail}</p>}
        </div>
        {Icon && (
          <div className="rounded border border-current/25 bg-current/10 p-2">
            <Icon className="h-4 w-4" />
          </div>
        )}
      </div>
    </article>
  )
}
