/** A page of results from a list endpoint, e.g. `customers?limit=20&offset=0`. */
export interface ListResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}
