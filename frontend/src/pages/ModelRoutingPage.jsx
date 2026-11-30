import { useEffect, useState } from 'react'
import { GitBranch, Loader2, RefreshCw } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import { extractErrorMessage, getModels, routeTask } from '../services/api'

export default function ModelRoutingPage() {
  const [models, setModels] = useState([])
  const [loadingModels, setLoadingModels] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [task, setTask] = useState('')
  const [strategy, setStrategy] = useState('auto')
  const [budget, setBudget] = useState('')
  const [routing, setRouting] = useState(false)
  const [decision, setDecision] = useState(null)
  const [error, setError] = useState(null)

  const fetchModels = async (refresh = false) => {
    if (refresh) setRefreshing(true)
    else setLoadingModels(true)
    setError(null)
    try {
      const data = await getModels(refresh)
      setModels(data.models || [])
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoadingModels(false)
      setRefreshing(false)
    }
  }

  useEffect(() => {
    fetchModels(false)
  }, [])

  const handleRoute = async (e) => {
    e.preventDefault()
    if (!task.trim()) return
    setRouting(true)
    setError(null)
    try {
      const data = await routeTask({
        task,
        strategy,
        budget_usd: budget === '' ? null : Number(budget),
      })
      setDecision(data)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setRouting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-white">Model Routing</h2>
          <p className="mt-1 text-sm text-slate-400">
            Inspect the Google Gemini Model Registry and test requirement-first cost-optimal routing.
          </p>
        </div>
        <button
          type="button"
          onClick={() => fetchModels(true)}
          disabled={refreshing}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50 transition"
        >
          <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
          Verify Live Availability
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* Registry table */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
        <h3 className="text-base font-semibold text-white">Configured Google Gemini Models</h3>
        {loadingModels ? (
          <p className="mt-4 text-sm text-slate-400">Loading Gemini registry...</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                  <th className="py-3 pr-4">Model</th>
                  <th className="py-3 pr-4">Availability</th>
                  <th className="py-3 pr-4">Context / Output</th>
                  <th className="py-3 pr-4">Pricing (per 1M)</th>
                  <th className="py-3 pr-4">Max Complexity</th>
                  <th className="py-3">Capabilities</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {models.map((m) => (
                  <tr key={m.model_id} className="align-top hover:bg-slate-800/30">
                    <td className="py-3.5 pr-4">
                      <div className="font-medium text-white">{m.display_name}</div>
                      <div className="font-mono text-xs text-indigo-300">{m.model_id}</div>
                    </td>
                    <td className="py-3.5 pr-4">
                      <StatusBadge value={m.availability} />
                    </td>
                    <td className="py-3.5 pr-4 text-xs text-slate-300">
                      <div>
                        In: {m.context_window ? m.context_window.toLocaleString() : 'Unknown'}
                      </div>
                      <div>
                        Out: {m.max_output_tokens ? m.max_output_tokens.toLocaleString() : 'Unknown'}
                      </div>
                    </td>
                    <td className="py-3.5 pr-4 text-xs text-slate-300">
                      {m.pricing_status === 'verified_standard_tier' ? (
                        <div>
                          <div>In: ${m.input_price_per_million?.toFixed(2)}</div>
                          <div>Out: ${m.output_price_per_million?.toFixed(2)}</div>
                        </div>
                      ) : (
                        <StatusBadge value="unknown" />
                      )}
                    </td>
                    <td className="py-3.5 pr-4 text-slate-200">
                      {m.max_recommended_complexity}/10 ({m.reasoning_tier})
                    </td>
                    <td className="py-3.5">
                      <div className="flex flex-wrap gap-1.5">
                        {m.capabilities.map((cap) => (
                          <span
                            key={cap}
                            className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 text-[11px] text-slate-300"
                          >
                            {cap}
                          </span>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Routing Simulator */}
      <form
        onSubmit={handleRoute}
        className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-4"
      >
        <h3 className="text-base font-semibold text-white">Test Routing Decision</h3>
        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Coding Task
          </label>
          <textarea
            rows={3}
            value={task}
            onChange={(e) => setTask(e.target.value)}
            placeholder="Describe a coding task to inspect which Gemini model ModelPilot selects..."
            className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Routing Strategy
            </label>
            <select
              value={strategy}
              onChange={(e) => setStrategy(e.target.value)}
              className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
            >
              <option value="auto">modelpilot/auto (Balanced cost &amp; requirements)</option>
              <option value="economy">modelpilot/economy (Cost-prioritized)</option>
              <option value="balanced">modelpilot/balanced (Flash-tier minimum)</option>
              <option value="reasoning">modelpilot/reasoning (High-reasoning tier)</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
              Max Budget (USD, optional)
            </label>
            <input
              type="number"
              step="0.0001"
              min="0"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              placeholder="e.g., 0.05"
              className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={routing || task.trim().length < 3}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50 transition"
        >
          {routing ? <Loader2 className="h-4 w-4 animate-spin" /> : <GitBranch className="h-4 w-4" />}
          {routing ? 'Evaluating Models...' : 'Route Task'}
        </button>
      </form>

      {decision && (
        <div className="rounded-2xl border border-indigo-500/30 bg-slate-900/80 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="text-xs uppercase tracking-wider text-indigo-400">Selected Model</span>
              <h3 className="mt-1 text-xl font-semibold text-white">
                {decision.display_name}{' '}
                <span className="font-mono text-sm text-indigo-300">({decision.selected_model})</span>
              </h3>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge value={`Complexity ${decision.complexity}/10`} tone="indigo" />
              <StatusBadge
                value={
                  decision.estimated_cost != null
                    ? `Est. $${decision.estimated_cost.toFixed(6)}`
                    : 'Cost Unknown'
                }
                tone="emerald"
              />
            </div>
          </div>

          <p className="text-sm text-slate-200 leading-relaxed">{decision.reason}</p>

          <div>
            <div className="text-xs font-medium uppercase tracking-wider text-slate-400 mb-2">
              Candidate Evaluation Breakdown
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {(decision.candidates || []).map((c) => (
                <div
                  key={c.model_id}
                  className={`rounded-xl border p-3.5 text-xs ${
                    c.model_id === decision.selected_model
                      ? 'border-emerald-500/40 bg-emerald-500/5'
                      : c.eligible
                        ? 'border-slate-700 bg-slate-950/70'
                        : 'border-slate-800 bg-slate-950/40 opacity-80'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-slate-100">{c.model_id}</span>
                    <StatusBadge
                      value={
                        c.model_id === decision.selected_model
                          ? 'selected'
                          : c.eligible
                            ? 'fallback'
                            : 'rejected'
                      }
                      tone={
                        c.model_id === decision.selected_model
                          ? 'emerald'
                          : c.eligible
                            ? 'indigo'
                            : 'rose'
                      }
                    />
                  </div>
                  <div className="mt-2 text-slate-400">
                    Est. cost:{' '}
                    <span className="text-slate-200">
                      {c.estimated_cost != null ? `$${c.estimated_cost.toFixed(6)}` : 'Unknown'}
                    </span>
                  </div>
                  {c.rejection_reasons?.length > 0 && (
                    <ul className="mt-2 list-disc pl-4 space-y-1 text-rose-300">
                      {c.rejection_reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
