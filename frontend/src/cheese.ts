// Cheese advent calendar (cheese.haricot.dev): data, mutations and the small helpers both
// pages share. One query holds every cheese of every year (24 a year); all filtering,
// sorting and averages happen here.

import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { request } from './api'
import { isDark } from './theme'

export const DOORS = 24

export interface Cheese {
  year: number
  day: number
  name: string
  grade_alex: number | null
  grade_harry: number | null
  comment: string | null
  origin: string | null
  updated_at: number
}

export type CheeseInput = Pick<Cheese, 'name' | 'grade_alex' | 'grade_harry' | 'comment' | 'origin'>

interface CheeseList {
  cheeses: Cheese[]
  calendar_urls: Record<string, string>
}

const QUERY_KEY = ['cheese']

export function useCheeses() {
  const query = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => request<CheeseList>('GET', '/api/cheese'),
  })
  const cheeses = computed(() => query.data.value?.cheeses ?? [])
  const calendarUrls = computed(() => query.data.value?.calendar_urls ?? {})
  return { query, cheeses, calendarUrls }
}

export function useCheeseMutations() {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: QUERY_KEY })
  return {
    save: useMutation({
      mutationFn: (c: { year: number; day: number; input: CheeseInput }) =>
        request<Cheese>('PUT', `/api/cheese/${c.year}/${c.day}`, {}, c.input),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (c: { year: number; day: number }) =>
        request<void>('DELETE', `/api/cheese/${c.year}/${c.day}`),
      onSuccess: refresh,
    }),
    saveCalendarUrl: useMutation({
      mutationFn: (c: { year: number; url: string }) =>
        request<Record<string, string>>('PUT', `/api/cheese/calendars/${c.year}`, {}, { url: c.url }),
      onSuccess: refresh,
    }),
  }
}

// --- grades -------------------------------------------------------------------------------

export const PEOPLE = [
  { key: 'grade_alex', name: 'Alex', short: 'A' },
  { key: 'grade_harry', name: 'Harry', short: 'H' },
] as const

export type Person = (typeof PEOPLE)[number]['key']

/** Mean of the grades given (one grade alone counts as the average). */
export function together(c: Cheese): number | null {
  const grades = [c.grade_alex, c.grade_harry].filter((g): g is number => g != null)
  return grades.length ? grades.reduce((a, b) => a + b, 0) / grades.length : null
}

/** How far apart the two grades are; null unless both graded. */
export function disagreement(c: Cheese): number | null {
  return c.grade_alex != null && c.grade_harry != null ? Math.abs(c.grade_alex - c.grade_harry) : null
}

export function mean(values: (number | null)[]): number | null {
  const v = values.filter((x): x is number => x != null)
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null
}

/** 7 → "7", 7.5 → "7.5", averages → one decimal. */
export function fmtGrade(g: number | null | undefined, digits = 1): string {
  if (g == null) return '–'
  return Number.isInteger(g) ? String(g) : g.toFixed(digits)
}

export interface YearSummary {
  year: number
  count: number
  alex: number | null
  harry: number | null
  together: number | null
  best: Cheese | null
  worst: Cheese | null
}

export function summarise(year: number, cheeses: Cheese[]): YearSummary {
  const rated = cheeses.filter((c) => together(c) != null)
  const byScore = [...rated].sort((a, b) => together(b)! - together(a)! || a.day - b.day)
  return {
    year,
    count: cheeses.length,
    alex: mean(cheeses.map((c) => c.grade_alex)),
    harry: mean(cheeses.map((c) => c.grade_harry)),
    together: mean(rated.map(together)),
    best: byScore[0] ?? null,
    worst: byScore.length > 1 ? byScore[byScore.length - 1]! : null,
  }
}

/** Chart colours, mirroring the CSS tokens in cheese.css (ECharts needs plain values). */
export const cheeseChartColors = computed(() =>
  isDark.value
    ? { surface: '#211a14', ink: '#f3ead9', ink2: '#cdbfa6', muted: '#9a8a74', grid: '#3a3027', dot: '#e8c37a' }
    : { surface: '#fffdf7', ink: '#2a1f14', ink2: '#5e4d3a', muted: '#8c7b66', grid: '#ece3d2', dot: '#8e5a2a' },
)

// --- calendar dates -----------------------------------------------------------------------

/** Local midnight today (the calendar follows the device's day, i.e. Swiss time at home). */
export function today(): Date {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate())
}

export const doorDate = (year: number, day: number) => new Date(year, 11, day)

/** Whole days from today until the door may be opened (≤ 0: it can be opened). */
export function daysUntil(year: number, day: number): number {
  return Math.round((doorDate(year, day).getTime() - today().getTime()) / 86_400_000)
}

/** Years to offer: every year with cheeses plus the current one, so next season needs no change. */
export function calendarYears(cheeses: Cheese[]): number[] {
  return [...new Set([...cheeses.map((c) => c.year), today().getFullYear()])].sort((a, b) => a - b)
}

/** Year shown at `/`: the current season in December (or once it has cheeses), else last year's. */
export function defaultYear(cheeses: Cheese[]): number {
  const t = today()
  const current = t.getFullYear()
  if (t.getMonth() === 11 || cheeses.some((c) => c.year === current)) return current
  const past = cheeses.map((c) => c.year).filter((y) => y < current)
  return past.length ? Math.max(...past) : current
}

/** Door numbers scattered like a real calendar; the same layout every time for a given year. */
export function doorLayout(year: number): number[] {
  let seed = year * 2654435761
  const random = () => {
    // mulberry32
    seed = (seed + 0x6d2b79f5) | 0
    let t = seed
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
  const doors = Array.from({ length: DOORS }, (_, i) => i + 1)
  for (let i = doors.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1))
    ;[doors[i], doors[j]] = [doors[j]!, doors[i]!]
  }
  return doors
}
