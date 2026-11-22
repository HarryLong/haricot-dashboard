// All statistic tiles of the dashboard, built from the API data and tagged by type so the
// filter buttons can show or hide them. One grid, one tile format.

import type { InfusionHistory, InsulinDay, Metrics } from './api'
import { fmtDays } from './infusion'
import type { Section } from './sections'
import { fmtMmol, fmtPct } from './units'

export interface Tile {
  type: Section
  label: string
  value: string
  detail?: string
  target?: string
  /** true = meets target, false = misses it, undefined = no target */
  ok?: boolean
  miss?: string
}

const sum = (...values: (number | undefined)[]) => values.reduce<number>((a, v) => a + (v ?? 0), 0)
const avg = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null)
const fmt = (v: number | null | undefined, digits = 1) => (v == null ? '–' : v.toFixed(digits))

/** Kovatchev risk bands (see metricInfo.ts). */
const lbgiBand = (v: number) =>
  v < 1.1 ? 'minimal risk' : v < 2.5 ? 'low risk' : v <= 5 ? 'moderate risk' : 'high risk'
const hbgiBand = (v: number) => (v < 4.5 ? 'low risk' : v <= 9 ? 'moderate risk' : 'high risk')

export function glucoseTiles(m: Metrics | undefined): Tile[] {
  if (!m || !m.readings) return []
  const below = sum(m.time_low_pct, m.time_very_low_pct)
  const above = sum(m.time_high_pct, m.time_very_high_pct)
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'glucose', ...tile })
  return [
    t({
      label: 'Time in range',
      detail: '3.9–10.0 mmol/L',
      value: fmtPct(m.time_in_range_pct),
      target: '> 70%',
      ok: (m.time_in_range_pct ?? 0) > 70,
      miss: 'below target',
    }),
    t({
      label: 'Time in tight range',
      detail: '3.9–7.8 mmol/L',
      value: fmtPct(m.time_in_tight_range_pct),
      target: '> 50%',
      ok: (m.time_in_tight_range_pct ?? 0) > 50,
      miss: 'below target',
    }),
    t({
      label: 'Time below range',
      detail: '< 3.9 mmol/L',
      value: fmtPct(below),
      target: '< 4%',
      ok: below < 4,
      miss: 'above target',
    }),
    t({
      label: 'Time very low',
      detail: '< 3.0 mmol/L',
      value: fmtPct(m.time_very_low_pct),
      target: '< 1%',
      ok: (m.time_very_low_pct ?? 0) < 1,
      miss: 'above target',
    }),
    t({
      label: 'Time above range',
      detail: '> 10.0 mmol/L',
      value: fmtPct(above),
      target: '< 25%',
      ok: above < 25,
      miss: 'above target',
    }),
    t({
      label: 'Time very high',
      detail: '> 13.9 mmol/L',
      value: fmtPct(m.time_very_high_pct),
      target: '< 5%',
      ok: (m.time_very_high_pct ?? 0) < 5,
      miss: 'above target',
    }),
    t({ label: 'Mean glucose', value: `${fmtMmol(m.mean_mgdl)} mmol/L`, detail: `SD ${fmtMmol(m.sd_mgdl)}` }),
    t({
      label: 'GMI',
      detail: 'estimated HbA1c',
      value: `${m.gmi_pct?.toFixed(1)}%`,
      target: `< 7% · ${m.gmi_mmol_mol?.toFixed(0)} mmol/mol`,
      ok: (m.gmi_pct ?? 99) < 7,
      miss: 'above target',
    }),
    t({
      label: 'CV',
      detail: 'variability',
      value: fmtPct(m.cv_pct),
      target: '≤ 36%',
      ok: (m.cv_pct ?? 99) <= 36,
      miss: 'above target',
    }),
    t({
      label: 'GRI',
      detail: `low ${m.gri_hypo?.toFixed(1)} · high ${m.gri_hyper?.toFixed(1)}`,
      value: m.gri?.toFixed(0) ?? '–',
      target: 'lower is better',
    }),
    t({
      label: 'LBGI',
      detail: lbgiBand(m.lbgi ?? 0),
      value: m.lbgi?.toFixed(1) ?? '–',
      target: '< 2.5',
      ok: (m.lbgi ?? 99) < 2.5,
      miss: 'above target',
    }),
    t({
      label: 'HBGI',
      detail: hbgiBand(m.hbgi ?? 0),
      value: m.hbgi?.toFixed(1) ?? '–',
      target: '< 4.5',
      ok: (m.hbgi ?? 99) < 4.5,
      miss: 'above target',
    }),
    t({ label: 'Low episodes', detail: '< 3.9 mmol/L for ≥ 15 min', value: String(m.low_episodes ?? '–') }),
    t({ label: 'High episodes', detail: '> 13.9 mmol/L for ≥ 15 min', value: String(m.high_episodes ?? '–') }),
    t({
      label: 'Sensor coverage',
      detail: `${m.readings.toLocaleString()} readings`,
      value: fmtPct(m.coverage_pct, 0),
      target: '≥ 70%',
      ok: m.coverage_pct >= 70,
      miss: 'below target',
    }),
  ]
}

export function insulinTiles(days: InsulinDay[] | undefined): Tile[] {
  if (!days || days.length === 0) return []
  // Averages only over days whose Glooko daily row agrees with the detail rows.
  const consistent = days.filter((d) => d.total_u != null && d.consistent === true)
  const tdd = avg(consistent.map((d) => d.total_u!))
  const basal = avg(consistent.map((d) => d.basal_u!))
  const bolus = avg(consistent.map((d) => d.bolus_u!))
  const bolusDays = days.filter((d) => d.bolus_count > 0)
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'insulin', ...tile })
  return [
    t({ label: 'Total daily dose', value: `${fmt(tdd)} U`, detail: `average of ${consistent.length} days` }),
    t({
      label: 'Basal / bolus',
      value: `${fmt(basal)} / ${fmt(bolus)} U`,
      detail: `basal ${fmt(tdd && basal != null ? (100 * basal) / tdd : null, 0)}% of total`,
    }),
    t({
      label: 'Carbs',
      value: `${fmt(avg(bolusDays.map((d) => d.carbs_g)), 0)} g/day`,
      detail: 'entered with boluses',
    }),
    t({ label: 'Boluses', value: `${fmt(avg(bolusDays.map((d) => d.bolus_count)))} /day` }),
  ]
}

export function infusionTiles(h: InfusionHistory | undefined): Tile[] {
  if (!h) return []
  const s = h.stats
  const days = h.interval_days
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'infusion', ...tile })
  return [
    t({ label: 'Set changes', value: String(s.count), detail: 'in this window' }),
    t({ label: 'Average wear time', value: fmtDays(s.mean_days), detail: `median ${fmtDays(s.median_days)}` }),
    t({
      label: 'Shortest / longest',
      value: `${fmtDays(s.min_days)} / ${fmtDays(s.max_days)}`,
      detail: `configured: every ${days} days`,
    }),
    t({
      label: 'Late changes',
      value: s.intervals ? `${s.late} of ${s.intervals}` : '–',
      detail: `worn more than ${days} days + 1 h`,
      target: 'none late',
      ok: s.intervals ? s.late === 0 : undefined,
      miss: 'some late',
    }),
  ]
}
