import { api, pathSegment } from './client.ts'

/** A laptop with the customer it is registered to (`GET devices/{id}`). */
export interface DeviceDetail {
  device_id: string
  manufacturer: string
  model: string
  serial_number: string
  operating_system: string
  site: string
  status: string
  customer: {
    customer_id: string
    organisation_name: string
  }
}

/**
 * Looks up one device by its exact ID. There is no device search: an unknown
 * ID rejects with an ApiError of kind `not-found`.
 */
export function getDevice(deviceId: string, signal?: AbortSignal): Promise<DeviceDetail> {
  return api.getJson<DeviceDetail>(`devices/${pathSegment(deviceId)}`, { signal })
}
