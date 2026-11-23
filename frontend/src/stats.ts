// All statistic tiles of the dashboard, built from the API data and tagged by type so the
// filter buttons can show or hide them. One grid, one tile format.
//
// For comparing two periods each tile also carries its primary number (`num`), how a
// difference is written (`diffUnit`, `digits`) and, where there is one, which direction is
// better. Tiles are matched between periods by label.

import type { InfusionHistory, InsulinDay, Metrics } from './api'
import { fmtDays } from './infusion'
import type { Section } from './sections'
import { fmtMmol, fmtPct, toMmol } from './units'

export interface Tile {
  type: Section
  label: string
  value: string
  detail?: string
  target?: string
  /** true = meets target, false = misses it, undefined = no target */
  ok?: boolean
  miss?: string
  /** Primary number for the A−B difference (null/undefined = not comparable). */
  num?: number | null
  /** Suffix for the difference, e.g. ' pp' (percentage points), ' mmol/L', ' U'. */
  diffUnit?: string
  digits?: number
  better?: 'higher' | 'lower'
}

const sum = (...values: (number | undefined)[]) => values.reduce<number>((a, v) => a + (v ?? 0), 0)
const avg = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null)
const fmt = (v: number | null | undefined, digits = 1) => (v == null ? '–' : v.toFixed(digits))

/** Kovatchev risk bands (see metricInfo.ts). */
const lbgiBand = (v: number) =>
  v < 1.1 ? 'minimal risk' : v < 2.5 ? 'low risk' : v <= 5 ? 'moderate risk' : 'high risk'
const hbgiBand = (v: number) => (v < 4.5 ? 'low risk' : v <= 9 ? 'moderate risk' : 'high risk')

const pct = { diffUnit: ' pp', digits: 1 } as const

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
      num: m.time_in_range_pct,
      ...pct,
      better: 'higher',
    }),
    t({
      label: 'Time in tight range',
      detail: '3.9–7.8 mmol/L',
      value: fmtPct(m.time_in_tight_range_pct),
      target: '> 50%',
      ok: (m.time_in_tight_range_pct ?? 0) > 50,
      miss: 'below target',
      num: m.time_in_tight_range_pct,
      ...pct,
      better: 'higher',
    }),
    t({
      label: 'Time below range',
      detail: '< 3.9 mmol/L',
      value: fmtPct(below),
      target: '< 4%',
      ok: below < 4,
      miss: 'above target',
      num: below,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'Time very low',
      detail: '< 3.0 mmol/L',
      value: fmtPct(m.time_very_low_pct),
      target: '< 1%',
      ok: (m.time_very_low_pct ?? 0) < 1,
      miss: 'above target',
      num: m.time_very_low_pct,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'Time above range',
      detail: '> 10.0 mmol/L',
      value: fmtPct(above),
      target: '< 25%',
      ok: above < 25,
      miss: 'above target',
      num: above,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'Time very high',
      detail: '> 13.9 mmol/L',
      value: fmtPct(m.time_very_high_pct),
      target: '< 5%',
      ok: (m.time_very_high_pct ?? 0) < 5,
      miss: 'above target',
      num: m.time_very_high_pct,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'Mean glucose',
      value: `${fmtMmol(m.mean_mgdl)} mmol/L`,
      detail: `SD ${fmtMmol(m.sd_mgdl)}`,
      num: m.mean_mgdl == null ? null : toMmol(m.mean_mgdl),
      diffUnit: ' mmol/L',
      digits: 1,
    }),
    t({
      label: 'GMI',
      detail: 'estimated HbA1c',
      value: `${m.gmi_pct?.toFixed(1)}%`,
      target: `< 7% · ${m.gmi_mmol_mol?.toFixed(0)} mmol/mol`,
      ok: (m.gmi_pct ?? 99) < 7,
      miss: 'above target',
      num: m.gmi_pct,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'CV',
      detail: 'variability',
      value: fmtPct(m.cv_pct),
      target: '≤ 36%',
      ok: (m.cv_pct ?? 99) <= 36,
      miss: 'above target',
      num: m.cv_pct,
      ...pct,
      better: 'lower',
    }),
    t({
      label: 'GRI',
      detail: `low ${m.gri_hypo?.toFixed(1)} · high ${m.gri_hyper?.toFixed(1)}`,
      value: m.gri?.toFixed(0) ?? '–',
      target: 'lower is better',
      num: m.gri,
      diffUnit: '',
      digits: 1,
      better: 'lower',
    }),
    t({
      label: 'LBGI',
      detail: lbgiBand(m.lbgi ?? 0),
      value: m.lbgi?.toFixed(1) ?? '–',
      target: '< 2.5',
      ok: (m.lbgi ?? 99) < 2.5,
      miss: 'above target',
      num: m.lbgi,
      diffUnit: '',
      digits: 1,
      better: 'lower',
    }),
    t({
      label: 'HBGI',
      detail: hbgiBand(m.hbgi ?? 0),
      value: m.hbgi?.toFixed(1) ?? '–',
      target: '< 4.5',
      ok: (m.hbgi ?? 99) < 4.5,
      miss: 'above target',
      num: m.hbgi,
      diffUnit: '',
      digits: 1,
      better: 'lower',
    }),
    t({
      label: 'Low episodes',
      detail: '< 3.9 mmol/L for ≥ 15 min',
      value: String(m.low_episodes ?? '–'),
      num: m.low_episodes,
      diffUnit: '',
      digits: 0,
      better: 'lower',
    }),
    t({
      label: 'High episodes',
      detail: '> 13.9 mmol/L for ≥ 15 min',
      value: String(m.high_episodes ?? '–'),
      num: m.high_episodes,
      diffUnit: '',
      digits: 0,
      better: 'lower',
    }),
    t({
      label: 'Sensor coverage',
      detail: `${m.readings.toLocaleString()} readings`,
      value: fmtPct(m.coverage_pct, 0),
      target: '≥ 70%',
      ok: m.coverage_pct >= 70,
      miss: 'below target',
      num: m.coverage_pct,
      diffUnit: ' pp',
      digits: 0,
      better: 'higher',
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
  const basalShare = tdd && basal != null ? (100 * basal) / tdd : null
  const bolusDays = days.filter((d) => d.bolus_count > 0)
  const carbs = avg(bolusDays.map((d) => d.carbs_g))
  const boluses = avg(bolusDays.map((d) => d.bolus_count))
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'insulin', ...tile })
  return [
    t({
      label: 'Total daily dose',
      value: `${fmt(tdd)} U`,
      detail: `average of ${consistent.length} days`,
      num: tdd,
      diffUnit: ' U',
      digits: 1,
    }),
    t({
      label: 'Basal / bolus',
      value: `${fmt(basal)} / ${fmt(bolus)} U`,
      detail: `basal ${fmt(basalShare, 0)}% of total`,
      num: basalShare,
      diffUnit: ' pp basal share',
      digits: 0,
    }),
    t({
      label: 'Carbs',
      value: `${fmt(carbs, 0)} g/day`,
      detail: 'entered with boluses',
      num: carbs,
      diffUnit: ' g/day',
      digits: 0,
    }),
    t({ label: 'Boluses', value: `${fmt(boluses)} /day`, num: boluses, diffUnit: ' /day', digits: 1 }),
    ...sensitivityTiles(consistent, tdd, basal),
  ]
}

