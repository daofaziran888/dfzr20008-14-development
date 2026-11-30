/** 经费复核转交（接办）接口封装：接办凭证、补件、复核、签认、付款、对账。 */
import { request } from './client'

export type ApiResult<T = Record<string, unknown>> = {
  ok: boolean
  message: string
} & Partial<T>

async function post<T>(path: string, body: Record<string, unknown>): Promise<ApiResult<T>> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as ApiResult<T>
}

async function get<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('经费复核数据读取失败')
  return (await response.json()) as T
}

// --- 接办凭证 ---
export function issueHandover(body: {
  fund_id: number
  accountant: string
  material_scope?: string
  sign_owner?: string
  fund_code?: string
}) {
  return post('/api/fund-review/handovers', body)
}

export function claimLegacyHandover(body: { fund_code: string; accountant: string }) {
  return post('/api/fund-review/handovers/claim-legacy', body)
}

export function getHandover(fundId: number) {
  return get<{ ok: boolean; handover: Record<string, unknown> | null }>(
    `/api/fund-review/handovers/${fundId}`,
  )
}

// --- 补件 ---
export function saveSupplement(body: {
  fund_id: number
  item: string
  channel: string
  accountant: string
  amount?: number
  eval_id?: number
  return_reason?: string
  material_ready?: boolean
  reserve_only?: boolean
  received_before_reassign?: boolean
}) {
  return post<{ need_confirm_takeover?: boolean }>('/api/fund-review/supplements', body)
}

export function confirmTakeover(supplementId: number, accountant: string) {
  return post(`/api/fund-review/supplements/${supplementId}/takeover`, {
    supplement_id: supplementId,
    accountant,
  })
}

export function completeSupplement(supplementId: number, accountant: string) {
  return post(`/api/fund-review/supplements/${supplementId}/complete`, {
    supplement_id: supplementId,
    accountant,
  })
}

export function listSupplements(fundId: number) {
  return get<{ ok: boolean; items: Record<string, unknown>[] }>(
    `/api/fund-review/supplements/${fundId}`,
  )
}

// --- 复核 ---
export function submitReview(body: {
  fund_id: number
  accountant: string
  conclusion: string
  eval_id?: number
  return_reason?: string
}) {
  return post<{ deduped?: boolean }>('/api/fund-review/reviews', body)
}

export function issueReview(body: { fund_id: number; review_id: number; accountant: string }) {
  return post('/api/fund-review/reviews/issue', body)
}

export function listReviews(fundId: number) {
  return get<{ ok: boolean; items: Record<string, unknown>[] }>(
    `/api/fund-review/reviews/${fundId}`,
  )
}

// --- 签认与付款 ---
export function signAmount(body: {
  fund_id: number
  item: string
  amount: number
  accountant: string
}) {
  return post<{ blocked_pending?: boolean }>('/api/fund-review/signoffs', body)
}

export function payItems(body: {
  fund_id: number
  accountant: string
  items?: string[]
}) {
  return post<{ paid_total?: number; paid?: unknown[]; skipped?: unknown[] }>(
    '/api/fund-review/payments',
    body,
  )
}

export function listSignoffs(fundId: number) {
  return get<{ ok: boolean; items: Record<string, unknown>[] }>(
    `/api/fund-review/signoffs/${fundId}`,
  )
}

// --- 对账 ---
export function reconcile(fundId: number) {
  return get<Record<string, unknown>>(`/api/fund-review/reconcile/${fundId}`)
}
