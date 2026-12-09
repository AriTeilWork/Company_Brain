export { api, createApiClient, pathSegment, DEFAULT_TIMEOUT_MS } from './client.ts'
export type { ApiClient, ApiClientOptions, QueryValue, RequestOptions } from './client.ts'
export { apiBaseUrl, DEFAULT_API_BASE_URL, normalizeBaseUrl } from './config.ts'
export { ApiError, errorKindForStatus, isAbortError, isApiError } from './errors.ts'
export type { ApiErrorKind } from './errors.ts'
export type { ListResponse } from './types.ts'
export { useLatestRequest } from './useLatestRequest.ts'
export { GUIDE_PAGE_SIZE, searchGuides } from './guides.ts'
export type { GuideDetail, GuideSummary } from './guides.ts'
export { CUSTOMER_PAGE_SIZE, searchCustomers } from './customers.ts'
export type { CustomerSummary } from './customers.ts'
export {
  CUSTOMER_DEVICE_LIMIT,
  CUSTOMER_PAGE_SIZE,
  getCustomer,
  listCustomerDevices,
  searchCustomers,
} from './customers.ts'
export type { CustomerDevice, CustomerSummary } from './customers.ts'
export { errorMessage } from './errorMessage.ts'
