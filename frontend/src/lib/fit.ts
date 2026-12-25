// "Fit" song layout: pick the column count and text size that show the whole song at once,
// with the text as large as possible. All sizes are measured once at a reference font size;
// everything in the fit layout is sized in em, so it scales with the font.

export interface FitBlock {
  width: number
  height: number
}

export interface FitInput {
  /** Song sections, in order, at the reference font size. */
  blocks: FitBlock[]
  /** Height of a title block and footer that scale with the text, at the reference font size.
   *  Pass 0 for parts that keep a fixed size, and leave them out of `height` instead. */
  header: number
  footer: number
  /** Gap between columns at the reference font size. */
  gap: number
  /** Space available for the song, in px. */
  width: number
  height: number
  maxColumns?: number
  minScale?: number
  maxScale?: number
}

export interface FitPlan {
  /** Multiply the reference font size by this. */
  scale: number
  /** Section indexes in each column. */
  groups: number[][]
  /** Height of the tallest column at the reference font size. */
  columnHeight: number
}

/** Fill columns in order, starting a new one when the next section would pass `cap`. */
export function packColumns(heights: number[], cap: number): number[][] {
  const groups: number[][] = []
  let current: number[] = []
  let used = 0
  heights.forEach((h, i) => {
    if (current.length && used + h > cap + 1e-6) {
      groups.push(current)
      current = []
      used = 0
    }
    current.push(i)
    used += h
  })
  if (current.length) groups.push(current)
  return groups
}

/** The shortest tallest-column height that splits the sections, in order, into at most `columns` columns. */
export function minColumnHeight(heights: number[], columns: number): number {
  if (!heights.length) return 0
  const sums = new Set<number>()
  for (let i = 0; i < heights.length; i++) {
    let s = 0
    for (let j = i; j < heights.length; j++) {
      s += heights[j]
      sums.add(s)
    }
  }
  const tallest = Math.max(...heights)
  const candidates = [...sums].filter((s) => s >= tallest).sort((a, b) => a - b)
  // Packing in order is optimal for a given height, so the first height that needs few enough columns wins.
  let lo = 0
  let hi = candidates.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (packColumns(heights, candidates[mid]).length <= columns) hi = mid
    else lo = mid + 1
  }
  return candidates[lo]
}

function groupsWidth(blocks: FitBlock[], groups: number[][], gap: number): number {
  const widths = groups.map((g) => Math.max(0, ...g.map((i) => blocks[i].width)))
  return widths.reduce((a, b) => a + b, 0) + gap * Math.max(0, groups.length - 1)
}

/** The largest scale at which the song fits, over every column count. Ties go to fewer columns. */
export function planFit(input: FitInput): FitPlan {
  const { blocks, header, footer, gap, width, height } = input
  const maxColumns = Math.max(1, input.maxColumns ?? 6)
  const minScale = input.minScale ?? 0.3
  const maxScale = input.maxScale ?? 3
  const heights = blocks.map((b) => b.height)

  let best: FitPlan | null = null
  const tried = new Set<string>()
  for (let c = 1; c <= Math.min(maxColumns, Math.max(1, blocks.length)); c++) {
    const columnHeight = minColumnHeight(heights, c)
    const groups = packColumns(heights, columnHeight)
    const sig = groups.map((g) => g.length).join(',')
    if (tried.has(sig)) continue
    tried.add(sig)
    const w = groupsWidth(blocks, groups, gap)
    const h = header + columnHeight + footer
    const scale = Math.min(w > 0 ? width / w : maxScale, h > 0 ? height / h : maxScale, maxScale)
    if (!best || scale > best.scale * 1.005) best = { scale, groups, columnHeight }
  }
  best ??= { scale: 1, groups: [], columnHeight: 0 }
  best.scale = Math.max(minScale, best.scale)
  return best
}
