import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  Clock,
  Coins,
  Cpu,
  Layers,
  RefreshCw,
  Sparkles,
} from 'lucide-react'
import StatCard from '../components/StatCard'
import StatusBadge from '../components/StatusBadge'
import {
  extractErrorMessage,
  getAnalytics,
  getPersistedExecutions,
} from '../services/api'

export default function OverviewPage() {
  const [analytics, setAnalytics] = useState(null)
  const [executions, setExecutions] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const loadData = async () => {
    setLoading(true)
    setError(null)
    try {
      const [statsData, execData] = await Promise.all([
        getAnalytics(),
        getPersistedExecutions(10),
      ])
      setAnalytics(statsData)
      setExecutions(execData.executions || [])
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-white">Overview</h2>
          <p className="mt-1 text-sm text-slate-400">
            Real-time Gemini task compilation, routing telemetry, and recorded usage costs.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <Link
            to="/executions"
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 transition"
          >
            <Sparkles className="h-4 w-4" />
            Execute Task
          </Link>
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50 transition"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          Failed to load overview metrics: {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <StatCard
          label="Tasks Processed"
          value={loading ? '—' : analytics?.total_tasks ?? 0}
          sublabel={`${analytics?.total_executions ?? 0} executions (${analytics?.failed_requests ?? 0} failed)`}
          icon={Layers}
          accent="indigo"
        />
        <StatCard
          label="Actual Tokens"
          value={loading ? '—' : (analytics?.token_usage?.total_tokens ?? 0).toLocaleString()}
          sublabel={`${(analytics?.token_usage?.input_tokens ?? 0).toLocaleString()} in / ${(analytics?.token_usage?.output_tokens ?? 0).toLocaleString()} out`}
          icon={Cpu}
          accent="sky"
        />
        <StatCard
          label="Recorded Cost"
          value={loading ? '—' : `$${(analytics?.costs?.actual_total_usd ?? 0).toFixed(6)}`}
          sublabel="Measured from Gemini usage"
          icon={Coins}
          accent="emerald"
        />
        <StatCard
          label="Estimated Cost"
          value={loading ? '—' : `$${(analytics?.costs?.estimated_total_usd ?? 0).toFixed(6)}`}
          sublabel="Pre-execution router estimate"
          icon={Activity}
          accent="amber"
        />
        <StatCard
          label="Avg Latency"
          value={loading ? '—' : `${Math.round(analytics?.average_latency_ms ?? 0)} ms`}
          sublabel="Mean Gemini response time"
          icon={Clock}
          accent="indigo"
        />
      </div>

      {/* Model usage summary */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold text-white">Gemini Model Distribution</h3>
          <Link to="/analytics" className="text-xs font-medium text-indigo-400 hover:text-indigo-300">
            View detailed charts →
          </Link>
        </div>

        {loading ? (
          <p className="mt-4 text-sm text-slate-400">Loading model distribution...</p>
        ) : !analytics?.by_model?.length ? (
          <p className="mt-4 text-sm text-slate-400">
            No executions recorded yet. Run a task from the Execution page or via the API gateway.
          </p>
        ) : (
          <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-4">
            {analytics.by_model.map((item) => (
              <div
                key={item.model_id}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium text-white truncate">{item.model_id}</span>
                  <StatusBadge value={`${item.requests} req`} tone="indigo" />
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-400">
                  <div>
                    Tokens:{' '}
                    <span className="text-slate-200">{item.total_tokens.toLocaleString()}</span>
                  </div>
                  <div>
                    Cost:{' '}
                    <span className="text-emerald-300">${item.actual_cost.toFixed(6)}</span>
                  </div>
                  <div className="col-span-2">
                    Avg latency:{' '}
                    <span className="text-slate-200">{Math.round(item.average_latency_ms)} ms</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recent executions */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold text-white">Recent Executions</h3>
          <Link to="/executions" className="text-xs font-medium text-indigo-400 hover:text-indigo-300">
            Open Execution Runner →
          </Link>
        </div>

        {loading ? (
          <p className="mt-4 text-sm text-slate-400">Loading recent executions...</p>
        ) : !executions.length ? (
          <div className="mt-4 rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
            No recorded executions in SQLite yet. Execute a coding task to see real telemetry here.
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                  <th className="py-3 pr-4">Task Category</th>
                  <th className="py-3 pr-4">Complexity</th>
                  <th className="py-3 pr-4">Gemini Model</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 pr-4">Tokens</th>
                  <th className="py-3 pr-4">Actual Cost</th>
                  <th className="py-3">Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {executions.map((row) => (
                  <tr key={row.execution_id} className="hover:bg-slate-800/30">
                    <td className="py-3 pr-4 font-medium text-slate-200">{row.task_category}</td>
                    <td className="py-3 pr-4 text-slate-300">
                      {row.complexity ? `${row.complexity}/10` : '—'}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-indigo-300">
                      {row.selected_model}
                    </td>
                    <td className="py-3 pr-4">
                      <StatusBadge value={row.execution_status} />
                    </td>
                    <td className="py-3 pr-4 text-slate-300">
                      {row.total_tokens != null ? row.total_tokens.toLocaleString() : '—'}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-emerald-300">
                      {row.actual_cost != null ? `$${row.actual_cost.toFixed(6)}` : 'N/A'}
                    </td>
                    <td className="py-3 text-slate-300">{Math.round(row.latency_ms)} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
