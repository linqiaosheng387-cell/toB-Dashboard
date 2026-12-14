import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { Alert, Card, DatePicker, Select, Skeleton, Space, Tag, Typography } from 'antd'
import dayjs, { type Dayjs } from 'dayjs'
import { overviewDataSource, setDashboardCompany } from './service'
import type {
  DailyTrend,
  DashboardCompany,
  MonthlyOverviewMetrics,
  OrderComposition,
  OverviewMonth,
  OverviewSnapshot,
} from './types'
import { AnimatedNumber } from '../../animations'
import { ArrowDownOutlined, ArrowUpOutlined } from '../../icons'
import { usePermission } from '../admin/PermissionContext'
import { PERMISSION_KEYS } from '../admin/permissionCatalog'
import { useAuth } from '../auth/AuthContext'
import { useI18n } from '../../i18n/LanguageContext'
import './overview.css'

const { Title, Text } = Typography
const chartColors = ['#1f3a56', '#e5a63b', '#d96876']
/** Order composition labels in fixed segment order: approved, pending, violation. */
const COMPOSITION_LABEL_KEYS = ['overview.approvedOrders', 'overview.pendingOrders', 'overview.violationOrders']

function money(value: number) {
  return `₦ ${value.toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/** Localized month heading: Chinese uses explicit year/month, English uses month name + year. */
function formatMonthTitle(month: OverviewMonth, language: string) {
  return dayjs(`${month}-01`).format(language === 'zh' ? 'YYYY年M月' : 'MMMM YYYY')
}

/** Split the month into Monday-Sunday bands and center a label on each band. */
function buildWeekBands(
  month: OverviewMonth,
  daysInMonth: number,
  xForDay: (day: number) => number
) {
  const start = dayjs(`${month}-01`)
  const bands: { week: number; labelX: number }[] = []
  let days: number[] = []
  let week = 1
  for (let day = 1; day <= daysInMonth; day += 1) {
    days.push(day)
    const current = start.date(day)
    // dayjs day(): 0 = Sunday. Close the band on Sunday or on the last day.
    if (current.day() === 0 || day === daysInMonth) {
      const labelX = days.reduce((sum, d) => sum + xForDay(d), 0) / days.length
      bands.push({ week, labelX })
      days = []
      week += 1
    }
  }
  return bands
}

/**
 * Build a smooth cubic-Bezier path (Catmull-Rom style) that still passes through
 * every data point; turns are rounded instead of sharp corners. Each broken
 * segment is smoothed independently.
 */
function smoothLine(coords: { x: number; y: number }[]): string {
  if (coords.length === 0) return ''
  const head = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`
  if (coords.length === 1) return head
  let d = head
  // Tension: smaller keeps the line closer to straight segments.
  const tension = 0.16
  for (let i = 0; i < coords.length - 1; i += 1) {
    const p0 = coords[i - 1] ?? coords[i]
    const p1 = coords[i]
    const p2 = coords[i + 1]
    const p3 = coords[i + 2] ?? p2
    const c1x = p1.x + (p2.x - p0.x) * tension
    const c1y = p1.y + (p2.y - p0.y) * tension
    const c2x = p2.x - (p3.x - p1.x) * tension
    const c2y = p2.y - (p3.y - p1.y) * tension
    d += ` C ${c1x.toFixed(1)} ${c1y.toFixed(1)} ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
  }
  return d
}

/** Smallest font size (px) the auto-fit text is allowed to shrink to. */
const MIN_FIT_FONT_SIZE = 9

/**
 * Shrink the element's font size just enough for its full text to fit its
 * card width. The stylesheet font stays the base size; when the natural text
 * overflows, it is scaled by the width ratio. Re-runs on container resize and
 * on any text change (e.g. the count-up animation), so long amounts always
 * stay fully visible without changing layout or structure.
 */
function useFitText() {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const fit = () => {
      el.style.fontSize = '' // reset to the stylesheet base before measuring
      const base = parseFloat(getComputedStyle(el).fontSize)
      if (el.scrollWidth > el.clientWidth) {
        const sized = base * (el.clientWidth / el.scrollWidth)
        el.style.fontSize = `${Math.max(MIN_FIT_FONT_SIZE, sized)}px`
      }
    }
    fit()
    const resizeObserver = new ResizeObserver(fit)
    resizeObserver.observe(el)
    const mutationObserver = new MutationObserver(fit)
    mutationObserver.observe(el, { childList: true, characterData: true, subtree: true })
    return () => {
      resizeObserver.disconnect()
      mutationObserver.disconnect()
    }
  }, [])
  return ref
}

/**
 * Build the period-over-period props for a metric card.
 * - undefined (data still loading): no foot row at all.
 * - null (previous value is zero): show a "-" placeholder.
 * - number: signed percentage with the matching trend direction.
 */
function momProps(mom: number | null | undefined): { change?: string; down?: boolean } {
  if (mom === undefined) return {}
  if (mom === null) return { change: '-' }
  return { change: mom > 0 ? `+${mom}%` : `${mom}%`, down: mom < 0 }
}

function MetricCard({ title, value, numeric, valueFormat, unit = '', accent = false, change, down = false, realtime = false }: {
  title: string; value?: string; numeric?: number; valueFormat?: (n: number) => string
  unit?: string; accent?: boolean; change?: string; down?: boolean; realtime?: boolean
}) {
  const { t } = useI18n()
  const valueRef = useFitText()
  return <Card className={`kpi-card overview-metric-card${accent ? ' highlight' : ''}`}>
    <div className="kpi-title">
      <Text>{title}</Text>
      {realtime && <Tag className="kpi-realtime-tag">{t('common.realtime')}</Tag>}
    </div>
    <div className="kpi-value" ref={valueRef}>{numeric !== undefined ? <AnimatedNumber value={numeric} format={valueFormat} /> : value}<span>{unit}</span></div>
    {change !== undefined && (
      <div className="kpi-foot">
        <span className={down ? 'trend down' : 'trend'}>{down ? <ArrowDownOutlined /> : <ArrowUpOutlined />} {change}</span>
        <Text type="secondary">{t('common.comparison')}</Text>
      </div>
    )}
  </Card>
}

function WeeklySpendChart({ month, trend, loading }: { month: OverviewMonth; trend: DailyTrend | null; loading: boolean }) {
  const { t, language } = useI18n()
  const monthLabel = formatMonthTitle(month, language)
  const [hoveredDay, setHoveredDay] = useState<number | null>(null)
  const lineRef = useRef<SVGPathElement>(null)
  const [lineLen, setLineLen] = useState(0)
  const daysInMonth = dayjs(`${month}-01`).daysInMonth()

  useLayoutEffect(() => {
    if (!loading && lineRef.current) setLineLen(lineRef.current.getTotalLength())
  }, [loading, trend])

  const xForDay = (day: number) => ((day - 1) / (daysInMonth - 1)) * 700
  const dayTitle = (day: number) =>
    dayjs(`${month}-01`).date(day).format(language === 'zh' ? 'M月D日' : 'MMM D')

  const { lineSegments, areaSegments, amountByDay, maxAmount } = useMemo(() => {
    const amountByDay = new Map<number, number>()
    trend?.items.forEach((point) => amountByDay.set(dayjs(point.date).date(), point.amount))
    const maxAmount = Math.max(...(trend?.items.map((point) => point.amount) ?? [0]), 1)
    const yFor = (value: number) => 22 + (1 - value / maxAmount) * (78 - 22)

    const lineSegments: string[] = []
    const areaSegments: string[] = []
    let coords: { x: number; y: number }[] = []
    const flush = () => {
      if (coords.length === 0) return
      const line = smoothLine(coords)
      lineSegments.push(line)
      areaSegments.push(
        `${line} L ${coords[coords.length - 1].x.toFixed(1)} 90 L ${coords[0].x.toFixed(1)} 90 Z`
      )
      coords = []
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      const amount = amountByDay.get(day)
      if (amount === undefined) flush()
      else coords.push({ x: xForDay(day), y: yFor(amount) })
    }
    flush()
    return { lineSegments, areaSegments, amountByDay, maxAmount }
  }, [trend, daysInMonth])

  const total = trend?.items.reduce((sum, point) => sum + point.amount, 0) ?? 0
  const bands = buildWeekBands(month, daysInMonth, xForDay)
  const hovered = hoveredDay === null ? null : amountByDay.get(hoveredDay)

  return <Card className="overview-spend-card">
    <div className="overview-spend-summary">
      <Text type="secondary">{t('overview.spendTrend', { month: monthLabel })}</Text>
      <Title level={5}>{loading ? '—' : <AnimatedNumber value={total} format={money} />}</Title>
      <Text type="secondary">{t('overview.weeklySpendHint', { month: monthLabel })}</Text>
    </div>
    <div className="weekly-chart-wrap">
      {hovered !== undefined && hovered !== null && hoveredDay !== null && (
        <div className="weekly-chart-tooltip">
          <strong>{dayTitle(hoveredDay)}</strong>
          <span>{money(hovered)}</span>
        </div>
      )}
      {loading ? <Skeleton active paragraph={false} /> : <svg viewBox="0 0 700 124" className="weekly-chart" role="img" aria-label={`${monthLabel} ${t('overview.weeklySpendHint', { month: '' })}`}>
        <defs><linearGradient id="weekly-spend-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#2f76b2" stopOpacity=".16" /><stop offset="1" stopColor="#2f76b2" stopOpacity="0" /></linearGradient></defs>
        {areaSegments.map((d, index) => (
          <path key={`area-${index}`} d={d} className="weekly-area draw-area" fill="url(#weekly-spend-fill)" />
        ))}
        {lineSegments.map((d, index) => (
          <path
            key={`line-${index}`}
            ref={index === 0 ? lineRef : undefined}
            d={d}
            className="weekly-line draw-line"
            style={{ '--path-len': lineLen } as CSSProperties}
          />
        ))}
        {[...amountByDay.entries()].map(([day, amount]) => (
          <g key={day} className="weekly-point" onMouseEnter={() => setHoveredDay(day)} onMouseLeave={() => setHoveredDay(null)} onFocus={() => setHoveredDay(day)} onBlur={() => setHoveredDay(null)} tabIndex={0} role="button" aria-label={`${dayTitle(day)}, ${money(amount)}`}>
            <title>{`${dayTitle(day)}: ${money(amount)}`}</title>
            <circle cx={xForDay(day)} cy={22 + (1 - amount / maxAmount) * (78 - 22)} r="12" className="weekly-hit-target" />
            {hoveredDay === day && <circle cx={xForDay(day)} cy={22 + (1 - amount / maxAmount) * (78 - 22)} r="4" className="weekly-dot" />}
          </g>
        ))}
        {bands.map((band) => (
          <text key={band.week} x={band.labelX} y="119" textAnchor="middle" className="weekly-axis-label">{t('overview.weekN', { n: band.week })}</text>
        ))}
      </svg>}
    </div>
  </Card>
}

function OrdersConsumptionChart({ month, trend, loading }: { month: OverviewMonth; trend: DailyTrend | null; loading: boolean }) {
  const { t, language } = useI18n()
  const aovRef = useRef<SVGPathElement>(null)
  const [aovLen, setAovLen] = useState(0)
  const [hoveredDay, setHoveredDay] = useState<number | null>(null)
  const daysInMonth = dayjs(`${month}-01`).daysInMonth()
  const xForDay = (day: number) => 24 + ((day - 1) / (daysInMonth - 1)) * (742 - 24)

  // Shared plot band; bars and the AOV line use the same vertical range.
  const PLOT_TOP = 28
  const PLOT_BOTTOM = 148
  const SLOT = (742 - 24) / (daysInMonth - 1)
  const BAR_W = Math.round(SLOT * 0.55)
  const dayTitle = (day: number) =>
    dayjs(`${month}-01`).date(day).format(language === 'zh' ? 'M月D日' : 'MMM D')

  const model = useMemo(() => {
    const byDay = new Map<number, { amount: number; orderCount: number }>()
    trend?.items.forEach((point) => byDay.set(dayjs(point.date).date(), point))
    const active: { day: number; count: number; aov: number }[] = []
    for (let day = 1; day <= daysInMonth; day += 1) {
      const point = byDay.get(day)
      if (point) active.push({ day, count: point.orderCount, aov: point.amount / point.orderCount })
    }
    const maxCount = Math.max(...active.map((p) => p.count), 1)
    const aovValues = active.map((p) => p.aov)
    const aovMin = aovValues.length ? Math.min(...aovValues) : 0
    const aovMax = aovValues.length ? Math.max(...aovValues) : 1
    const yCount = (value: number) => PLOT_TOP + (1 - value / maxCount) * (PLOT_BOTTOM - PLOT_TOP)
    const yAov = (value: number) =>
      PLOT_TOP + (1 - (value - aovMin) / Math.max(aovMax - aovMin, 1)) * (PLOT_BOTTOM - PLOT_TOP)

    // Rounded bars only for days that have orders.
    const bars = active.map((p) => {
      const y = yCount(p.count)
      return { key: p.day, x: xForDay(p.day) - BAR_W / 2, y, height: PLOT_BOTTOM - y }
    })

    // Smooth AOV curve, broken into independent segments on missing days.
    const aovSegments: string[] = []
    const aovByDay = new Map(active.map((p) => [p.day, p.aov]))
    const activeDays = new Set(active.map((p) => p.day))
    let coords: { x: number; y: number }[] = []
    const flush = () => {
      if (coords.length === 0) return
      aovSegments.push(smoothLine(coords))
      coords = []
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      if (!activeDays.has(day)) flush()
      else coords.push({ x: xForDay(day), y: yAov(aovByDay.get(day) as number) })
    }
    flush()

    return { bars, aovSegments, active, maxCount, aovMin, aovMax }
    // xForDay/PLOT_*/BAR_W are derived from the same inputs; only re-run on data/month change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trend, daysInMonth])

  useLayoutEffect(() => {
    if (!loading && aovRef.current) setAovLen(aovRef.current.getTotalLength())
  }, [loading, trend])

  // Coordinate helpers at component level so the tooltip and highlight can use them.
  const yCount = (value: number) =>
    PLOT_TOP + (1 - value / model.maxCount) * (PLOT_BOTTOM - PLOT_TOP)
  const yAov = (value: number) =>
    PLOT_TOP +
    (1 - (value - model.aovMin) / Math.max(model.aovMax - model.aovMin, 1)) *
      (PLOT_BOTTOM - PLOT_TOP)
  const hovered =
    hoveredDay === null ? null : model.active.find((point) => point.day === hoveredDay) ?? null

  const bands = buildWeekBands(month, daysInMonth, xForDay)
  const gridYs = [28, 68, 108, 148]
  const fmtK = (value: number) => `${Math.round(value / 1000)}k`

  return <Card className="chart-card overview-orders-chart">
    <div className="section-head"><div><Title level={5}>{t('overview.ordersConsumption')}</Title><Text type="secondary">{t('overview.ordersConsumptionHint')}</Text></div><Space><span className="combo-bar-legend" />{t('overview.countLegend')}<span className="combo-aov-legend" />{t('overview.aovLegend')}</Space></div>
    {loading ? <Skeleton active paragraph={false} /> : (
      <div className="combo-chart-area">
        {hovered && (
          <div
            className="combo-tooltip"
            role="status"
            style={{ left: `${((xForDay(hovered.day) / 760) * 100).toFixed(1)}%` }}
          >
            <strong>{dayTitle(hovered.day)}</strong>
            <div className="combo-tooltip-row combo-tooltip-aov">
              <span className="combo-tooltip-label">{t('overview.aovLegend')}</span>
              <b>{money(hovered.aov)}</b>
            </div>
            <div className="combo-tooltip-row">
              <span className="combo-tooltip-label">{t('overview.countLegend')}</span>
              <b>{hovered.count}{language === 'zh' ? ' 笔' : ''}</b>
            </div>
          </div>
        )}
        <svg viewBox="0 0 760 180" className="chart-svg" role="img" aria-label={t('overview.ordersConsumption')}>
          {gridYs.map((y) => <line key={y} x1="24" y1={y} x2="742" y2={y} className="grid-line" />)}
          {model.bars.map((bar) => (
            <rect
              key={bar.key}
              className={`combo-bar${hoveredDay === bar.key ? ' active' : ''}`}
              x={bar.x.toFixed(1)}
              y={bar.y.toFixed(1)}
              width={BAR_W}
              height={bar.height.toFixed(1)}
              rx="3"
            />
          ))}
          {model.aovSegments.map((d, index) => (
            <path
              key={`aov-${index}`}
              ref={index === 0 ? aovRef : undefined}
              d={d}
              className="combo-aov draw-line"
              style={index === 0 ? ({ '--path-len': aovLen } as CSSProperties) : undefined}
            />
          ))}
          {hovered && (
            <circle
              className="combo-hover-dot"
              cx={xForDay(hovered.day)}
              cy={yAov(hovered.aov)}
              r="4"
            />
          )}
          {gridYs.map((y) => {
            const value = Math.round((model.maxCount * (PLOT_BOTTOM - y)) / (PLOT_BOTTOM - PLOT_TOP))
            return <text key={`left-${y}`} x="20" y={y + 3} textAnchor="end" className="combo-axis">{value}</text>
          })}
          {gridYs.map((y) => {
            const value = model.aovMin + ((PLOT_BOTTOM - y) / (PLOT_BOTTOM - PLOT_TOP)) * (model.aovMax - model.aovMin)
            return <text key={`right-${y}`} x="746" y={y + 3} textAnchor="start" className="combo-axis combo-axis-right">{fmtK(value)}</text>
          })}
          {bands.map((band) => (
            <text key={band.week} x={band.labelX} y="176" textAnchor="middle" className="axis-label">{t('overview.weekN', { n: band.week })}</text>
          ))}
          {/* Transparent per-day hit area sits on top; bar and line at the same day share it. */}
          {model.active.map((point) => (
            <rect
              key={`hit-${point.day}`}
              className="combo-hit"
              role="button"
              aria-label={`${dayTitle(point.day)}, ${t('overview.aovLegend')} ${money(point.aov)}, ${t('overview.countLegend')} ${point.count}`}
              x={xForDay(point.day) - SLOT / 2}
              y={PLOT_TOP}
              width={SLOT}
              height={PLOT_BOTTOM - PLOT_TOP}
              onMouseEnter={() => setHoveredDay(point.day)}
              onMouseLeave={() => setHoveredDay(null)}
            />
          ))}
        </svg>
      </div>
    )}
  </Card>
}

function OrderCompositionChart({ month, data }: { month: OverviewMonth; data: OrderComposition | null }) {
  const { t, language } = useI18n()
  const labels = COMPOSITION_LABEL_KEYS.map((key) => t(key))
  const [hoveredSegment, setHoveredSegment] = useState<number | null>(null)
  const values = data ? [data.approved, data.pending, data.violations] : [0, 0, 0]
  const total = values.reduce((sum, value) => sum + value, 0)
  const circumference = 2 * Math.PI * 57
  let offset = 0

  return <Card className="chart-card structure-card order-composition-card">
    <div className="section-head"><div><Title level={5}>{t('overview.composition')}</Title><Text type="secondary">{t('overview.compositionHint')}</Text></div><Tag color="blue">{formatMonthTitle(month, language)}</Tag></div>
    <div className="donut-row"><div className="donut"><svg viewBox="0 0 160 160" role="img" aria-label={`${t('overview.composition')}, ${total}`}>
      <circle cx="80" cy="80" r="57" fill="none" stroke="#e8edf3" strokeWidth="16" className="donut-track" />
      {values.map((value, index) => {
        const length = total ? (value / total) * circumference : 0
        const currentOffset = offset
        offset += length
        return <circle key={labels[index]} cx="80" cy="80" r="57" fill="none" stroke={chartColors[index]} strokeWidth={hoveredSegment === index ? 19 : 16} strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={-currentOffset} strokeLinecap="butt" transform="rotate(-90 80 80)" className="donut-segment" style={{ '--seg-len': length, '--seg-off': -currentOffset, '--seg-circ': circumference, '--i': index } as CSSProperties} onMouseEnter={() => setHoveredSegment(index)} onMouseLeave={() => setHoveredSegment(null)} onFocus={() => setHoveredSegment(index)} onBlur={() => setHoveredSegment(null)} tabIndex={0} role="button" aria-label={`${labels[index]} ${value}`}><title>{`${labels[index]}: ${value.toLocaleString()}`}</title></circle>
      })}
      <text x="80" y="78" textAnchor="middle" className="donut-big"><AnimatedNumber value={total} /></text><text x="80" y="96" textAnchor="middle" className="donut-small">{t('overview.thisMonthOrders')}</text>
    </svg></div><div className="donut-legend">{values.map((value, index) => <div key={labels[index]} style={{ '--i': index } as CSSProperties} className={hoveredSegment === index ? 'active' : ''} onMouseEnter={() => setHoveredSegment(index)} onMouseLeave={() => setHoveredSegment(null)}><i style={{ background: chartColors[index] }} />{labels[index]}<strong><AnimatedNumber value={value} /></strong></div>)}<small className="order-chart-hint">{hoveredSegment === null ? t('overview.compositionHoverHint') : `${labels[hoveredSegment]} · ${values[hoveredSegment].toLocaleString()}`}</small></div></div>
  </Card>
}

export function OverviewDashboard() {
  const { can } = usePermission()
  const { t, language } = useI18n()
  const { grant } = useAuth()
  const isAdmin = grant?.account === 'admin'
  const currentMonth = dayjs().format('YYYY-MM')
  const previousMonth = dayjs().subtract(1, 'month').format('YYYY-MM')

  const [companies, setCompanies] = useState<DashboardCompany[]>([])
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | undefined>()
  const [selectedMonth, setSelectedMonth] = useState<OverviewMonth>(previousMonth)
  const [snapshot, setSnapshot] = useState<OverviewSnapshot | null>(null)
  const [monthlyMetrics, setMonthlyMetrics] = useState<MonthlyOverviewMetrics | null>(null)
  const [dailyTrend, setDailyTrend] = useState<DailyTrend | null>(null)
  const [composition, setComposition] = useState<OrderComposition | null>(null)
  const [snapshotLoading, setSnapshotLoading] = useState(true)
  const [loading, setLoading] = useState(true)
  const [baseError, setBaseError] = useState(false)
  const [monthError, setMonthError] = useState(false)

  const selectedMonthLabel = formatMonthTitle(selectedMonth, language)
  const pickerValue = useMemo(() => dayjs(`${selectedMonth}-01`), [selectedMonth])

  // Admin company dropdown.
  useEffect(() => {
    if (!isAdmin) return
    overviewDataSource.getCompanies().then(setCompanies).catch(() => setCompanies([]))
  }, [isAdmin])

  // Fixed cards: reload only when the company changes, never on month change.
  useEffect(() => {
    setDashboardCompany(selectedCompanyId)
    let active = true
    setSnapshotLoading(true)
    overviewDataSource.getSnapshot()
      .then((data) => { if (active) setSnapshot(data) })
      .catch(() => { if (active) setBaseError(true) })
      .finally(() => { if (active) setSnapshotLoading(false) })
    return () => { active = false }
  }, [selectedCompanyId])

  // Monthly cards and all three charts.
  useEffect(() => {
    let active = true
    setLoading(true)
    Promise.all([
      overviewDataSource.getMonthlyMetrics(selectedMonth),
      overviewDataSource.getDailyTrend(selectedMonth),
      overviewDataSource.getOrderComposition(selectedMonth),
    ]).then(([metricData, trendData, compositionData]) => {
      if (!active) return
      setMonthlyMetrics(metricData)
      setDailyTrend(trendData)
      setComposition(compositionData)
      setMonthError(false)
    }).catch(() => { if (active) setMonthError(true) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [selectedMonth, selectedCompanyId])

  return <>
    <div className="page-header overview-page-header">
      <div><Title level={2}>{t('overview.title')}</Title><Text type="secondary">{t('overview.sub')}</Text></div>
      <Space>
        {isAdmin && (
          <Select
            className="overview-company-select"
            value={selectedCompanyId}
            onChange={setSelectedCompanyId}
            options={[
              { value: undefined, label: t('overview.allCompanies') },
              ...companies.map((company) => ({ value: company.company_id, label: company.company_name })),
            ]}
          />
        )}
      </Space>
    </div>
    {(baseError || monthError) && <Alert className="overview-data-error" type="error" showIcon message={baseError ? t('overview.baseError') : t('overview.monthError')} />}
    <div className="overview-fixed-metrics">
      {can(PERMISSION_KEYS.overview.metric.availableBalance) && (
        <MetricCard title={t('overview.availableBalance')} value="—" numeric={snapshot?.balances.available} valueFormat={money} accent realtime />
      )}
      {can(PERMISSION_KEYS.overview.metric.employeeCount) && (
        <MetricCard title={t('overview.employeeCount')} value="—" numeric={snapshot?.employeeCount} unit={language === 'zh' ? '人' : ''} realtime />
      )}
    </div>
    <div className="overview-month-filter"><div><Text strong>{t('overview.monthlyCaption')}</Text><Text type="secondary">{t('overview.monthlyHint')}</Text></div><div className="overview-month-control"><Text type="secondary">{t('overview.filterMonth')}</Text><DatePicker picker="month" value={pickerValue} allowClear={false} disabledDate={(date: Dayjs) => date.isAfter(dayjs(), 'month')} onChange={(date) => { if (date) setSelectedMonth(date.format('YYYY-MM')) }} /></div></div>
    <div className="overview-monthly-metrics">
      {can(PERMISSION_KEYS.overview.metric.rechargeAmount) && (
        <MetricCard title={t('overview.rechargeTotal', { month: selectedMonthLabel })} value="—" numeric={monthlyMetrics?.rechargeAmount} valueFormat={money} {...momProps(monthlyMetrics?.rechargeAmountMom)} />
      )}
      {can(PERMISSION_KEYS.overview.metric.rideAmount) && (
        <MetricCard title={t('overview.rideAmount', { month: selectedMonthLabel })} value="—" numeric={monthlyMetrics?.spendAmount} valueFormat={money} {...momProps(monthlyMetrics?.spendAmountMom)} />
      )}
      {can(PERMISSION_KEYS.overview.metric.orderCount) && (
        <MetricCard title={t('overview.orderCount', { month: selectedMonthLabel })} value="—" numeric={monthlyMetrics?.orderCount} unit={language === 'zh' ? '笔' : ''} {...momProps(monthlyMetrics?.orderCountMom)} />
      )}
    </div>
    {can(PERMISSION_KEYS.overview.chart.weeklySpend) && (
      <WeeklySpendChart month={selectedMonth} trend={dailyTrend} loading={loading} />
    )}
    <div className="overview-charts">
      {can(PERMISSION_KEYS.overview.chart.ordersConsumption) && (
        <OrdersConsumptionChart month={selectedMonth} trend={dailyTrend} loading={loading} />
      )}
      {can(PERMISSION_KEYS.overview.chart.orderComposition) && (
        <OrderCompositionChart month={selectedMonth} data={composition} />
      )}
    </div>
  </>
}
