import { useState } from 'react'
import { Loader2, Sparkles } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import { analyzeTask, extractErrorMessage } from '../services/api'

const SAMPLE_TASKS = [
  'Explain this Python decorator function in simple terms.',
  'Create a React registration component with form validation.',
  'Design a FastAPI authentication system with JWT, PostgreSQL models, and role-based authorization.',
]

export default function TaskAnalyzerPage() {
  const [task, setTask] = useState('')
  const [context, setContext] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const handleAnalyze = async (e) => {
    e.preventDefault()
    if (!task.trim()) return
    setLoading(true)
    setError(null)
    try {
      const data = await analyzeTask(task, context)
      setResult(data)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const plan = result?.task_plan

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-white">Task Analyzer</h2>
        <p className="mt-1 text-sm text-slate-400">
          Compile natural-language coding tasks into validated Task Execution Plans using Google Gemini.
        </p>
      </div>

      <form
        onSubmit={handleAnalyze}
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
            placeholder="e.g., Create a complete authentication system using FastAPI, PostgreSQL, and JWT..."
            className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 p-3.5 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <div className="mt-2 flex flex-wrap gap-2">
            {SAMPLE_TASKS.map((sample) => (
              <button
                key={sample}
                type="button"
                onClick={() => setTask(sample)}
                className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-400 hover:border-slate-700 hover:text-slate-200 transition"
              >
                {sample.slice(0, 48)}...
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Optional Context
          </label>
          <textarea
            rows={2}
            value={context}
            onChange={(e) => setContext(e.target.value)}
            placeholder="Optional codebase notes, constraints, or snippet..."
            className="mt-2 w-full rounded-xl border border-slate-700 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={loading || task.trim().length < 3}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50 transition"
        >
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
          {loading ? 'Analyzing with Gemini...' : 'Analyze Task'}
        </button>
      </form>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {plan && (
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
            <div>
              <h3 className="text-lg font-semibold text-white">Task Execution Plan</h3>
              <p className="text-xs text-slate-400">
                Compiled by <span className="font-mono text-indigo-300">{result.compiler_model}</span> in{' '}
                {Math.round(result.latency_ms)} ms
              </p>
            </div>
            <StatusBadge value={plan.task_type} tone="indigo" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Complexity Score</div>
              <div className="mt-1.5 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-white">{plan.complexity_score}</span>
                <span className="text-xs text-slate-500">/ 10</span>
              </div>
              <div className="mt-2 h-2 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full rounded-full bg-indigo-500"
                  style={{ width: `${plan.complexity_score * 10}%` }}
                />
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Language &amp; Framework</div>
              <div className="mt-1.5 text-base font-semibold text-white">
                {plan.programming_language}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                Framework: {plan.framework || 'None / Standard library'}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2">
              <div className="text-xs text-slate-400">Requirements</div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Reasoning</span>
                <StatusBadge value={plan.reasoning_required} />
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Context</span>
                <StatusBadge value={plan.context_required} />
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">Risk</span>
                <StatusBadge value={plan.risk_level} />
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
              <div className="text-xs text-slate-400">Estimated Tokens</div>
              <div className="mt-2 space-y-1 text-sm">
                <div className="flex justify-between">
                  <span className="text-slate-400">Input:</span>
                  <span className="font-mono text-slate-200">
                    {plan.estimated_input_tokens.toLocaleString()}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Output:</span>
                  <span className="font-mono text-slate-200">
                    {plan.estimated_output_tokens.toLocaleString()}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <div>
            <div className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Required Capabilities
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {plan.required_capabilities.map((cap) => (
                <StatusBadge key={cap} value={cap} tone="indigo" />
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Compiler Explanation
            </div>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-200">{plan.explanation}</p>
          </div>
        </div>
      )}
    </div>
  )
}
