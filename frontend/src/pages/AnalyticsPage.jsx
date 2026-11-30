import { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Loader2, RefreshCw, Scale } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import {
  extractErrorMessage,
  getAnalytics,
  runBaselineComparison,
} from '../services/api'

export default function AnalyticsPage() {
  const [analytics, setAnalytics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  // Baseline comparison state
  const [cmpTask, setCmpTask] = useState('Explain Python list comprehension with a short example.')
  const [baselineModel, setBaselineModel] = useState('gemini-3.5-flash')
  const [comparing, setComparing] = useState(false)
  const [comparison, setComparison] = useState(null)
  const [cmpError, setCmpError] = useState(null)

  const loadAnalytics = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getAnalytics()
      setAnalytics(data)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAnalytics()
  }, [])

  const handleCompare = async (e) => {
    e.preventDefault()
    if (!cmpTask.trim()) return
    setComparing(true)
    setCmpError(null)
    try {
      const data = await runBaselineComparison({
        task: cmpTask,
        baseline_model: baselineModel,
      })
      setComparison(data)
      loadAnalytics()
    } catch (err) {
      setCmpError(extractErrorMessage(err))
    } finally {
      setComparing(false)
    }
  }

  const byModel = analytics?.by_model || []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-white">Usage Analytics</h2>
          <p className="mt-1 text-sm text-slate-400">
            Genuine analytics computed directly from SQLite execution records (never fabricated).
          </p>
        </div>
        <button
          type="button"
          onClick={loadAnalytics}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading analytics...</p>
      ) : !byModel.length ? (
        <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
          No recorded executions yet. Execute tasks or run a baseline comparison below to populate real charts.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
            <h3 className="text-base font-semibold text-white mb-4">Requests by Gemini Model</h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byModel}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="model_id" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '12px',
                    }}
                  />
                  <Bar dataKey="requests" name="Requests" fill="#6366f1" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
            <h3 className="text-base font-semibold text-white mb-4">Token Consumption by Model</h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byModel}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="model_id" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '12px',
                    }}
                  />
                  <Legend />
                  <Bar dataKey="input_tokens" name="Input Tokens" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="output_tokens" name="Output Tokens" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 lg:col-span-2">
            <h3 className="text-base font-semibold text-white mb-4">
              Estimated vs Actual Cost by Model (USD)
            </h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byModel}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="model_id" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '12px',
                    }}
                  />
                  <Legend />
                  <Bar dataKey="estimated_cost" name="Estimated Cost ($)" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="actual_cost" name="Actual Cost ($)" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Real Baseline Comparison Mode */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-4">
        <div>
          <h3 className="text-base font-semibold text-white">Baseline Cost Comparison Mode</h3>
          <p className="mt-1 text-xs text-slate-400">
            Executes the exact same task twice on Google Gemini — once via ModelPilot auto-routing and once on a fixed baseline Gemini model — and calculates savings strictly from measured usage.
          </p>
        </div>

        <form onSubmit={handleCompare} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="md:col-span-3">
              <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
                Task to Compare
              </label>
              <input
                type="text"
                value={cmpTask}
                onChange={(e) => setCmpTask(e.target.value)}
                className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
                Fixed Baseline Model
              </label>
              <select
                value={baselineModel}
                onChange={(e) => setBaselineModel(e.target.value)}
                className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
              >
                <option value="gemini-3.5-flash">gemini-3.5-flash</option>
                <option value="gemini-3.1-pro-preview">gemini-3.1-pro-preview</option>
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
              </select>
            </div>
          </div>
          <button
            type="submit"
            disabled={comparing || cmpTask.trim().length < 3}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {comparing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Scale className="h-4 w-4" />}
            {comparing ? 'Running Both Gemini Executions...' : 'Run Real Comparison'}
          </button>
        </form>

        {cmpError && (
          <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
            {cmpError}
          </div>
        )}

        {comparison && (
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-semibold text-white">Comparison Result</span>
              <StatusBadge
                value={
                  comparison.comparable && comparison.savings_percent != null
                    ? `Measured Savings: ${comparison.savings_percent}% ($${comparison.savings_usd?.toFixed(6)})`
                    : 'Not Comparable'
                }
                tone={comparison.comparable ? 'emerald' : 'amber'}
              />
            </div>
            <p className="text-xs text-slate-400">{comparison.comparison_note}</p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="rounded-lg border border-slate-800 p-3">
                <div className="text-slate-400">ModelPilot Auto-Routed</div>
                <div className="mt-1 font-mono text-indigo-300">
                  {comparison.routed_execution.selected_model}
                </div>
                <div className="mt-1 text-slate-300">
                  Tokens: {comparison.routed_execution.usage.total_tokens ?? 'N/A'} · Cost:{' '}
                  {comparison.routed_execution.actual_cost != null
                    ? `$${comparison.routed_execution.actual_cost.toFixed(6)}`
                    : 'N/A'}{' '}
                  · {Math.round(comparison.routed_execution.latency_ms)} ms
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 p-3">
                <div className="text-slate-400">Fixed Baseline</div>
                <div className="mt-1 font-mono text-amber-300">
                  {comparison.baseline_execution.selected_model}
                </div>
                <div className="mt-1 text-slate-300">
                  Tokens: {comparison.baseline_execution.usage.total_tokens ?? 'N/A'} · Cost:{' '}
                  {comparison.baseline_execution.actual_cost != null
                    ? `$${comparison.baseline_execution.actual_cost.toFixed(6)}`
                    : 'N/A'}{' '}
                  · {Math.round(comparison.baseline_execution.latency_ms)} ms
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
