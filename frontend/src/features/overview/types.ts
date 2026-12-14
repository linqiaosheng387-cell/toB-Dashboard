export type OverviewMonth = string

/** One option in the admin company filter. */
export type DashboardCompany = {
  company_id: number
  company_name: string
}

export type WeekSpend = {
  week: 1 | 2 | 3 | 4
  amount: number
}

export type MonthlyOverviewMetrics = {
  rechargeAmount: number
  spendAmount: number
  orderCount: number
  // Period-over-period percent vs the time-aligned previous window; null when
  // the previous value is zero or the percentage cannot be computed.
  rechargeAmountMom: number | null
  spendAmountMom: number | null
  orderCountMom: number | null
}

export type OrderComposition = {
  approved: number
  pending: number
  violations: number
}

export type OverviewSnapshot = {
  // undefined keeps the available-balance card on its "—" placeholder.
  balances: { available: number | undefined; company: number | undefined }
  employeeCount: number
}

/** One calendar day's aggregated orders (only days with orders appear). */
export type DailyTrendPoint = {
  date: string
  amount: number
  orderCount: number
}

export type DailyTrend = {
  month: string
  items: DailyTrendPoint[]
}

export interface OverviewDataSource {
  /** Admin-only company dropdown; tenants never call this. */
  getCompanies(): Promise<DashboardCompany[]>
  /** Fixed current-point cards; reloaded only when the company changes. */
  getSnapshot(): Promise<OverviewSnapshot>
  /** Monthly cards for the selected month and company scope. */
  getMonthlyMetrics(month: OverviewMonth): Promise<MonthlyOverviewMetrics>
  /** Daily points driving the spend and cumulative trend charts. */
  getDailyTrend(month: OverviewMonth): Promise<DailyTrend>
  /** Mutually exclusive audited order segments for the approval donut. */
  getOrderComposition(month: OverviewMonth): Promise<OrderComposition>
}