/**
 * Indicators of insulin need, as a stand-in for insulin sensitivity. A measured ISF needs
 * clean correction boluses, which a closed loop (CamAPS) makes rare and confounds by
 * adjusting basal. Neutral in compare mode: a change is information, not good or bad.
 */
function sensitivityTiles(consistent: InsulinDay[], tdd: number | null, basal: number | null): Tile[] {
  const withCarbs = consistent.filter((d) => d.carbs_g > 0)
  const insulinSum = withCarbs.reduce((a, d) => a + d.total_u!, 0)
  const carbSum = withCarbs.reduce((a, d) => a + d.carbs_g, 0)
  const perTenGrams = carbSum > 0 ? (10 * insulinSum) / carbSum : null
  const isf = tdd ? 100 / tdd : null
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'insulin', ...tile })
  return [
    t({
      label: 'Insulin per 10 g carbs',
      value: perTenGrams == null ? '–' : `${perTenGrams.toFixed(2)} U`,
      detail: `whole day, ${withCarbs.length} days`,
      num: perTenGrams,
      diffUnit: ' U',
      digits: 2,
    }),
    t({
      label: 'Estimated ISF',
      value: isf == null ? '–' : `${isf.toFixed(1)} mmol/L/U`,
      detail: '100 ÷ total daily dose (estimate)',
      num: isf,
      diffUnit: ' mmol/L/U',
      digits: 1,
    }),
    t({
      label: 'Basal per day',
      value: `${fmt(basal)} U`,
      detail: 'delivered by CamAPS',
      num: basal,
      diffUnit: ' U',
      digits: 1,
    }),
  ]
}

export function infusionTiles(h: InfusionHistory | undefined): Tile[] {
  if (!h) return []
  const s = h.stats
  const days = h.interval_days
  const t = (tile: Omit<Tile, 'type'>): Tile => ({ type: 'infusion', ...tile })
  return [
    t({
      label: 'Set changes',
      value: String(s.count),
      detail: 'in this window',
      num: s.count,
      diffUnit: '',
      digits: 0,
    }),
    t({
      label: 'Average wear time',
      value: fmtDays(s.mean_days),
      detail: `median ${fmtDays(s.median_days)}`,
      num: s.mean_days,
      diffUnit: ' d',
      digits: 1,
    }),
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
      num: s.intervals ? s.late : null,
      diffUnit: '',
      digits: 0,
      better: 'lower',
    }),
  ]
}

export interface Diff {
  text: string
  /** 'better' / 'worse' when the tile has a better direction and the change is visible. */
  verdict?: 'better' | 'worse'
}

/** A−B difference for a tile pair, or null when either side has no number. */
export function diff(a: Tile, b: Tile | undefined): Diff | null {
  if (!b || a.num == null || b.num == null) return null
  const digits = a.digits ?? 1
  const d = a.num - b.num
  const rounded = Number(d.toFixed(digits))
  if (rounded === 0) return { text: 'no change' }
  const text = `${rounded > 0 ? '+' : '−'}${Math.abs(rounded).toFixed(digits)}${a.diffUnit ?? ''}`
  if (!a.better) return { text }
  const improved = a.better === 'higher' ? rounded > 0 : rounded < 0
  return { text, verdict: improved ? 'better' : 'worse' }
}
