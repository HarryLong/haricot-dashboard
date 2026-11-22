// Notes: add / edit / delete, refreshing every view that shows them.

import { useMutation, useQueryClient } from '@tanstack/vue-query'

import { api } from './api'

export const NOTE_MAX_LENGTH = 500

export function useNoteMutations() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: ['notes'] })
  return {
    add: useMutation({
      mutationFn: (n: { ts?: string; text: string }) => api.addNote(n),
      onSuccess: refresh,
    }),
    update: useMutation({
      mutationFn: (n: { id: number; ts?: string; text?: string }) =>
        api.updateNote(n.id, { ts: n.ts, text: n.text }),
      onSuccess: refresh,
    }),
    remove: useMutation({ mutationFn: (id: number) => api.deleteNote(id), onSuccess: refresh }),
  }
}

/** Escape user text before it goes into chart tooltips (they render HTML). */
export function escapeHtml(text: string): string {
  return text.replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!,
  )
}

export const shorten = (text: string, max = 24) =>
  text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`
