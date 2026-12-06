/** 代审交接、补充报告、复核签章与公报采用凭据的接口封装。 */
import { request } from './client'

export type FlowResponse = {
  ok: boolean
  message: string
  [key: string]: unknown
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

export type CustodyItem = {
  报告id: number
  报告号: string
  调查流域: string
  调查内容: string
  原复核人: string
  当前经办人: string
  审理归属: string
  范围依据: string
  交接单号: string
  回执号: string
  实际代审范围: string[]
  现行签章: { id: number; 签章号: string; 签章人: string; 签章时间: string; 代审: boolean; status: string } | null
  全部签章号: string[]
}

export type CustodyOverview = {
  items: CustodyItem[]
  orders: Record<string, unknown>[]
  receipts: Record<string, unknown>[]
}

export type SealRow = Record<string, any>

export type CredentialRow = Record<string, any>

export const surveyFlowApi = {
  custody: () => getJson<CustodyOverview>('/api/survey-handover/custody'),
  listOrders: () => getJson<{ items: Record<string, any>[]; total: number }>('/api/survey-handover/orders'),
  createOrder: (body: Record<string, unknown>) => postJson<FlowResponse>('/api/survey-handover/orders', body),
  createReceipt: (orderId: number, body: Record<string, unknown>) =>
    postJson<FlowResponse>(`/api/survey-handover/orders/${orderId}/receipts`, body),
  listReceipts: () => getJson<{ items: Record<string, any>[]; total: number }>('/api/survey-handover/receipts'),
  listSupplements: (reportNo = '') =>
    getJson<{ items: Record<string, any>[]; total: number }>(
      `/api/basin_survey/supplements${reportNo ? `?报告号=${encodeURIComponent(reportNo)}` : ''}`,
    ),
  submitSupplement: (body: Record<string, unknown>) =>
    postJson<FlowResponse>('/api/basin_survey/supplements', body),
  listSeals: () => getJson<{ items: SealRow[]; total: number }>('/api/basin_survey/seals'),
  issueSeal: (body: Record<string, unknown>) => postJson<FlowResponse>('/api/basin_survey/seals', body),
  claimReport: (reportId: number, body: Record<string, unknown>) =>
    postJson<FlowResponse>(`/api/basin_survey/${reportId}/claim`, body),
  gazetteSeals: (gazetteId: number) =>
    getJson<{ gazette: Record<string, any> | null; credentials: CredentialRow[]; 进入本期报告号: string[] }>(
      `/api/water_resource/${gazetteId}/seals`,
    ),
  adoptSeals: (gazetteId: number, body: Record<string, unknown>) =>
    postJson<FlowResponse & { credentials?: CredentialRow[]; 范围核对?: Record<string, any>[]; 进入本期报告号?: string[] }>(
      `/api/water_resource/${gazetteId}/adopt-seals`,
      body,
    ),
  scopeAudit: (gazetteId: number) =>
    getJson<{ gazette: Record<string, any>; credentials: CredentialRow[]; custody: CustodyItem[]; 进入本期报告号: string[] }>(
      `/api/water_resource/${gazetteId}/scope-audit`,
    ),
  verifyCredential: (credentialId: number) =>
    getJson<{ credential: CredentialRow; digest_valid: boolean }>(
      `/api/gazette-adoptions/${credentialId}/verify`,
    ),
}
