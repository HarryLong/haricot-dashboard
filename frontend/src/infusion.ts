// Shared infusion-set status logic: one query, used by the banner, the Overview card and
// the Infusion sets page; recording a change refreshes everything that depends on it.

import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api, type InfusionChange } from './api'

/** Within this many hours of the due time the reminder turns "due soon". */
export const DUE_SOON_HOURS = 12

export type DueState = 'none' | 'ok' | 'soon' | 'overdue'

export function useInfusionStatus() {
  const query = useQuery({
    queryKey: ['infusion-status'],
    queryFn: api.infusionStatus,
    refetchInterval: 60_000,
  })
  const state = computed<DueState>(() => {
    const s = query.data.value
    if (!s || s.due_in_s == null) return 'none'
    if (s.due_in_s <= 0) return 'overdue'
    return s.due_in_s <= DUE_SOON_HOURS * 3600 ? 'soon' : 'ok'
  })
  return { query, state }
}

/** Invalidate everything that shows infusion-set data. */
function useRefresh() {
  const client = useQueryClient()
  return () => {
    client.invalidateQueries({ queryKey: ['infusion-status'] })
    client.invalidateQueries({ queryKey: ['infusion-history'] })
    client.invalidateQueries({ queryKey: ['infusion-chart'] })
  }
}

/** "Set changed now" with a short undo window instead of a confirmation dialog. */
export function useRecordChange() {
  const refresh = useRefresh()
  const lastRecorded = ref<{ change: InfusionChange; created: boolean } | null>(null)
  let undoTimer: number | undefined

  const record = useMutation({
    mutationFn: (change: { ts?: string; note?: string } = {}) => api.recordInfusionChange(change),
    onSuccess: (result) => {
      lastRecorded.value = { change: result.change, created: result.created }
      window.clearTimeout(undoTimer)
      undoTimer = window.setTimeout(() => (lastRecorded.value = null), 15_000)
      refresh()
    },
  })
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteInfusionChange(id),
    onSuccess: (_, id) => {
      if (lastRecorded.value?.change.id === id) lastRecorded.value = null
      refresh()
    },
  })
  const update = useMutation({
    mutationFn: (v: { id: number; ts?: string; note?: string }) =>
      api.updateInfusionChange(v.id, { ts: v.ts, note: v.note }),
    onSuccess: () => refresh(),
  })
  return { record, remove, update, lastRecorded }
}

export function fmtDuration(seconds: number): string {
  const s = Math.abs(seconds)
  const days = Math.floor(s / 86_400)
  const hours = Math.floor((s % 86_400) / 3600)
  const minutes = Math.floor((s % 3600) / 60)
  if (days > 0) return hours ? `${days} d ${hours} h` : `${days} d`
  if (hours > 0) return minutes ? `${hours} h ${minutes} min` : `${hours} h`
  return `${minutes} min`
}

const pad = (n: number) => String(n).padStart(2, '0')

/** Local "yyyy-mm-ddThh:mm" for <input type="datetime-local">. */
export const toLocalInput = (d: Date | number) => {
  const x = new Date(d)
  return `${x.getFullYear()}-${pad(x.getMonth() + 1)}-${pad(x.getDate())}T${pad(x.getHours())}:${pad(x.getMinutes())}`
}

export const fmtDays = (d: number | null | undefined) =>
  d == null ? '–' : `${d.toFixed(1)} d`
