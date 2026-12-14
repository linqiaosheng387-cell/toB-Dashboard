import type {
  DailyTrend,
  DailyTrendPoint,
  DashboardCompany,
  MonthlyOverviewMetrics,
  OrderComposition,
  OverviewDataSource,
  OverviewMonth,
  OverviewSnapshot,
} from './types'

const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api/v1'

const TOKEN_KEY = 'app-auth-token'

// Company scope is set by the header company Select; the data methods stay
// signature-compatible with the original component.
let companyId: number | undefined

export function setDashboardCompany(next: number | undefined) {
  companyId = next
}

function readToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}

async function getJson<T>(
  path: string,
  query: Record<string, string | undefined> = {}
): Promise<T> {
  const params = new URLSearchParams()
  if (companyId !== undefined) params.set('company_id', String(companyId))
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined) params.set(key, value)
  })
  const suffix = params.toString()
  const response = await fetch(
    `${API_BASE}${path}${suffix ? `?${suffix}` : ''}`,
    { headers: { Authorization: `Bearer ${readToken()}` } }
  )
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      // Keep the status text when the error body is not JSON.
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export const overviewDataSource: OverviewDataSource = {
  async getCompanies(): Promise<DashboardCompany[]> {
    const data = await getJson<{ items: DashboardCompany[] }>(
      '/data-dashboard/companies'
    )
    return data.items
  },

  async getSnapshot(): Promise<OverviewSnapshot> {
    const data = await getJson<{
      available_balance: string
      employee_count: number
    }>('/data-dashboard/snapshot')
    // Corporate allocation balance comes from the daily Lagride snapshot.
    return {
      balances: { available: Number(data.available_balance), company: undefined },
      employeeCount: data.employee_count,
    }
  },

  async getMonthlyMetrics(
    month: OverviewMonth
  ): Promise<MonthlyOverviewMetrics> {
    const data = await getJson<{
      recharge_total_amount: string
      ride_amount: string
      order_count: number
      recharge_total_amount_mom: string | null
      ride_amount_mom: string | null
      order_count_mom: number | null
    }>('/data-dashboard/metrics', { month })
    return {
      rechargeAmount: Number(data.recharge_total_amount),
      spendAmount: Number(data.ride_amount),
      orderCount: data.order_count,
      rechargeAmountMom:
        data.recharge_total_amount_mom === null
          ? null
          : Number(data.recharge_total_amount_mom),
      spendAmountMom:
        data.ride_amount_mom === null ? null : Number(data.ride_amount_mom),
      orderCountMom: data.order_count_mom,
    }
  },

  async getDailyTrend(month: OverviewMonth): Promise<DailyTrend> {
    const data = await getJson<{
      month: string
      items: { date: string; amount: string; order_count: number }[]
    }>('/data-dashboard/daily-trend', { month })
    const items: DailyTrendPoint[] = data.items.map((point) => ({
      date: point.date,
      amount: Number(point.amount),
      orderCount: point.order_count,
    }))
    return { month: data.month, items }
  },

  async getOrderComposition(
    month: OverviewMonth
  ): Promise<OrderComposition> {
    return getJson<OrderComposition>(
      '/data-dashboard/order-composition',
      { month }
    )
  },
}
