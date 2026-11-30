import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

const client = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120000,
  headers: {
    'Content-Type': 'application/json',
  },
})

export function extractErrorMessage(err) {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (detail?.error) {
    return typeof detail.error === 'string'
      ? detail.error
      : detail.error.message || JSON.stringify(detail.error)
  }
  return err?.message || 'Unexpected request error.'
}

export async function getHealth() {
  const { data } = await client.get('/health')
  return data
}

export async function getProviders() {
  const { data } = await client.get('/api/providers')
  return data
}

export async function getModels(refresh = false) {
  const { data } = await client.get('/api/models', { params: { refresh } })
  return data
}

export async function analyzeTask(task, context = '') {
  const payload = { task }
  if (context && context.trim()) payload.context = context.trim()
  const { data } = await client.post('/api/analyze-task', payload)
  return data
}

export async function routeTask({ task, context, task_plan, budget_usd, strategy = 'auto' }) {
  const payload = { strategy }
  if (task) payload.task = task
  if (context && context.trim()) payload.context = context.trim()
  if (task_plan) payload.task_plan = task_plan
  if (budget_usd !== '' && budget_usd !== null && budget_usd !== undefined) {
    payload.budget_usd = Number(budget_usd)
  }
  const { data } = await client.post('/api/route-task', payload)
  return data
}

export async function executeTask({ task, context, budget_usd, strategy = 'auto', model_override }) {
  const payload = { task, strategy }
  if (context && context.trim()) payload.context = context.trim()
  if (budget_usd !== '' && budget_usd !== null && budget_usd !== undefined) {
    payload.budget_usd = Number(budget_usd)
  }
  if (model_override) payload.model_override = model_override
  const { data } = await client.post('/api/execute-task', payload)
  return data
}

export async function getAnalytics() {
  const { data } = await client.get('/api/analytics')
  return data
}

export async function getPersistedExecutions(limit = 50) {
  const { data } = await client.get('/api/analytics/executions', { params: { limit } })
  return data
}

export async function runBaselineComparison({ task, baseline_model, context, budget_usd }) {
  const payload = { task, baseline_model }
  if (context && context.trim()) payload.context = context.trim()
  if (budget_usd !== '' && budget_usd !== null && budget_usd !== undefined) {
    payload.budget_usd = Number(budget_usd)
  }
  const { data } = await client.post('/api/analytics/compare', payload)
  return data
}
