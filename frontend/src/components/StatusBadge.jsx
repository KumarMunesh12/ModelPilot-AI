export default function StatusBadge({ value, tone }) {
  const normalized = String(value || 'unknown').toLowerCase()
  const resolvedTone =
    tone ||
    (normalized === 'completed' || normalized === 'available' || normalized === 'connected' || normalized === 'low'
      ? 'emerald'
      : normalized === 'medium' || normalized === 'unknown' || normalized === 'not_configured'
        ? 'amber'
        : normalized === 'failed' || normalized === 'unavailable' || normalized === 'high'
          ? 'rose'
          : 'slate')

  const styles = {
    emerald: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
    amber: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
    rose: 'border-rose-500/30 bg-rose-500/10 text-rose-300',
    indigo: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-300',
    slate: 'border-slate-700 bg-slate-800/80 text-slate-300',
  }

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${styles[resolvedTone] || styles.slate}`}
    >
      {value}
    </span>
  )
}
