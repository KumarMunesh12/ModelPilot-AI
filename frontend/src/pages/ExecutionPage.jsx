import { useEffect, useState } from 'react'
import { Loader2, Play, RefreshCw } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import {
  executeTask,
  extractErrorMessage,
  getPersistedExecutions,
} from '../services/api'

export default function ExecutionPage() {
  const [task, setTask] = useState('')
  const [context, setContext] = useState('')
  const [strategy, setStrategy] = useState('auto')
  const [budget, setBudget] = useState('')
  const [running, setRunning] = useState(false)
  const [latest, setLatest] = useState(null)
  const [history, setHistory] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [error, setError] = useState(null)

  const loadHistory = async () => {
    setLoadingHistory(true)
    try {
      const data = await getPersistedExecutions(25)
      setHistory(data.executions || [])
    } catch {
      // Non-blocking
    } finally {
      setLoadingHistory(false)
    }
  }

  useEffect(() => {
    loadHistory()
  }, [])

  const handleExecute = async (e) => {
    e.preventDefault()
    if (!task.trim()) return
    setRunning(true)
    setError(null)
    try {
      const res = await executeTask({
        task,
        context,
        strategy,
        budget_usd: budget === '' ? null : Number(budget),
      })
      setLatest(res)
      loadHistory()
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-white">
          Task Execution &amp; History
        </h2>
        <p className="mt-1 text-sm text-slate-400">
          Compile, route, and execute real coding tasks via Google Gemini with verified token and latency tracking.
        </p>
      </div>

      <form
        onSubmit={handleExecute}
        className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-4"
      >
        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Coding Task
          </label>
          <textarea
            rows={4}
            value={task}
            onChange={(e) => setTask(e.target.value)}
            placeholder="Enter a real coding task to compile, route, and execute on Google Gemini..."
            className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 p-3.5 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Strategy
            </label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value)}
              className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100"
            >
              <option value="auto">modelpilot/auto</option>
              <option value="economy">modelpilot/economy</option>
              <option value="balanced">modelpilot/balanced</option>
              <option value="reasoning">modelpilot/reasoning</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Budget Cap (USD, optional)
            </label>
            <input
              type="number"
              step="0.0001"
              min="0"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              placeholder="Optional"
              className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder-slate-500"
            />
          </div>
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Context (optional)
            </label>
            <input
              type="text"
              value={context}
              onChange={(e) => setContext(e.target.value)}
              placeholder="Short codebase context"
              className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder-slate-500"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={running || task.trim().length < 3}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50 transition"
        >
          {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
          {running ? 'Executing on Gemini...' : 'Execute Task'}
        </button>
      </form>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {latest && (
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
            <div>
              <div className="text-xs text-slate-400">Execution Result · {latest.task_id}</div>
              <div className="mt-1 flex items-center gap-2">
                <span className="font-mono text-sm font-semibold text-indigo-300">
                  {latest.selected_model}
                </span>
                <StatusBadge value={latest.execution_status} />
              </div>
            </div>
            <div className="flex flex-wrap gap-3 text-xs text-slate-300">
              <span className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                Tokens: <strong>{latest.usage?.total_tokens ?? 'N/A'}</strong> (
                {latest.usage?.input_tokens ?? 0} in / {latest.usage?.output_tokens ?? 0} out)
              </span>
              <span className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                Actual Cost:{' '}
                <strong className="text-emerald-300">
                  {latest.actual_cost != null ? `$${latest.actual_cost.toFixed(6)}` : 'N/A'}
                </strong>
              </span>
              <span className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                Latency: <strong>{Math.round(latest.latency_ms)} ms</strong>
              </span>
            </div>
          </div>

          {latest.routing_decision?.reason && (
            <p className="text-xs text-slate-400">{latest.routing_decision.reason}</p>
          )}

          <div className="rounded-xl border border-slate-800 bg-slate-950 p-4">
            <div className="text-xs font-medium uppercase tracking-wider text-slate-500 mb-2">
              Gemini Output
            </div>
            <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-relaxed text-slate-100">
              {latest.result}
            </pre>
          </div>

          {latest.actual_cost_note && (
            <p className="text-xs text-slate-500">{latest.actual_cost_note}</p>
          )}
        </div>
      )}

      {/* Execution History */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold text-white">Persisted Execution History</h3>
          <button
            type="button"
            onClick={loadHistory}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingHistory ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {loadingHistory ? (
          <p className="mt-4 text-sm text-slate-400">Loading history...</p>
        ) : !history.length ? (
          <p className="mt-4 text-sm text-slate-400">No executions recorded yet.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                  <th className="py-3 pr-4">Category</th>
                  <th className="py-3 pr-4">Complexity</th>
                  <th className="py-3 pr-4">Selected Model</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 pr-4">Tokens</th>
                  <th className="py-3 pr-4">Est. / Actual Cost</th>
                  <th className="py-3">Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {history.map((item) => (
                  <tr key={item.execution_id} className="hover:bg-slate-800/30">
                    <td className="py-3 pr-4 text-slate-200">{item.task_category}</td>
                    <td className="py-3 pr-4 text-slate-300">
                      {item.complexity ? `${item.complexity}/10` : '—'}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-indigo-300">
                      {item.selected_model}
                    </td>
                    <td className="py-3 pr-4">
                      <StatusBadge value={item.execution_status} />
                    </td>
                    <td className="py-3 pr-4 text-slate-300">
                      {item.total_tokens != null ? item.total_tokens.toLocaleString() : '—'}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-300">
                      {item.estimated_cost != null ? `$${item.estimated_cost.toFixed(6)}` : '—'} /{' '}
                      <span className="text-emerald-300">
                        {item.actual_cost != null ? `$${item.actual_cost.toFixed(6)}` : 'N/A'}
                      </span>
                    </td>
                    <td className="py-3 text-slate-300">{Math.round(item.latency_ms)} ms</td>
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
