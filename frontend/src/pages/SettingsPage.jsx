import { useEffect, useState } from 'react'
import { RefreshCw, ShieldCheck } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import { API_BASE_URL, extractErrorMessage, getProviders } from '../services/api'

export default function SettingsPage() {
  const [providerStatus, setProviderStatus] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const checkProvider = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getProviders()
      setProviderStatus(data)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    checkProvider()
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-white">Settings &amp; Provider Health</h2>
          <p className="mt-1 text-sm text-slate-400">
            Verify live Google Gemini API connectivity and review backend security configuration.
          </p>
        </div>
        <button
          type="button"
          onClick={checkProvider}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Test Gemini Connectivity
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold text-white">Google Gemini Provider Status</h3>
            <p className="text-xs text-slate-400">
              SDK: <span className="font-mono text-slate-200">google-genai</span> · Backend URL:{' '}
              <span className="font-mono text-indigo-300">
                {API_BASE_URL || window.location.origin}
              </span>
            </p>
          </div>
          {providerStatus && <StatusBadge value={providerStatus.status} />}
        </div>

        {loading ? (
          <p className="text-sm text-slate-400">Testing connectivity to Google Gemini...</p>
        ) : providerStatus ? (
          <>
            {providerStatus.error && (
              <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                {providerStatus.error}
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {(providerStatus.models || []).map((m) => (
                <div
                  key={m.model_id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 text-xs space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-slate-100">{m.model_id}</span>
                    <StatusBadge
                      value={m.available === true ? 'available' : m.available === false ? 'unavailable' : 'unknown'}
                    />
                  </div>
                  <div className="text-slate-400">
                    Context: {m.input_token_limit ? m.input_token_limit.toLocaleString() : 'Unknown'}
                  </div>
                  <div className="text-slate-400">
                    Max Output: {m.output_token_limit ? m.output_token_limit.toLocaleString() : 'Unknown'}
                  </div>
                  {m.note && <p className="text-slate-500">{m.note}</p>}
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>

      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-6">
        <div className="flex items-center gap-2 text-emerald-400">
          <ShieldCheck className="h-5 w-5" />
          <h3 className="text-base font-semibold text-white">Security &amp; Reliability Controls</h3>
        </div>
        <ul className="mt-3 space-y-2 text-sm text-slate-300 list-disc pl-5">
          <li>
            <code className="text-indigo-300">GEMINI_API_KEY</code> is loaded strictly on the backend from environment variables and is never sent to the frontend or connected coding agents.
          </li>
          <li>
            Connected coding agents authenticate to <code className="text-indigo-300">/v1/chat/completions</code> using a separate <code className="text-indigo-300">MODELPILOT_API_KEY</code> with constant-time comparison and per-client rate limiting.
          </li>
          <li>
            SQLite analytics store only task category, language, complexity, token counts, costs, and latency — raw user source code and conversation prompts are not retained in the database.
          </li>
          <li>
            ModelPilot never executes arbitrary user code or shell commands on the backend.
          </li>
        </ul>
      </div>
    </div>
  )
}
