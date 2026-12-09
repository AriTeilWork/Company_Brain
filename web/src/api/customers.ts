import { api } from './client.ts'
import type { ListResponse } from './types.ts'

/** A customer as returned by the customer search and detail endpoints. */
export interface CustomerSummary {
  customer_id: string
  organisation_name: string
  support_email: string
  site: string
}

export const CUSTOMER_PAGE_SIZE = 20

/**
 * Searches customers by organisation name or customer ID (`GET customers`).
 * An empty search lists all customers. The API decides the page size it returns.
 */
export function searchCustomers(
  search: { q: string; offset: number; limit?: number },
  signal?: AbortSignal,
): Promise<ListResponse<CustomerSummary>> {
  return api.getJson<ListResponse<CustomerSummary>>('customers', {
    signal,
    query: { q: search.q.trim(), limit: search.limit ?? CUSTOMER_PAGE_SIZE, offset: search.offset },
  })
}
