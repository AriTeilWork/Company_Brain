import { api, pathSegment } from './client.ts'
import type { ListResponse } from './types.ts'

/** One row of a ticket history (`GET customers/{id}/tickets`, `GET devices/{id}/tickets`). */
export interface TicketSummary {
  ticket_id: string
  customer_id: string
  /** Null for tickets without a linked laptop. */
  device_id: string | null
  /** ISO 8601 timestamp with a UTC offset. */
  opened_at: string
  title: string
  status: string
}

/** All fields of one ticket (`GET tickets/{id}`). */
export interface TicketDetail extends TicketSummary {
  description: string
  /** Null while the ticket is unresolved. */
  resolution: string | null
}

/** The API's largest page size for a ticket history. */
export const TICKET_HISTORY_LIMIT = 100

/** The API returns ticket histories newest first. */
export function listCustomerTickets(customerId: string, signal?: AbortSignal): Promise<ListResponse<TicketSummary>> {
  return api.getJson<ListResponse<TicketSummary>>(`customers/${pathSegment(customerId)}/tickets`, {
    signal,
    query: { limit: TICKET_HISTORY_LIMIT, offset: 0 },
  })
}

/** The API returns ticket histories newest first. */
export function listDeviceTickets(deviceId: string, signal?: AbortSignal): Promise<ListResponse<TicketSummary>> {
  return api.getJson<ListResponse<TicketSummary>>(`devices/${pathSegment(deviceId)}/tickets`, {
    signal,
    query: { limit: TICKET_HISTORY_LIMIT, offset: 0 },
  })
}

/** Loads one ticket by ID. A missing ticket rejects with an ApiError of kind `not-found`. */
export function getTicket(ticketId: string, signal?: AbortSignal): Promise<TicketDetail> {
  return api.getJson<TicketDetail>(`tickets/${pathSegment(ticketId)}`, { signal })
}
