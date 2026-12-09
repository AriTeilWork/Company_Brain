import { api, pathSegment } from './client.ts'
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

/** A laptop registered to a customer (`GET customers/{id}/devices`). */
export interface CustomerDevice {
  device_id: string
  manufacturer: string
  model: string
  serial_number: string
  operating_system: string
  site: string
  status: string
}

/** The API's largest page size for a customer's devices. */
export const CUSTOMER_DEVICE_LIMIT = 100

/** Loads one customer by ID. A missing customer rejects with an ApiError of kind `not-found`. */
export function getCustomer(customerId: string, signal?: AbortSignal): Promise<CustomerSummary> {
  return api.getJson<CustomerSummary>(`customers/${pathSegment(customerId)}`, { signal })
}

/** Loads the laptops registered to a customer, up to {@link CUSTOMER_DEVICE_LIMIT}. */
export function listCustomerDevices(customerId: string, signal?: AbortSignal): Promise<ListResponse<CustomerDevice>> {
  return api.getJson<ListResponse<CustomerDevice>>(`customers/${pathSegment(customerId)}/devices`, {
    signal,
    query: { limit: CUSTOMER_DEVICE_LIMIT, offset: 0 },
  })
}
