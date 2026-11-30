import { useEffect, useState } from 'react'
import CopyBlock from '../components/CopyBlock'
import StatusBadge from '../components/StatusBadge'
import { API_BASE_URL, getHealth } from '../services/api'

export default function IntegrationsPage() {
  const [health, setHealth] = useState(null)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null))
  }, [])

  const gatewayBase = API_BASE_URL || window.location.origin
  const v1Url = `${gatewayBase}/v1`

  const opencodeConfig = JSON.stringify(
    {
      $schema: 'https://opencode.ai/config.json',
      provider: {
        modelpilot: {
          npm: '@ai-sdk/openai-compatible',
          name: 'ModelPilot AI (Gemini Router)',
          options: {
            baseURL: v1Url,
            apiKey: '{env:MODELPILOT_API_KEY}',
          },
          models: {
            'modelpilot/auto': {
              name: 'ModelPilot Auto (Gemini)',
            },
            'modelpilot/economy': {
              name: 'ModelPilot Economy (Gemini)',
            },
            'modelpilot/balanced': {
              name: 'ModelPilot Balanced (Gemini)',
            },
            'modelpilot/reasoning': {
              name: 'ModelPilot Reasoning (Gemini)',
            },
          },
        },
      },
      model: 'modelpilot/modelpilot/auto',
    },
    null,
    2,
  )

  const mcpConfig = JSON.stringify(
    {
      mcpServers: {
        'modelpilot-ai': {
          command: '/home/munesh-kumar/ModelPilot/backend/.venv/bin/python',
          args: ['-m', 'app.integrations.mcp_server'],
          cwd: '/home/munesh-kumar/ModelPilot/backend',
          env: {
            PYTHONPATH: '/home/munesh-kumar/ModelPilot/backend',
          },
        },
      },
    },
    null,
    2,
  )

  const curlSnippet = `curl ${v1Url}/chat/completions \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $MODELPILOT_API_KEY" \\
  -d '{
    "model": "modelpilot/auto",
    "messages": [
      {"role": "user", "content": "Create a FastAPI health check endpoint."}
    ],
    "stream": false
  }'`

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-white">Agent Integrations</h2>
        <p className="mt-1 text-sm text-slate-400">
          Connect coding agents to ModelPilot AI via the Gemini-backed OpenAI-compatible gateway or Model Context Protocol (MCP).
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-white">OpenAI-Compatible Gateway</span>
            <StatusBadge value={health?.status === 'ok' ? 'ready' : 'offline'} tone={health?.status === 'ok' ? 'emerald' : 'amber'} />
          </div>
          <p className="mt-2 font-mono text-xs text-indigo-300 break-all">{v1Url}</p>
          <p className="mt-2 text-xs text-slate-400">
            100% Google Gemini inference underneath. Authenticates via <code className="text-slate-200">MODELPILOT_API_KEY</code>.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-white">Antigravity MCP Server</span>
            <StatusBadge value="6 tools" tone="indigo" />
          </div>
          <p className="mt-2 text-xs text-slate-400">
            Exposes <code className="text-slate-200">analyze_task</code>,{' '}
            <code className="text-slate-200">recommend_model</code>,{' '}
            <code className="text-slate-200">estimate_cost</code>,{' '}
            <code className="text-slate-200">get_routing_plan</code>,{' '}
            <code className="text-slate-200">execute_task</code>, and{' '}
            <code className="text-slate-200">get_usage_stats</code>.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-white">Key Isolation</span>
            <StatusBadge value="secure" tone="emerald" />
          </div>
          <p className="mt-2 text-xs text-slate-400">
            Never share <code className="text-slate-200">GEMINI_API_KEY</code> with coding agents or the browser. Agents authenticate only with <code className="text-slate-200">MODELPILOT_API_KEY</code>.
          </p>
        </div>
      </div>

      <div className="space-y-5">
        <CopyBlock title="OpenCode Custom Provider Configuration (opencode.json)" code={opencodeConfig} />
        <CopyBlock
          title="Antigravity / MCP-Compatible Agent Configuration (mcp_config.json)"
          code={mcpConfig}
        />
        <CopyBlock title="Generic OpenAI-Compatible Client Test (curl)" code={curlSnippet} />
      </div>

      <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4 text-xs text-amber-200/90">
        <strong>Integration Note:</strong> MCP gives Antigravity and other MCP-compatible agents explicit access to ModelPilot tools; it does not intercept native agent model calls automatically. For automatic chat-completion routing, use the OpenAI-compatible gateway (<code className="text-amber-100">/v1/chat/completions</code>).
      </div>
    </div>
  )
}
