import { useEffect, useState } from 'react'
import axios from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || ''

export default function App() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    axios
      .get(`${API_BASE}/health`)
      .then((res) => setHealth(res.data))
      .catch((err) => setError(err.message))
  }, [])

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-6">
      <div className="max-w-lg w-full rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl">
        <h1 className="text-2xl font-semibold tracking-tight text-white">ModelPilot AI</h1>
        <p className="mt-2 text-sm text-slate-400">
          Intelligent Task Compilation &amp; Gemini Model Routing for Coding Agents
        </p>
        <div className="mt-6 rounded-xl border border-slate-800 bg-slate-950/70 p-4 text-sm">
          <div className="text-xs uppercase tracking-wider text-slate-500">Backend Status</div>
          {health ? (
            <pre className="mt-2 overflow-x-auto text-emerald-400">
              {JSON.stringify(health, null, 2)}
            </pre>
          ) : error ? (
            <p className="mt-2 text-amber-400">Backend unreachable: {error}</p>
          ) : (
            <p className="mt-2 text-slate-400">Checking backend health...</p>
          )}
        </div>
      </div>
    </div>
  )
}
