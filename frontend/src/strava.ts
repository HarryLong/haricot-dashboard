// Strava connection status and actions (fitness side). The status holds no activity data,
// only counts and dates of the sync.

import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import { request } from './api'

export interface StravaStatus {
  configured: boolean
  connected: boolean
  athlete_name: string | null
  connected_at: string | null
  webhook: { possible: boolean; active: boolean; since: string | null }
  activities: {
    total: number
    detailed: number
    first: number | null
    last: number | null
    last_sync: number | null
  }
  backfill: {
    started_at: number
    finished_at: number | null
    counts: { listed: number; new: number; queued: number; pages: number } | null
  } | null
  queue: { waiting: number; failed: number }
  paused_until: number | null
}

const KEY = ['strava-status']

export function useStravaStatus() {
  return useQuery({
    queryKey: KEY,
    queryFn: () => request<StravaStatus>('GET', '/api/strava/status'),
    // Follow the backfill while it runs; otherwise an occasional refresh is enough.
    refetchInterval: (q) => (q.state.data?.queue.waiting ? 10_000 : 60_000),
  })
}

export function useStravaActions() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: KEY })
  const post = (path: string) => () => request<unknown>('POST', `/api/strava/${path}`, {}, {})
  return {
    backfill: useMutation({ mutationFn: post('backfill'), onSuccess: refresh }),
    webhook: useMutation({ mutationFn: post('webhook'), onSuccess: refresh }),
    disconnect: useMutation({ mutationFn: post('disconnect'), onSuccess: refresh }),
  }
}
