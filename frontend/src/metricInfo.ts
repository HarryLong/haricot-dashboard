// Plain-language explanations for the (i) icons. Keyed by the tile/card label.
// `scale` rows render as a small two-column table (range → meaning).

export interface Info {
  text: string[]
  scale?: [string, string][]
}

export const METRIC_INFO: Record<string, Info> = {
  'Time in range': {
    text: [
      'Share of time with glucose between 3.9 and 10.0 mmol/L.',
      'International consensus target: more than 70% (about 17 h a day). Each extra 5% is considered clinically meaningful.',
    ],
  },
  'Time in tight range': {
    text: [
      'Share of time between 3.9 and 7.8 mmol/L, closer to the range of people without diabetes.',
      'Newer, still emerging target: more than 50%.',
    ],
  },
  'Time below range': {
    text: [
      'Share of time below 3.9 mmol/L, including the very low readings.',
      'Target: less than 4% (about 1 hour a day).',
    ],
  },
  'Time very low': {
    text: [
      'Share of time below 3.0 mmol/L: clinically significant hypoglycaemia.',
      'Target: less than 1% (about 15 minutes a day).',
    ],
  },
  'Time above range': {
    text: [
      'Share of time above 10.0 mmol/L, including the very high readings.',
      'Target: less than 25% (about 6 hours a day).',
    ],
  },
  'Time very high': {
    text: ['Share of time above 13.9 mmol/L.', 'Target: less than 5% (about 1 h 12 min a day).'],
  },
  'Mean glucose': {
    text: [
      'Average glucose over the window (each reading weighted by the time it covers).',
      'SD (standard deviation) is how far readings typically spread around that average.',
    ],
  },
  GMI: {
    text: [
      'Glucose Management Indicator: an estimate of your lab HbA1c calculated from mean glucose (GMI % = 3.31 + 0.02392 × mean in mg/dL).',
      'It can differ from a measured HbA1c by 0.5% or more, and needs at least 14 days of data to be meaningful. Target: below 7% (53 mmol/mol).',
    ],
  },
  CV: {
    text: [
      'Coefficient of variation: SD divided by the mean. Measures how much glucose swings, independent of the average level.',
      '36% or less counts as stable; higher variability goes with more hypoglycaemia risk.',
    ],
  },
  GRI: {
    text: [
      'Glycemia Risk Index: one number from 0 to 100 combining time too low and too high. Lows weigh more: very low ×3, low ×2.4, very high ×1.6, high ×0.8.',
      'The small numbers split it into a low part and a high part, showing where the risk comes from. Useful for comparing periods.',
    ],
    scale: [
      ['0–20', 'Zone A (best)'],
      ['20–40', 'Zone B'],
      ['40–60', 'Zone C'],
      ['60–80', 'Zone D'],
      ['80–100', 'Zone E (worst)'],
    ],
  },
  LBGI: {
    text: [
      'Low Blood Glucose Index (Kovatchev). Each reading is mapped onto a risk scale that treats lows and highs fairly (3 mmol/L is about as risky as 20) and grows sharply toward the extremes; LBGI is the average risk on the low side.',
      'Unlike time below range, it also reflects how far below you went: a few readings at 2.5 count much more than many at 3.7. It is a known predictor of severe hypos.',
    ],
    scale: [
      ['< 1.1', 'minimal risk'],
      ['1.1–2.5', 'low risk'],
      ['2.5–5', 'moderate risk'],
      ['> 5', 'high risk'],
    ],
  },
  HBGI: {
    text: [
      'High Blood Glucose Index (Kovatchev): the same risk scale as LBGI, averaged on the high side. It reflects both how often and how far glucose goes high.',
    ],
    scale: [
      ['< 4.5', 'low risk'],
      ['4.5–9', 'moderate risk'],
      ['> 9', 'high risk'],
    ],
  },
  'Low episodes': {
    text: [
      'Number of separate periods below 3.9 mmol/L lasting at least 15 minutes.',
      'An episode ends when glucose is back above 3.9 or readings stop for more than 15 minutes.',
    ],
  },
  'High episodes': {
    text: [
      'Number of separate periods above 13.9 mmol/L lasting at least 15 minutes.',
      'An episode ends when glucose is back at or below 13.9 or readings stop for more than 15 minutes.',
    ],
  },
  'Sensor coverage': {
    text: [
      'Share of the window covered by sensor readings.',
      'The statistics are considered reliable from 70% coverage (consensus), ideally over 14 days or more.',
    ],
  },
  'Time in ranges': {
    text: [
      'Time spent in each of the five consensus glucose ranges, with the equivalent time per day.',
      'Targets: in range > 70%, low < 4%, very low < 1%, high < 25%, very high < 5%.',
    ],
  },
  'Daily pattern (AGP)': {
    text: [
      'Ambulatory Glucose Profile: all days in the window folded onto one 24-hour day, in 15-minute slots.',
      'The line is the median (half of readings above, half below). The dark band holds the middle 50% of readings (25th–75th percentile), the light band 90% (5th–95th). Wide bands mean the same time of day varies a lot between days.',
    ],
  },
  'Total daily dose': {
    text: [
      'Total insulin per day (basal + bolus) from Glooko, averaged over the days whose totals agree with the individual boluses and basal segments.',
    ],
  },
  'Basal / bolus': {
    text: [
      'Average daily basal (background insulin delivered by the pump) and bolus (meal and correction doses), and the basal share of the total.',
      'Many pump users are somewhere around 40–60% basal; a share far outside that can be worth discussing with your care team.',
    ],
  },
  Carbs: {
    text: [
      'Average grams of carbohydrate per day, as entered on the pump with boluses. Carbs eaten without an entry are not included.',
    ],
  },
  'Insulin per 10 g carbs': {
    text: [
      'Total daily insulin (basal + bolus) divided by the carbs entered that day, times 10, over the window. It includes what CamAPS adjusted automatically.',
      'A proxy for insulin sensitivity: if it goes down, you needed less insulin for the same food (more sensitive, e.g. after more exercise); if it goes up, you needed more (e.g. illness, stress, less activity). Days without entered carbs or with inconsistent Glooko totals are left out.',
    ],
  },
  'Estimated ISF': {
    text: [
      'Insulin sensitivity factor estimated with the "100 rule": 100 ÷ total daily dose, in mmol/L per unit. This is the textbook rule of thumb used to choose a starting ISF; it is calculated from your daily dose, not measured.',
      'Measuring ISF needs correction boluses without food or other insulin for hours; with CamAPS these are rare (one usable case in three months) and CamAPS reduces basal afterwards, which distorts the result. Use the trend, not the exact number, and discuss setting changes with your care team.',
    ],
  },
  'Basal per day': {
    text: [
      'Average basal insulin CamAPS actually delivered per day (from the Glooko daily totals).',
      "CamAPS raises or lowers basal in response to your glucose, so less basal at similar glucose levels suggests higher insulin sensitivity, and more basal lower sensitivity.",
    ],
  },
  'Set changes': {
    text: ['Number of infusion set changes recorded in the selected window.'],
  },
  'Average wear time': {
    text: [
      'Average time between consecutive set changes (how long each set was worn), with the median below.',
      'The first change in the window is compared with the last change before it, if there is one.',
    ],
  },
  'Shortest / longest': {
    text: ['Shortest and longest time a set was worn in this window.'],
  },
  'Late changes': {
    text: [
      'Sets worn longer than the configured interval plus 1 hour. Change the interval in Settings (gear icon, top right).',
    ],
  },
  Boluses: {
    text: ['Average number of boluses per day (meal and correction), counting entries with insulin.'],
  },
}
