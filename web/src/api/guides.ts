import { api } from './client.ts'
import type { ListResponse } from './types.ts'

export interface GuideSummary {
  guide_id: string
  title: string
  version: string
  effective_from: string
  effective_until: string | null
}

export interface GuideDetail extends GuideSummary {
  markdown_body: string
}

export const GUIDE_PAGE_SIZE = 20

export function searchGuides(
  search: { q: string; offset: number; limit?: number },
  signal?: AbortSignal,
): Promise<ListResponse<GuideSummary>> {
  return api.getJson<ListResponse<GuideSummary>>('guides', {
    signal,
    query: { q: search.q.trim(), limit: search.limit ?? GUIDE_PAGE_SIZE, offset: search.offset },
  })
}
