import { api, pathSegment } from './client.ts'
import type { ListResponse } from './types.ts'

export interface CustomerAgreement {
  agreement_id: string
  customer_id: string
  title: string
  support_plan: string
  valid_from: string
  valid_until: string
  pdf_url: string
}

export const CUSTOMER_AGREEMENT_LIMIT = 100

/** Lists the agreements belonging to one customer. */
export function listCustomerAgreements(
  customerId: string,
  signal?: AbortSignal,
): Promise<ListResponse<CustomerAgreement>> {
  return api.getJson<ListResponse<CustomerAgreement>>(`customers/${pathSegment(customerId)}/agreements`, {
    signal,
    query: { limit: CUSTOMER_AGREEMENT_LIMIT, offset: 0 },
  })
}

/** Resolves the API-provided PDF path against the configured API origin. */
export function agreementPdfHref(pdfUrl: string): string {
  const apiRoot = new URL(api.baseUrl, globalThis.location.origin)
  return new URL(pdfUrl, apiRoot).toString()
}
