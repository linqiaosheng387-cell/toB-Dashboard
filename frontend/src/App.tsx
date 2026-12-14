import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { OverviewDashboard } from './features/overview/OverviewDashboard'
import type { ReactNode } from 'react'
import {
  App as AntApp, Avatar, Badge, Button, Card, Checkbox, DatePicker, Drawer, Dropdown,
  Empty, Form, Input, Layout, Menu, Modal, Progress, Result, Segmented, Select, Skeleton, Space,
  Spin, Statistic, Table, Tag, Tooltip, Typography, message,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import dayjs, { type Dayjs } from 'dayjs'
import {
  ArrowDownOutlined, ArrowUpOutlined, BarChartOutlined, CalendarOutlined,
  CheckCircleFilled, CloseOutlined, CloudDownloadOutlined, DashboardOutlined,
  DownOutlined, EditOutlined, ExclamationCircleFilled, ExportOutlined,
  FilterOutlined, InfoCircleOutlined, LineChartOutlined, LockOutlined, LogoutOutlined,
  MenuFoldOutlined, MenuUnfoldOutlined, MoreOutlined, PlusOutlined, ReloadOutlined,
  SafetyCertificateOutlined, SearchOutlined, SettingOutlined, TeamOutlined, UserOutlined,
  WalletOutlined, WarningFilled, GlobalOutlined,
} from './icons'
import lagrideLogo from './assets/lagride-logo.png'
import { AnimatedNumber } from './animations'
import { useReorderableColumns } from './features/columns/useReorderableColumns'
import { useColumnVisibility } from './features/columns/useColumnVisibility'
import { filterColumnsByPermission } from './features/columns/filterColumnsByPermission'
import { OrderTableToolbar } from './features/order/OrderTableToolbar'
import type { StatusFilterValues } from './features/order/OrderTableToolbar'
import { AccountEditorModal } from './features/admin/AccountEditorModal'
import { ChangePasswordModal } from './features/admin/ChangePasswordModal'
import { PermissionProvider, usePermission } from './features/admin/PermissionContext'
import { PERMISSION_KEYS, PERMISSION_MODULES, resourceLabelKey } from './features/admin/permissionCatalog'
import {
  ApiError,
  managementApi,
  type AccountDetail,
  type CompanyOption,
  type EmployeeMetrics,
  type EmployeeRecord,
  type OrderQuery,
  type OrderRecord,
  type OrderCompanyOption,
  type OrderStatusOptions,
  type RechargeQuery,
  type RechargeStatusOption,
} from './services/managementApi'
import { AuthProvider, useAuth } from './features/auth/AuthContext'
import { LanguageProvider, useI18n } from './i18n/LanguageContext'
import './features/admin/admin.css'
import './styles.css'

const { Header, Sider, Content } = Layout
const { Title, Text } = Typography
const { RangePicker } = DatePicker

type PageKey = 'overview' | 'employees' | 'orders' | 'recharge' | 'admin'
type Role = 'admin' | 'tenant'
type StatusMode = 'ready' | 'loading' | 'empty' | 'noResult' | 'forbidden' | 'error'

const navItems: { key: PageKey; titleKey: string; descKey: string; icon: ReactNode }[] = [
  { key: 'overview', titleKey: 'nav.overview.title', descKey: 'nav.overview.desc', icon: <DashboardOutlined /> },
  { key: 'employees', titleKey: 'nav.employees.title', descKey: 'nav.employees.desc', icon: <TeamOutlined /> },
  { key: 'orders', titleKey: 'nav.orders.title', descKey: 'nav.orders.desc', icon: <BarChartOutlined /> },
  { key: 'recharge', titleKey: 'nav.recharge.title', descKey: 'nav.recharge.desc', icon: <WalletOutlined /> },
  { key: 'admin', titleKey: 'nav.admin.title', descKey: 'nav.admin.desc', icon: <SafetyCertificateOutlined /> },
]

const MODULE_PERMISSION_BY_PAGE: Record<string, string> = {
  overview: PERMISSION_KEYS.overview.module,
  employees: PERMISSION_KEYS.employees.module,
  orders: PERMISSION_KEYS.orders.module,
  recharge: PERMISSION_KEYS.recharge.module,
}

const money = (value: number) => `₦ ${value.toLocaleString('en-NG', { minimumFractionDigits: 2 })}`

/** Turn a month-over-month percentage into a Kpi change string + trend flag. */
const momChange = (mom?: number | null): { change: string; down: boolean } => {
  if (mom === null || mom === undefined) return { change: '-', down: false }
  return { change: mom > 0 ? `+${mom}%` : `${mom}%`, down: mom < 0 }
}

/** Status code -> Ant Design Tag color; display text is translated via StatusTag. */
const STATUS_COLOR: Record<string, string> = {
  normal: 'success', compliant: 'success', completed: 'success', approved: 'success', active: 'success',
  low_balance: 'warning', pending: 'warning', processing: 'processing',
  rejected: 'error', failed: 'error', violation: 'error', blocked: 'error',
  stopped: 'default',
}

function StatusTag({ code, labelKey }: { code: string; labelKey?: string }) {
  const { t } = useI18n()
  return (
    <Tag color={STATUS_COLOR[code] || 'default'}>
      {t(labelKey ?? `status.${code}`)}
    </Tag>
  )
}
const renderStatusTag = (code: string) => <StatusTag code={code} />

function Kpi({ title, value, numeric, valueFormat, unit = '', change = '', down = false, highlight = false, showRealtime = true, showComparison = true }: { title: string; value?: string; numeric?: number; valueFormat?: (n: number) => string; unit?: string; change?: string; down?: boolean; highlight?: boolean; showRealtime?: boolean; showComparison?: boolean }) {
  const { t } = useI18n()
  return <Card className={`kpi-card ${highlight ? 'highlight' : ''}`} bordered>
    <div className="kpi-title"><Text>{title}</Text><Tooltip title={t('common.definition')}><InfoCircleOutlined /></Tooltip></div>
    <div className="kpi-value">{numeric !== undefined ? <AnimatedNumber value={numeric} format={valueFormat} /> : value}<span>{unit}</span></div>
    {(showComparison || showRealtime) && <div className="kpi-foot">{showComparison && <><span className={down ? 'trend down' : 'trend'}>{down ? <ArrowDownOutlined /> : <ArrowUpOutlined />} {change}</span><Text type="secondary">{t('common.comparison')}</Text></>}{showRealtime && <Tag>{t('common.realtime')}</Tag>}</div>}
  </Card>
}

function LoadingCards({ count = 4 }: { count?: number }) { return <div className="kpi-grid">{Array.from({ length: count }, (_, i) => <Card className="kpi-card" key={i}><Skeleton active paragraph={{ rows: 1 }} title={{ width: '54%' }} /></Card>)}</div> }

function EmptyPanel({ status }: { status: StatusMode }) {
  const { t } = useI18n()
  if (status === 'forbidden') return <Card className="state-panel"><Result icon={<LockOutlined />} title={t('admin.forbiddenTitle')} subTitle={t('admin.forbiddenSub')} extra={<Button type="primary">{t('common.backOverview')}</Button>} /></Card>
  if (status === 'error') return <Card className="state-panel"><Result status="error" title={t('admin.errorTitle')} subTitle={t('admin.errorSub')} extra={<Button type="primary" icon={<ReloadOutlined />}>{t('common.reload')}</Button>} /></Card>
  return null
}

function NoAccessPanel() {
  const { t } = useI18n()
  return <Card className="state-panel"><Result icon={<LockOutlined />} title={t('admin.forbiddenTitle')} subTitle={t('admin.shellNoAccessSub')} /></Card>
}

function FilterBar() {
  const { t } = useI18n()
  return <Card className="filter-card"><div className="filter-grid admin-filter-grid"><div className="field"><label>{t('admin.colCompany')}</label><Select defaultValue="all" options={[{ value: 'all', label: t('common.all') }, { value: 'Acme Mobility Ltd.' }, { value: 'Lagos Ride Co.' }]} /></div><div className="field search-field admin-search-field"><label>{t('admin.colAccount')}</label><Input prefix={<SearchOutlined />} placeholder={t('admin.loginAccount')} /></div><Space className="filter-actions"><Button type="primary">{t('common.query')}</Button><Button>{t('common.reset')}</Button></Space></div></Card>
}

type OrderFilters = { mode: 'quick' | 'detailed'; preset: string; dateRange: [Dayjs | null, Dayjs | null]; keyword: string }
const initialOrderFilters: OrderFilters = { mode: 'quick', preset: 'all', dateRange: [null, null], keyword: '' }
/** Stable time-range codes; visible labels are translated inside the filter components. */
const ORDER_TIME_KEYS = ['today', 'yesterday', 'last_3_days', 'last_week', 'last_month', 'all']

function OrderFilterBar({ filters, companyOptions, companyId, onCompanyChange, onModeChange, onPresetChange, onDateRangeChange, onKeywordChange, onSearch, onReset }: {
  filters: OrderFilters
  // Admin-only: when company options are passed the company filter is shown.
  companyOptions?: OrderCompanyOption[]
  companyId?: number
  onCompanyChange?: (value: number | undefined) => void
  onModeChange: (mode: OrderFilters['mode']) => void
  onPresetChange: (preset: string) => void
  onDateRangeChange: (range: [Dayjs | null, Dayjs | null] | null) => void
  onKeywordChange: (keyword: string) => void
  onSearch: () => void
  onReset: () => void
}) {
  const { t } = useI18n()
  const timeOptions = ORDER_TIME_KEYS.map((code) => ({ value: code, label: t(`time.${code}`) }))
  return <Card className="filter-card order-filter-card"><div className="filter-grid order-filter-grid">
    <div className="order-time-controls">
      <div className="field order-mode-field"><label>{t('orders.timeGranularity')}</label><Segmented block options={[{ value: 'quick', label: t('time.quick') }, { value: 'detailed', label: t('time.detailed') }]} value={filters.mode} onChange={(value) => onModeChange(value as OrderFilters['mode'])} /></div>
      <div className="field order-period-field"><label>{filters.mode === 'quick' ? t('time.timeRange') : t('time.dateRange')}</label>
        {filters.mode === 'quick'
          ? <Select value={filters.preset} onChange={onPresetChange} options={timeOptions} />
          : <RangePicker allowEmpty={[false, true]} value={filters.dateRange} onChange={(range) => onDateRangeChange(range)} />}
      </div>
    </div>
    {companyOptions && onCompanyChange && (
      <div className="field order-company-field"><label>{t('orders.companyFilter')}</label>
        <Select
          value={companyId ?? 0}
          onChange={(value: number) => onCompanyChange(value === 0 ? undefined : value)}
          options={[
            { value: 0, label: t('orders.allCompanies') },
            ...companyOptions.map((c) => ({ value: c.company_id, label: c.company_name })),
          ]}
        />
      </div>
    )}
    <div className="field search-field order-search-field"><label>{t('orders.searchLabel')}</label><Input value={filters.keyword} onChange={(event) => onKeywordChange(event.target.value)} onPressEnter={onSearch} prefix={<SearchOutlined />} placeholder={t('orders.searchPlaceholder')} /></div>
    <Space className="filter-actions"><Button type="primary" onClick={onSearch}>{t('common.query')}</Button><Button onClick={onReset}>{t('common.reset')}</Button></Space>
  </div></Card>
}

type RechargeFilters = OrderFilters & { status: string }
// Default time range is "today"; status options are loaded dynamically from the API.
const initialRechargeFilters: RechargeFilters = {
  mode: 'quick', preset: 'today', dateRange: [null, null], keyword: '', status: 'all',
}

function RechargeFilterBar({ filters, statusChoices, onChange, onKeywordChange, onSearch, onReset }: {
  filters: RechargeFilters
  statusChoices: { value: string; label: string }[]
  // 选择类控件（时间/状态/日期/粒度）：选完即由父组件立即应用，自动筛选
  onChange: <K extends keyof RechargeFilters>(key: K, value: RechargeFilters[K]) => void
  // 关键词是文本输入：只更新输入框，回车或点查询才应用，避免每敲一个字就请求
  onKeywordChange: (value: string) => void
  onSearch: () => void
  onReset: () => void
}) {
  const { t } = useI18n()
  const timeOptions = ORDER_TIME_KEYS.map((code) => ({ value: code, label: t(`time.${code}`) }))
  const statusOptions = [
    { value: 'all', label: t('recharge.allStatus') },
    ...statusChoices,
  ]
  return <Card className="filter-card order-filter-card"><div className="filter-grid order-filter-grid recharge-filter-grid">
    <div className="order-time-controls">
      <div className="field order-mode-field"><label>{t('orders.timeGranularity')}</label><Segmented block options={[{ value: 'quick', label: t('time.quick') }, { value: 'detailed', label: t('time.detailed') }]} value={filters.mode} onChange={(value) => onChange('mode', value as RechargeFilters['mode'])} /></div>
      <div className="field order-period-field"><label>{filters.mode === 'quick' ? t('time.timeRange') : t('time.dateRange')}</label>
        {filters.mode === 'quick'
          ? <Select value={filters.preset} onChange={(value) => onChange('preset', value)} options={timeOptions} />
          : <RangePicker allowEmpty={[false, true]} value={filters.dateRange} onChange={(range) => onChange('dateRange', range ?? [null, null])} />}
      </div>
    </div>
    <div className="field recharge-status-field"><label>{t('recharge.status')}</label><Select value={filters.status} onChange={(value) => onChange('status', value)} options={statusOptions} /></div>
    <div className="field search-field order-search-field"><label>{t('recharge.searchLabel')}</label><Input value={filters.keyword} onChange={(event) => onKeywordChange(event.target.value)} onPressEnter={onSearch} prefix={<SearchOutlined />} placeholder={t('recharge.searchPlaceholder')} /></div>
    <Space className="filter-actions"><Button type="primary" onClick={onSearch}>{t('common.query')}</Button><Button onClick={onReset}>{t('common.reset')}</Button></Space>
  </div></Card>
}

function PageHeader({ title, sub, actions }: { title: string; sub: string; actions?: ReactNode }) { return <div className="page-header"><div><Title level={2}>{title}</Title><Text type="secondary">{sub}</Text></div><Space wrap>{actions}</Space></div> }

function EmployeePage({ status, setStatus, onExport, accountKey }: { status: StatusMode; setStatus: (s: StatusMode) => void; onExport: () => void; accountKey: string }) {
  const { can } = usePermission()
  const { t, language } = useI18n()
  const { grant } = useAuth()
  const token = grant?.access_token ?? ''
  const isAdmin = grant?.account === 'admin'
  const personUnit = language === 'zh' ? '人' : ''

  const [items, setItems] = useState<EmployeeRecord[]>([])
  const [total, setTotal] = useState(0)
  const [metrics, setMetrics] = useState<EmployeeMetrics | null>(null)
  const [page, setPage] = useState(1)
  const [dataLoading, setDataLoading] = useState(false)
  const [pageLoading, setPageLoading] = useState(false)
  const [keywordInput, setKeywordInput] = useState('')
  const [keyword, setKeyword] = useState('')
  const [companyOptions, setCompanyOptions] = useState<CompanyOption[]>([])
  const [companyId, setCompanyId] = useState<number | undefined>(undefined)
  const [monthValue, setMonthValue] = useState<Dayjs>(dayjs())
  const [month, setMonth] = useState<string>(dayjs().format('YYYY-MM'))
  const [exportOpen, setExportOpen] = useState(false)

  const renderMoney = (value: string | null) => (value === null ? '-' : money(Number(value)))

  const loadData = useCallback(async (targetPage: number, search: string) => {
    if (!token) return
    setDataLoading(true)
    try {
      const query = {
        page: targetPage, page_size: 10,
        keyword: search.trim() || undefined, company_id: companyId, month,
      }
      const metricsQuery = {
        ...(companyId !== undefined ? { company_id: companyId } : {}),
        month,
      }
      const [listResult, metricsResult] = await Promise.all([
        managementApi.listEmployees(token, query),
        managementApi.getEmployeeMetrics(token, metricsQuery),
      ])
      setItems(listResult.items)
      setTotal(listResult.total)
      setMetrics(metricsResult)
      setStatus('ready')
    } catch (error) {
      setStatus('error')
    } finally {
      setDataLoading(false)
    }
  }, [token, setStatus, companyId, month])

  const loadPage = useCallback(async (targetPage: number, search: string) => {
    if (!token) return
    setPageLoading(true)
    try {
      const listResult = await managementApi.listEmployees(token, {
        page: targetPage, page_size: 10,
        keyword: search.trim() || undefined, company_id: companyId, month,
      })
      setItems(listResult.items)
      setTotal(listResult.total)
    } catch (error) {
      setStatus('error')
    } finally {
      setPageLoading(false)
    }
  }, [token, setStatus, companyId, month])

  // Admin only: load the company dropdown once.
  useEffect(() => {
    if (!isAdmin || !token) return
    managementApi.listEmployeeCompanies(token)
      .then((result) => setCompanyOptions(result.items))
      .catch(() => setCompanyOptions([]))
  }, [isAdmin, token])

  // Re-fetch (and reset to page 1) whenever the keyword, company or month changes.
  useEffect(() => {
    setPage(1)
    loadData(1, keyword)
  }, [keyword, companyId, month, loadData])

  const applySearch = () => setKeyword(keywordInput)
  const resetSearch = () => { setKeywordInput(''); setKeyword('') }
  // Month picker: choosing a month applies immediately; clearing falls back now.
  const handleMonthChange = (value: Dayjs | null) => {
    const target = value ?? dayjs()
    setMonthValue(target)
    setMonth(target.format('YYYY-MM'))
  }

  const baseColumns: ColumnsType<EmployeeRecord> = [
    { key: 'id', title: t('employees.colId'), dataIndex: 'user_id', width: 110 },
    { key: 'name', title: t('employees.colName'), dataIndex: 'user_name', render: (value: string | null) => value ?? '-' },
    { key: 'phone', title: t('employees.colPhone'), dataIndex: 'phone', render: (value: string | null) => value ?? '-' },
    { key: 'corp', title: t('employees.colCorp'), dataIndex: 'wallet_balance', align: 'right', render: renderMoney },
    { key: 'rechargeThreshold', title: t('employees.colThreshold'), dataIndex: 'recharge_threshold', align: 'right', render: renderMoney },
    { key: 'spend', title: t('employees.colSpend', { period: month }), dataIndex: 'month_spend', align: 'right', render: renderMoney },
    { key: 'income', title: t('employees.colIncome', { period: month }), dataIndex: 'month_recharge', align: 'right', render: renderMoney },
    { key: 'actions', title: t('employees.colActions'), render: () => <Space><Button type="text" icon={<EditOutlined />} /><Button type="text" icon={<MoreOutlined />} /></Space> },
  ]
  const employeePermKeyById: Record<string, string> = {
    id: PERMISSION_KEYS.employees.field.id,
    name: PERMISSION_KEYS.employees.field.name,
    phone: PERMISSION_KEYS.employees.field.phone,
    corp: PERMISSION_KEYS.employees.field.corp,
    rechargeThreshold: PERMISSION_KEYS.employees.field.rechargeThreshold,
    spend: PERMISSION_KEYS.employees.field.spend,
    income: PERMISSION_KEYS.employees.field.income,
    actions: PERMISSION_KEYS.employees.field.actions,
  }
  const permittedColumns = filterColumnsByPermission(baseColumns, can, employeePermKeyById)
  const columns = useReorderableColumns(`column-order:${accountKey}:employees`, permittedColumns)

  // Exportable columns: the seven data columns, never the action column.
  const exportColumns = baseColumns
    .filter((c) => c.key !== 'actions')
    .map((c) => ({
      key: String(c.key),
      title: typeof c.title === 'function' ? String(c.key) : (c.title as ReactNode),
    }))
  const exportDefaultKeys = columns
    .map((c) => String(c.key))
    .filter((key) => key !== 'actions')

  const buildBaseExportQuery = () => {
    const params: Record<string, string | number | boolean | undefined> = { month }
    if (companyId !== undefined) params.company_id = companyId
    if (keyword.trim()) params.keyword = keyword.trim()
    return params
  }

  return <>
    <PageHeader title={t('employees.title')} sub={t('employees.sub')} actions={<Button className="export-button" onClick={() => setExportOpen(true)}>{t('common.export')}</Button>} />
    {status === 'forbidden' || status === 'error' ? <EmptyPanel status={status} /> : <>
      <div className="kpi-grid two employee-total-metrics">
        {can(PERMISSION_KEYS.employees.metric.total) && (
          <Kpi title={t('employees.total')} numeric={metrics?.employee_count ?? 0} unit={personUnit} showComparison={false} />
        )}
        {can(PERMISSION_KEYS.employees.metric.walletTotal) && (
          <Kpi title={t('employees.walletTotal')} numeric={metrics ? Number(metrics.wallet_total) : 0} valueFormat={money} showComparison={false} />
        )}
      </div>
      <Card className="filter-card employee-filter-card">
        <div className="filter-grid employee-filter-grid">
          {isAdmin && (
            <div className="field employee-company-field">
              <label>{t('employees.companyFilter')}</label>
              <Select
                value={companyId ?? 0}
                onChange={(value: number) => setCompanyId(value === 0 ? undefined : value)}
                options={[
                  { value: 0, label: t('employees.allCompanies') },
                  ...companyOptions.map((c) => ({ value: c.company_id, label: c.company_name })),
                ]}
              />
            </div>
          )}
          <div className="field employee-month-field">
            <label>{t('employees.month')}</label>
            <DatePicker
              picker="month"
              value={monthValue}
              onChange={handleMonthChange}
              allowClear={false}
              format="YYYY-MM"
            />
          </div>
          <div className="field search-field employee-search-field">
            <label>{t('employees.keyword')}</label>
            <Input value={keywordInput} onChange={(event) => setKeywordInput(event.target.value)} onPressEnter={applySearch} prefix={<SearchOutlined />} placeholder={t('employees.keywordPlaceholder')} />
          </div>
          <Space className="filter-actions">
            <Button type="primary" onClick={applySearch}>{t('common.query')}</Button>
            <Button onClick={resetSearch}>{t('common.reset')}</Button>
          </Space>
        </div>
      </Card>
      {dataLoading ? <LoadingCards count={3} /> :
        <div className="kpi-grid four employee-filtered-metrics">
          {can(PERMISSION_KEYS.employees.metric.taxiCount) && (
            <Kpi title={t('employees.taxiCount')} numeric={metrics?.taxi_employee_count ?? 0} unit={personUnit} showRealtime={false} {...momChange(metrics?.taxi_employee_count_mom)} />
          )}
          {can(PERMISSION_KEYS.employees.metric.rideAmount) && (
            <Kpi title={t('employees.rideAmount')} numeric={metrics ? Number(metrics.ride_amount) : 0} valueFormat={money} showRealtime={false} {...momChange(metrics?.ride_amount_mom)} />
          )}
          {can(PERMISSION_KEYS.employees.metric.rechargeAmount) && (
            <Kpi title={t('employees.rechargeAmount')} numeric={metrics ? Number(metrics.recharge_amount) : 0} valueFormat={money} showRealtime={false} {...momChange(metrics?.recharge_amount_mom)} />
          )}
        </div>}
      <Section title={t('employees.detailTitle')} meta={t('employees.detailMeta')}>
        <Table
          className="data-table"
          rowKey={(record) => record.user_id}
          scroll={{ x: 1120 }}
          loading={pageLoading}
          columns={columns}
          dataSource={items}
          pagination={{
            current: page, pageSize: 10, total, size: 'small',
            showTotal: (count) => t('common.totalItems', { total: count }),
            onChange: (nextPage) => { setPage(nextPage); loadPage(nextPage, keyword) },
          }}
          locale={{ emptyText: <Empty description={t('common.noMatch')} /> }}
        />
      </Section>
    </>}
    <EmployeeExportModal
      open={exportOpen}
      onClose={() => setExportOpen(false)}
      token={token}
      total={total}
      allColumns={exportColumns}
      defaultKeys={exportDefaultKeys}
      buildBaseQuery={buildBaseExportQuery}
    />
  </>
}

function OrderExportModal({
  open, onClose, token, total, allColumns, defaultKeys, buildBaseQuery,
}: {
  open: boolean
  onClose: () => void
  token: string
  total: number
  allColumns: { key: string; title: ReactNode }[]
  defaultKeys: string[]
  buildBaseQuery: () => Record<string, string | number | boolean | undefined>
}) {
  const { t, language } = useI18n()
  const { message } = AntApp.useApp()
  const [includeSummary, setIncludeSummary] = useState(true)
  const [includeDetail, setIncludeDetail] = useState(true)
  const [selectedKeys, setSelectedKeys] = useState<string[]>(defaultKeys)
  const [fileName, setFileName] = useState('')
  const [exporting, setExporting] = useState(false)

  // Reset local choices each time the modal opens, so stale picks never linger.
  useEffect(() => {
    if (!open) return
    setIncludeSummary(true)
    setIncludeDetail(true)
    setSelectedKeys(defaultKeys)
    const stamp = dayjs().format('YYYYMMDD')
    setFileName(language === 'zh' ? `订单明细_${stamp}` : `OrderExport_${stamp}`)
  }, [open])

  const allKeys = allColumns.map((c) => c.key)
  const setAll = (checked: boolean) => setSelectedKeys(checked ? allKeys : [])
  const toggleOne = (key: string, checked: boolean) =>
    setSelectedKeys((prev) =>
      checked ? (prev.includes(key) ? prev : [...prev, key]) : prev.filter((k) => k !== key)
    )

  const handleExport = async () => {
    if (!includeSummary && !includeDetail) {
      message.warning(t('orderExport.emptyWarn'))
      return
    }
    if (includeDetail && selectedKeys.length === 0) {
      message.warning(t('orderExport.noColumnWarn'))
      return
    }
    setExporting(true)
    try {
      const params: Record<string, string | number | boolean | undefined> = {
        ...buildBaseQuery(),
        lang: language,
        include_summary: includeSummary,
        include_detail: includeDetail,
        columns: includeDetail ? selectedKeys.join(',') : '',
      }
      const blob = await managementApi.exportOrderRecords(token, params)
      const trimmed = fileName.trim() || 'export'
      const finalName = trimmed.toLowerCase().endsWith('.xlsx') ? trimmed : `${trimmed}.xlsx`
      // Trigger the browser "save file" flow from the in-memory blob.
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = finalName
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      message.success(t('orderExport.success'))
      onClose()
    } catch (error) {
      message.error(
        error instanceof ApiError ? error.message : t('orderExport.failed')
      )
    } finally {
      setExporting(false)
    }
  }

  return <Modal
    title={t('orderExport.title')}
    open={open}
    width={620}
    onCancel={onClose}
    onOk={handleExport}
    okText={exporting ? t('orderExport.exporting') : t('orderExport.start')}
    cancelText={t('common.cancel')}
    confirmLoading={exporting}
    destroyOnClose
  >
    <div className="export-modal">
      <div className="export-section">
        <div className="export-section-label">{t('orderExport.scope')}</div>
        <Tag className="export-scope-tag" color="blue">{t('orderExport.scopeHint', { count: total })}</Tag>
      </div>

      <div className="export-section">
        <div className="export-section-label">{t('orderExport.sheets')}</div>
        <Checkbox checked={includeSummary} onChange={(e) => setIncludeSummary(e.target.checked)}>
          {t('orderExport.includeSummary')}
        </Checkbox>
        <Checkbox checked={includeDetail} onChange={(e) => setIncludeDetail(e.target.checked)}>
          {t('orderExport.includeDetail')}
        </Checkbox>
      </div>

      {includeDetail && <div className="export-section">
        <div className="export-section-label">
          <span>{t('orderExport.columns')}</span>
          <span className="export-column-actions">
            <a onClick={() => setAll(true)}>{t('orderExport.selectAll')}</a>
            <a onClick={() => setAll(false)}>{t('orderExport.clearAll')}</a>
          </span>
        </div>
        <div className="export-columns">
          {allColumns.map((col) => <Checkbox
            key={col.key}
            checked={selectedKeys.includes(col.key)}
            onChange={(e) => toggleOne(col.key, e.target.checked)}
          >{col.title}</Checkbox>)}
        </div>
      </div>}

      <div className="export-section">
        <div className="export-section-label">{t('orderExport.fileName')}</div>
        <Input value={fileName} onChange={(e) => setFileName(e.target.value)} addonAfter=".xlsx" />
      </div>
    </div>
  </Modal>
}

function RechargeExportModal({
  open, onClose, token, total, allColumns, defaultKeys, buildBaseQuery,
}: {
  open: boolean
  onClose: () => void
  token: string
  total: number
  allColumns: { key: string; title: ReactNode }[]
  defaultKeys: string[]
  buildBaseQuery: () => Record<string, string | number | boolean | undefined>
}) {
  const { t, language } = useI18n()
  const { message } = AntApp.useApp()
  const [includeSummary, setIncludeSummary] = useState(true)
  const [includeDetail, setIncludeDetail] = useState(true)
  const [selectedKeys, setSelectedKeys] = useState<string[]>(defaultKeys)
  const [fileName, setFileName] = useState('')
  const [exporting, setExporting] = useState(false)

  // Reset local choices each time the modal opens, so stale picks never linger.
  useEffect(() => {
    if (!open) return
    setIncludeSummary(true)
    setIncludeDetail(true)
    setSelectedKeys(defaultKeys)
    const stamp = dayjs().format('YYYYMMDD')
    setFileName(language === 'zh' ? `充值明细_${stamp}` : `RechargeExport_${stamp}`)
  }, [open])

  const allKeys = allColumns.map((c) => c.key)
  const setAll = (checked: boolean) => setSelectedKeys(checked ? allKeys : [])
  const toggleOne = (key: string, checked: boolean) =>
    setSelectedKeys((prev) =>
      checked ? (prev.includes(key) ? prev : [...prev, key]) : prev.filter((k) => k !== key)
    )

  const handleExport = async () => {
    if (!includeSummary && !includeDetail) {
      message.warning(t('rechargeExport.emptyWarn'))
      return
    }
    if (includeDetail && selectedKeys.length === 0) {
      message.warning(t('rechargeExport.noColumnWarn'))
      return
    }
    setExporting(true)
    try {
      const params: Record<string, string | number | boolean | undefined> = {
        ...buildBaseQuery(),
        lang: language,
        include_summary: includeSummary,
        include_detail: includeDetail,
        columns: includeDetail ? selectedKeys.join(',') : '',
      }
      const blob = await managementApi.exportRechargeRecords(token, params)
      const trimmed = fileName.trim() || 'export'
      const finalName = trimmed.toLowerCase().endsWith('.xlsx') ? trimmed : `${trimmed}.xlsx`
      // Trigger the browser "save file" flow from the in-memory blob.
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = finalName
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      message.success(t('rechargeExport.success'))
      onClose()
    } catch (error) {
      message.error(
        error instanceof ApiError ? error.message : t('rechargeExport.failed')
      )
    } finally {
      setExporting(false)
    }
  }

  return <Modal
    title={t('rechargeExport.title')}
    open={open}
    width={620}
    onCancel={onClose}
    onOk={handleExport}
    okText={exporting ? t('rechargeExport.exporting') : t('rechargeExport.start')}
    cancelText={t('common.cancel')}
    confirmLoading={exporting}
    destroyOnClose
  >
    <div className="export-modal">
      <div className="export-section">
        <div className="export-section-label">{t('rechargeExport.scope')}</div>
        <Tag className="export-scope-tag" color="blue">{t('rechargeExport.scopeHint', { count: total })}</Tag>
      </div>

      <div className="export-section">
        <div className="export-section-label">{t('rechargeExport.sheets')}</div>
        <Checkbox checked={includeSummary} onChange={(e) => setIncludeSummary(e.target.checked)}>
          {t('rechargeExport.includeSummary')}
        </Checkbox>
        <Checkbox checked={includeDetail} onChange={(e) => setIncludeDetail(e.target.checked)}>
          {t('rechargeExport.includeDetail')}
        </Checkbox>
      </div>

      {includeDetail && <div className="export-section">
        <div className="export-section-label">
          <span>{t('rechargeExport.columns')}</span>
          <span className="export-column-actions">
            <a onClick={() => setAll(true)}>{t('rechargeExport.selectAll')}</a>
            <a onClick={() => setAll(false)}>{t('rechargeExport.clearAll')}</a>
          </span>
        </div>
        <div className="export-columns">
          {allColumns.map((col) => <Checkbox
            key={col.key}
            checked={selectedKeys.includes(col.key)}
            onChange={(e) => toggleOne(col.key, e.target.checked)}
          >{col.title}</Checkbox>)}
        </div>
      </div>}

      <div className="export-section">
        <div className="export-section-label">{t('rechargeExport.fileName')}</div>
        <Input value={fileName} onChange={(e) => setFileName(e.target.value)} addonAfter=".xlsx" />
      </div>
    </div>
  </Modal>
}

function EmployeeExportModal({
  open, onClose, token, total, allColumns, defaultKeys, buildBaseQuery,
}: {
  open: boolean
  onClose: () => void
  token: string
  total: number
  allColumns: { key: string; title: ReactNode }[]
  defaultKeys: string[]
  buildBaseQuery: () => Record<string, string | number | boolean | undefined>
}) {
  const { t, language } = useI18n()
  const { message } = AntApp.useApp()
  const [includeSummary, setIncludeSummary] = useState(true)
  const [includeDetail, setIncludeDetail] = useState(true)
  const [selectedKeys, setSelectedKeys] = useState<string[]>(defaultKeys)
  const [fileName, setFileName] = useState('')
  const [exporting, setExporting] = useState(false)

  // Reset local choices each time the modal opens, so stale picks never linger.
  useEffect(() => {
    if (!open) return
    setIncludeSummary(true)
    setIncludeDetail(true)
    setSelectedKeys(defaultKeys)
    const stamp = dayjs().format('YYYYMMDD')
    setFileName(language === 'zh' ? `员工明细_${stamp}` : `EmployeeExport_${stamp}`)
  }, [open])

  const allKeys = allColumns.map((c) => c.key)
  const setAll = (checked: boolean) => setSelectedKeys(checked ? allKeys : [])
  const toggleOne = (key: string, checked: boolean) =>
    setSelectedKeys((prev) =>
      checked ? (prev.includes(key) ? prev : [...prev, key]) : prev.filter((k) => k !== key)
    )

  const handleExport = async () => {
    if (!includeSummary && !includeDetail) {
      message.warning(t('employeeExport.emptyWarn'))
      return
    }
    if (includeDetail && selectedKeys.length === 0) {
      message.warning(t('employeeExport.noColumnWarn'))
      return
    }
    setExporting(true)
    try {
      const params: Record<string, string | number | boolean | undefined> = {
        ...buildBaseQuery(),
        lang: language,
        include_summary: includeSummary,
        include_detail: includeDetail,
        columns: includeDetail ? selectedKeys.join(',') : '',
      }
      const blob = await managementApi.exportEmployees(token, params)
      const trimmed = fileName.trim() || 'export'
      const finalName = trimmed.toLowerCase().endsWith('.xlsx') ? trimmed : `${trimmed}.xlsx`
      // Trigger the browser "save file" flow from the in-memory blob.
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = finalName
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      message.success(t('employeeExport.success'))
      onClose()
    } catch (error) {
      message.error(
        error instanceof ApiError ? error.message : t('employeeExport.failed')
      )
    } finally {
      setExporting(false)
    }
  }

  return <Modal
    title={t('employeeExport.title')}
    open={open}
    width={620}
    onCancel={onClose}
    onOk={handleExport}
    okText={exporting ? t('employeeExport.exporting') : t('employeeExport.start')}
    cancelText={t('common.cancel')}
    confirmLoading={exporting}
    destroyOnClose
  >
    <div className="export-modal">
      <div className="export-section">
        <div className="export-section-label">{t('employeeExport.scope')}</div>
        <Tag className="export-scope-tag" color="blue">{t('employeeExport.scopeHint', { count: total })}</Tag>
      </div>

      <div className="export-section">
        <div className="export-section-label">{t('employeeExport.sheets')}</div>
        <Checkbox checked={includeSummary} onChange={(e) => setIncludeSummary(e.target.checked)}>
          {t('employeeExport.includeSummary')}
        </Checkbox>
        <Checkbox checked={includeDetail} onChange={(e) => setIncludeDetail(e.target.checked)}>
          {t('employeeExport.includeDetail')}
        </Checkbox>
      </div>

      {includeDetail && <div className="export-section">
        <div className="export-section-label">
          <span>{t('employeeExport.columns')}</span>
          <span className="export-column-actions">
            <a onClick={() => setAll(true)}>{t('employeeExport.selectAll')}</a>
            <a onClick={() => setAll(false)}>{t('employeeExport.clearAll')}</a>
          </span>
        </div>
        <div className="export-columns">
          {allColumns.map((col) => <Checkbox
            key={col.key}
            checked={selectedKeys.includes(col.key)}
            onChange={(e) => toggleOne(col.key, e.target.checked)}
          >{col.title}</Checkbox>)}
        </div>
      </div>}

      <div className="export-section">
        <div className="export-section-label">{t('employeeExport.fileName')}</div>
        <Input value={fileName} onChange={(e) => setFileName(e.target.value)} addonAfter=".xlsx" />
      </div>
    </div>
  </Modal>
}

function OrderPage({ status, setStatus, onExport, accountKey }: { status: StatusMode; setStatus: (s: StatusMode) => void; onExport: () => void; accountKey: string }) {
  const { can } = usePermission()
  const { t, language } = useI18n()
  const { grant } = useAuth()
  const token = grant?.access_token ?? ''
  const isAdmin = grant?.account === 'admin'
  const orderUnit = language === 'zh' ? '笔' : ''
  const [filters, setFilters] = useState<OrderFilters>(initialOrderFilters)
  const [appliedFilters, setAppliedFilters] = useState<OrderFilters>(initialOrderFilters)
  const [statusFilters, setStatusFilters] = useState<StatusFilterValues>({ approval: '', compliance: '', process: '' })
  const [companyOptions, setCompanyOptions] = useState<OrderCompanyOption[]>([])
  const [companyId, setCompanyId] = useState<number | undefined>(undefined)

  const [items, setItems] = useState<OrderRecord[]>([])
  const [total, setTotal] = useState(0)
  const [metrics, setMetrics] = useState({ orderCount: 0, totalAmount: 0 })
  const [page, setPage] = useState(1)
  const [statusOptions, setStatusOptions] = useState<OrderStatusOptions>({
    approval: [], compliance: [], process: [],
  })
  // dataLoading: full-page skeleton on first load/filter change.
  const [dataLoading, setDataLoading] = useState(false)
  // pageLoading: table-only spinner on pagination.
  const [pageLoading, setPageLoading] = useState(false)
  // Order-specific export dialog (the real, multi-sheet xlsx export).
  const [exportOpen, setExportOpen] = useState(false)

  const buildQuery = (targetPage: number): OrderQuery => {
    const query: OrderQuery = { page: targetPage, page_size: 10 }
    if (appliedFilters.mode === 'detailed') {
      query.mode = 'detailed'
      const [start, end] = appliedFilters.dateRange
      if (start) query.start_date = start.format('YYYY-MM-DD')
      if (end) query.end_date = end.format('YYYY-MM-DD')
    } else {
      query.preset = appliedFilters.preset
    }
    if (statusFilters.approval) query.approval = statusFilters.approval
    if (statusFilters.compliance) query.compliance = statusFilters.compliance
    if (statusFilters.process) query.process = statusFilters.process
    if (companyId !== undefined) query.company_id = companyId
    if (appliedFilters.keyword.trim()) query.keyword = appliedFilters.keyword.trim()
    return query
  }

  // Export shares the exact applied filters (time, status, company, keyword)
  // but has no pagination: every matching row goes into the workbook.
  const buildBaseExportQuery = (): Record<string, string | number | boolean | undefined> => {
    const params: Record<string, string | number | boolean | undefined> = {}
    if (appliedFilters.mode === 'detailed') {
      params.mode = 'detailed'
      const [start, end] = appliedFilters.dateRange
      if (start) params.start_date = start.format('YYYY-MM-DD')
      if (end) params.end_date = end.format('YYYY-MM-DD')
    } else {
      params.preset = appliedFilters.preset
    }
    if (statusFilters.approval) params.approval = statusFilters.approval
    if (statusFilters.compliance) params.compliance = statusFilters.compliance
    if (statusFilters.process) params.process = statusFilters.process
    if (companyId !== undefined) params.company_id = companyId
    if (appliedFilters.keyword.trim()) params.keyword = appliedFilters.keyword.trim()
    return params
  }

  const loadData = useCallback(async (targetPage: number) => {
    if (!token) return
    setDataLoading(true)
    try {
      const query = buildQuery(targetPage)
      const [listResult, metricsResult] = await Promise.all([
        managementApi.listOrderRecords(token, query),
        managementApi.getOrderMetrics(token, query),
      ])
      setItems(listResult.items)
      setTotal(listResult.total)
      setMetrics({
        orderCount: metricsResult.order_count,
        totalAmount: Number(metricsResult.total_amount),
      })
    } catch (error) {
      setStatus('error')
    } finally {
      setDataLoading(false)
    }
  }, [token, appliedFilters, statusFilters, companyId])

  const loadPage = useCallback(async (targetPage: number) => {
    if (!token) return
    setPageLoading(true)
    try {
      const listResult = await managementApi.listOrderRecords(
        token, buildQuery(targetPage)
      )
      setItems(listResult.items)
      setTotal(listResult.total)
    } catch (error) {
      setStatus('error')
    } finally {
      setPageLoading(false)
    }
  }, [token, appliedFilters, statusFilters, companyId])

  // Load the dynamic status options once per session.
  useEffect(() => {
    if (!token) return
    managementApi.listOrderStatusOptions(token)
      .then((options) => setStatusOptions(options))
      .catch(() => setStatusOptions({ approval: [], compliance: [], process: [] }))
  }, [token])

  // Admin only: load the company dropdown once per session.
  useEffect(() => {
    if (!isAdmin || !token) return
    managementApi.listOrderCompanies(token)
      .then((result) => setCompanyOptions(result.items))
      .catch(() => setCompanyOptions([]))
  }, [isAdmin, token])

  // Re-fetch whenever the time/keyword, status or company filters change.
  useEffect(() => {
    setPage(1)
    loadData(1)
  }, [appliedFilters, statusFilters, companyId])

  // Real city codes fall back to the raw code when no translation exists.
  const renderCity = (code: string) => {
    if (!code) return '-'
    const key = `city.${code}`
    const label = t(key)
    return label === key ? code : label
  }
  // Non-violation orders render a dash; others use an order-specific status tag.
  const renderOrderStatus = (code: string) =>
    code === 'not_applicable'
      ? <Text type="secondary">—</Text>
      : <StatusTag code={code} labelKey={`orderStatus.${code}`} />

  const renderText = (value: string | null) => value || <Text type="secondary">—</Text>
  const baseCols: ColumnsType<OrderRecord> = [
    { key: 'id', title: t('orders.colId'), dataIndex: 'order_id', width: 200 },
    { key: 'employee', title: t('orders.colEmployee'), dataIndex: 'user_id', width: 120 },
    { key: 'driver', title: t('orders.colDriver'), dataIndex: 'driver_id', width: 110,
      render: (value: number | null) => value ?? '-' },
    { key: 'phone', title: t('orders.colPhone'), dataIndex: 'phone', width: 140 },
    { key: 'amount', title: t('orders.colAmount'), dataIndex: 'amount', align: 'right',
      render: (value: string) => money(Number(value)) },
    { key: 'payTime', title: t('orders.colPayTime'), dataIndex: 'pay_time', width: 150,
      render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm') },
    { key: 'orderTime', title: t('orders.colOrderTime'), dataIndex: 'order_create_time', width: 150,
      render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm') },
    { key: 'startCity', title: t('orders.colStartCity'), dataIndex: 'start_city', render: renderCity },
    { key: 'endCity', title: t('orders.colEndCity'), dataIndex: 'end_city', render: renderCity },
    { key: 'startAddress', title: t('orders.colStartAddress'), dataIndex: 'start_address', width: 240,
      render: renderText },
    { key: 'endAddress', title: t('orders.colEndAddress'), dataIndex: 'end_address', width: 240,
      render: renderText },
    { key: 'carType', title: t('orders.colCarType'), dataIndex: 'car_type_name', render: renderText },
    { key: 'carBrand', title: t('orders.colCarBrand'), dataIndex: 'car_model', render: renderText },
    { key: 'carNumber', title: t('orders.colCarNumber'), dataIndex: 'car_number', render: renderText },
    { key: 'distance', title: t('orders.colDistance'), dataIndex: 'distance', align: 'right', width: 120,
      render: (value: string) => `${value} km` },
    { key: 'approval', title: t('orders.colApproval'), dataIndex: 'approval_status', render: renderOrderStatus },
    { key: 'compliance', title: t('orders.colCompliance'), dataIndex: 'compliance_status', render: renderOrderStatus },
    { key: 'process', title: t('orders.colProcess'), dataIndex: 'process_status', render: renderOrderStatus },
  ]
  const orderPermKeyById: Record<string, string> = {
    id: PERMISSION_KEYS.orders.field.id,
    employee: PERMISSION_KEYS.orders.field.employee,
    driver: PERMISSION_KEYS.orders.field.driver,
    phone: PERMISSION_KEYS.orders.field.phone,
    amount: PERMISSION_KEYS.orders.field.amount,
    payTime: PERMISSION_KEYS.orders.field.payTime,
    orderTime: PERMISSION_KEYS.orders.field.time,
    startCity: PERMISSION_KEYS.orders.field.startCity,
    endCity: PERMISSION_KEYS.orders.field.endCity,
    startAddress: PERMISSION_KEYS.orders.field.startAddress,
    endAddress: PERMISSION_KEYS.orders.field.endAddress,
    carType: PERMISSION_KEYS.orders.field.carType,
    carBrand: PERMISSION_KEYS.orders.field.carBrand,
    carNumber: PERMISSION_KEYS.orders.field.carNumber,
    distance: PERMISSION_KEYS.orders.field.distance,
    approval: PERMISSION_KEYS.orders.field.approval,
    compliance: PERMISSION_KEYS.orders.field.compliance,
    process: PERMISSION_KEYS.orders.field.process,
  }
  const permittedCols = filterColumnsByPermission(baseCols, can, orderPermKeyById)
  const orderedCols = useReorderableColumns(`column-order:${accountKey}:orders`, permittedCols)
  const { hiddenIds, toggle: toggleColumn, reset: resetColumns, visibleColumns: cols } = useColumnVisibility(orderedCols)
  const updateFilters = <K extends keyof OrderFilters>(key: K, value: OrderFilters[K]) => setFilters((current) => ({ ...current, [key]: value }))
  // 选择类控件（时间粒度/预设/日期）：更新草稿的同时立即生效，无需再点查询
  const changeAndApply = <K extends keyof OrderFilters>(key: K, value: OrderFilters[K]) => {
    const next = { ...filters, [key]: value }
    setFilters(next)
    setAppliedFilters(next)
  }
  const applyFilters = () => { setAppliedFilters(filters); setStatus('ready') }
  const resetFilters = () => { setFilters(initialOrderFilters); setAppliedFilters(initialOrderFilters); setStatus('ready') }
  const handleRangeChange = (range: [Dayjs | null, Dayjs | null] | null) => changeAndApply('dateRange', range ?? [null, null])
  return <>
    <PageHeader title={t('orders.title')} sub={t('orders.sub')} actions={<Button className="export-button" onClick={() => setExportOpen(true)}>{t('common.export')}</Button>} />
    {status === 'forbidden' || status === 'error' ? <EmptyPanel status={status} /> : <>
      <OrderFilterBar
        filters={filters}
        companyOptions={isAdmin ? companyOptions : undefined}
        companyId={companyId}
        onCompanyChange={setCompanyId}
        onModeChange={(mode) => changeAndApply('mode', mode)}
        onPresetChange={(preset) => changeAndApply('preset', preset)}
        onDateRangeChange={handleRangeChange}
        onKeywordChange={(value) => updateFilters('keyword', value)}
        onSearch={applyFilters}
        onReset={resetFilters}
      />
      {dataLoading ? <LoadingCards count={2} /> : <>
        <div className="kpi-grid two">
          {can(PERMISSION_KEYS.orders.metric.orderCount) && <Kpi title={t('orders.orderCount')} numeric={metrics.orderCount} unit={orderUnit} showComparison={false} showRealtime={false} />}
          {can(PERMISSION_KEYS.orders.metric.rideAmount) && <Kpi title={t('orders.rideAmount')} numeric={metrics.totalAmount} valueFormat={money} showComparison={false} showRealtime={false} />}
        </div>
        <OrderTableToolbar
          columns={orderedCols}
          hiddenIds={hiddenIds}
          onToggleColumn={toggleColumn}
          onResetColumns={resetColumns}
          statusOptions={statusOptions}
          appliedFilters={statusFilters}
          onApplyFilters={setStatusFilters}
        />
        <Section title={t('orders.mainTable')} meta={t('orders.filteredCount', { count: total })}>
          <Table className="data-table" scroll={{ x: 2200 }} rowKey={(record) => record.journal_id} columns={cols} dataSource={items} loading={pageLoading} pagination={{ current: page, pageSize: 10, total, size: 'small', showTotal: (count) => t('common.totalItems', { total: count }), onChange: (nextPage) => { setPage(nextPage); loadPage(nextPage) } }} locale={{ emptyText: <Empty description={t('common.noMatch')} /> }} />
        </Section>
      </>}
    </>}
    <OrderExportModal
      open={exportOpen}
      onClose={() => setExportOpen(false)}
      token={token}
      total={total}
      allColumns={orderedCols.map((c) => ({
        key: String(c.key),
        title: typeof c.title === 'function' ? String(c.key) : (c.title as ReactNode),
      }))}
      defaultKeys={cols.map((c) => String(c.key))}
      buildBaseQuery={buildBaseExportQuery}
    />
  </>
}

function RechargePage({ status, setStatus, onExport, accountKey }: { status: StatusMode; setStatus: (s: StatusMode) => void; onExport: () => void; accountKey: string }) {
  const { can } = usePermission()
  const { t, language } = useI18n()
  const { grant } = useAuth()
  const token = grant?.access_token ?? ''
  const orderUnit = language === 'zh' ? '笔' : ''
  const personUnit = language === 'zh' ? '人' : ''

  const [filters, setFilters] = useState<RechargeFilters>(initialRechargeFilters)
  const [appliedFilters, setAppliedFilters] = useState<RechargeFilters>(initialRechargeFilters)
  const [statusChoices, setStatusChoices] = useState<RechargeStatusOption[]>([])
  const [items, setItems] = useState<RechargeRecordRow[]>([])
  const [total, setTotal] = useState(0)
  const [metrics, setMetrics] = useState<{ totalAmount: number; queueCount: number; employeeCount: number }>({
    totalAmount: 0, queueCount: 0, employeeCount: 0,
  })
  const [page, setPage] = useState(1)
  // 充值专用导出弹窗（真实多 sheet xlsx）
  const [exportOpen, setExportOpen] = useState(false)
  // dataLoading：首次/筛选变化时的整页加载（指标卡+表格一起显示骨架）
  const [dataLoading, setDataLoading] = useState(false)
  // pageLoading：仅翻页时使用，只让表格自身转圈，指标卡和筛选栏保持不动
  const [pageLoading, setPageLoading] = useState(false)

  const buildQuery = (targetPage: number): RechargeQuery => {
    const query: RechargeQuery = { page: targetPage, page_size: 10 }
    if (appliedFilters.mode === 'detailed') {
      query.mode = 'detailed'
      const [start, end] = appliedFilters.dateRange
      if (start) query.start_date = start.format('YYYY-MM-DD')
      if (end) query.end_date = end.format('YYYY-MM-DD')
    } else {
      query.preset = appliedFilters.preset
    }
    if (appliedFilters.status !== 'all') query.status = appliedFilters.status
    if (appliedFilters.keyword.trim()) query.keyword = appliedFilters.keyword.trim()
    return query
  }

  // 导出复用当前已应用筛选（时间、状态、关键词），但不分页：所有匹配行都进工作簿
  const buildBaseExportQuery = (): Record<string, string | number | boolean | undefined> => {
    const params: Record<string, string | number | boolean | undefined> = {}
    if (appliedFilters.mode === 'detailed') {
      params.mode = 'detailed'
      const [start, end] = appliedFilters.dateRange
      if (start) params.start_date = start.format('YYYY-MM-DD')
      if (end) params.end_date = end.format('YYYY-MM-DD')
    } else {
      params.preset = appliedFilters.preset
    }
    if (appliedFilters.status !== 'all') params.status = appliedFilters.status
    if (appliedFilters.keyword.trim()) params.keyword = appliedFilters.keyword.trim()
    return params
  }

  const loadData = useCallback(async (targetPage: number) => {
    if (!token) return
    setDataLoading(true)
    try {
      const query = buildQuery(targetPage)
      const [listResult, metricsResult] = await Promise.all([
        managementApi.listRechargeRecords(token, query),
        managementApi.getRechargeMetrics(token, query),
      ])
      setItems(listResult.items)
      setTotal(listResult.total)
      setMetrics({
        totalAmount: Number(metricsResult.total_amount),
        queueCount: metricsResult.queue_count,
        employeeCount: metricsResult.employee_count,
      })
    } catch (error) {
      setStatus('error')
    } finally {
      setDataLoading(false)
    }
  }, [token, appliedFilters])

  // 翻页：只请求当前页的列表数据，不重新请求指标（指标只与筛选条件有关，翻页不变），
  // 也不触发整页骨架，因此只有表格区域显示 loading。
  const loadPage = useCallback(async (targetPage: number) => {
    if (!token) return
    setPageLoading(true)
    try {
      const listResult = await managementApi.listRechargeRecords(token, buildQuery(targetPage))
      setItems(listResult.items)
      setTotal(listResult.total)
    } catch (error) {
      setStatus('error')
    } finally {
      setPageLoading(false)
    }
  }, [token, appliedFilters])

  // Load the dynamic status options once per session.
  useEffect(() => {
    if (!token) return
    managementApi.listRechargeStatusOptions(token)
      .then((options) => setStatusChoices(options))
      .catch(() => setStatusChoices([]))
  }, [token])

  // Re-fetch whenever the applied filters change; reset to the first page.
  useEffect(() => {
    setPage(1)
    loadData(1)
  }, [appliedFilters])

  const baseCols: ColumnsType<RechargeRecordRow> = [
    { key: 'rechargeId', title: t('recharge.colRechargeId'), dataIndex: 'recharge_id', width: 120 },
    { key: 'id', title: t('recharge.colId'), dataIndex: 'employee_id', width: 120,
      render: (value: string | null) => value ?? '-' },
    { key: 'phone', title: t('recharge.colPhone'), dataIndex: 'phone', width: 140 },
    { key: 'amount', title: t('recharge.colAmount'), dataIndex: 'actual_amount', align: 'right',
      render: (value: string) => money(Number(value)) },
    { key: 'walletAfter', title: t('recharge.colWalletAfter'), dataIndex: 'balance_after', align: 'right',
      render: (value: string) => money(Number(value)) },
    { key: 'time', title: t('recharge.colTime'), dataIndex: 'create_time', width: 150,
      render: (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm') },
    { key: 'status', title: t('recharge.colStatus'), dataIndex: 'rpa_status', width: 120,
      render: (value: string) => renderStatusTag(value.toLowerCase()) },
    { key: 'result', title: t('recharge.colResult'), dataIndex: 'result_label',
      render: (value: string) => t(`rechargeResult.${value.toLowerCase()}`) },
  ]
  const rechargePermKeyById: Record<string, string> = {
    rechargeId: PERMISSION_KEYS.recharge.field.rechargeId,
    id: PERMISSION_KEYS.recharge.field.id,
    phone: PERMISSION_KEYS.recharge.field.phone,
    amount: PERMISSION_KEYS.recharge.field.amount,
    walletAfter: PERMISSION_KEYS.recharge.field.walletAfter,
    time: PERMISSION_KEYS.recharge.field.time,
    status: PERMISSION_KEYS.recharge.field.status,
    result: PERMISSION_KEYS.recharge.field.result,
  }
  const permittedCols = filterColumnsByPermission(baseCols, can, rechargePermKeyById)
  const cols = useReorderableColumns(`column-order:${accountKey}:recharge`, permittedCols)
  // 选择类控件（时间/状态/日期/粒度）：更新草稿的同时立即生效，页面自动筛选
  const changeAndApply = <K extends keyof RechargeFilters>(key: K, value: RechargeFilters[K]) => {
    const next = { ...filters, [key]: value }
    setFilters(next)
    setAppliedFilters(next)
  }
  // 关键词文本：只更新输入框，回车或点查询才应用，避免逐字请求
  const onKeywordChange = (value: string) =>
    setFilters((current) => ({ ...current, keyword: value }))
  const applyFilters = () => { setAppliedFilters(filters); setStatus('ready') }
  const resetFilters = () => { setFilters(initialRechargeFilters); setAppliedFilters(initialRechargeFilters); setStatus('ready') }

  return <><PageHeader title={t('recharge.title')} sub={t('recharge.sub')} actions={<Button className="export-button" onClick={() => setExportOpen(true)}>{t('common.export')}</Button>} />{status === 'forbidden' || status === 'error' ? <EmptyPanel status={status} /> : <>
    <RechargeFilterBar filters={filters} statusChoices={statusChoices} onChange={changeAndApply} onKeywordChange={onKeywordChange} onSearch={applyFilters} onReset={resetFilters} />
    {dataLoading ? <LoadingCards count={3} /> : <><div className="kpi-grid three recharge-metrics">
  {can(PERMISSION_KEYS.recharge.metric.totalAmount) && <Kpi title={t('recharge.totalAmount')} numeric={metrics.totalAmount} valueFormat={money} showComparison={false} showRealtime={false} />}
  {can(PERMISSION_KEYS.recharge.metric.queueCount) && <Kpi title={t('recharge.queueCount')} numeric={metrics.queueCount} unit={orderUnit} showComparison={false} showRealtime={false} />}
  {can(PERMISSION_KEYS.recharge.metric.employeeCount) && <Kpi title={t('recharge.employeeCount')} numeric={metrics.employeeCount} unit={personUnit} showComparison={false} showRealtime={false} />}
</div><Section title={t('recharge.recordTitle')} meta={t('recharge.filteredCount', { count: total })}><Table className="data-table" rowKey={(record) => record.recharge_id} columns={cols} dataSource={items} loading={pageLoading} pagination={{ current: page, pageSize: 10, total, size: 'small', showTotal: (count) => t('common.totalItems', { total: count }), onChange: (nextPage) => { setPage(nextPage); loadPage(nextPage) } }} locale={{ emptyText: <Empty description={t('common.noMatch')} /> }} /></Section></>}
  </>}
  <RechargeExportModal
    open={exportOpen}
    onClose={() => setExportOpen(false)}
    token={token}
    total={total}
    allColumns={cols.map((c) => ({
      key: String(c.key),
      title: typeof c.title === 'function' ? String(c.key) : (c.title as ReactNode),
    }))}
    defaultKeys={cols.map((c) => String(c.key))}
    buildBaseQuery={buildBaseExportQuery}
  />
  </>
}

/** Row shape used by the recharge table (mirrors the API record). */
type RechargeRecordRow = {
  recharge_id: number
  employee_id: string | null
  phone: string
  actual_amount: string
  balance_after: string
  create_time: string
  rpa_status: string
  result_label: string
}

function AdminPage({ account, role, refreshTick, onNewAccount, onEditAccount, onPasswordChanged }: { account: string; role: Role; refreshTick: number; onNewAccount: () => void; onEditAccount: (accountId: number) => void; onPasswordChanged: (newPassword: string) => void }) {
  const { t } = useI18n()
  const { message, modal } = AntApp.useApp()
  const [accounts, setAccounts] = useState<AccountDetail[]>([])
  const [loading, setLoading] = useState(false)
  const [changePasswordOpen, setChangePasswordOpen] = useState(false)

  const loadAccounts = useCallback(async () => {
    setLoading(true)
    try {
      setAccounts(await managementApi.listAccounts())
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : t('admin.loadAccountsFailed'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (role === 'admin') loadAccounts()
  }, [role, refreshTick, loadAccounts])

  if (role !== 'admin') return <><PageHeader title={t('admin.title')} sub={t('nav.admin.desc')} /><Card className="state-panel"><Result icon={<LockOutlined />} title={t('admin.noAccessTitle')} subTitle={t('admin.noAccessSub')} extra={<Button type="primary">{t('common.backOverview')}</Button>} /></Card></>

  const toggleStatus = async (record: AccountDetail) => {
    const next = record.status === 'active' ? 'blocked' : 'active'
    try {
      await managementApi.updateAccount(record.id, { status: next })
      message.success(next === 'blocked' ? t('admin.accountBlocked') : t('admin.accountUnblocked'))
      loadAccounts()
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : t('admin.operationFailed'))
    }
  }

  const removeAccount = (record: AccountDetail) => {
    modal.confirm({
      title: t('admin.deleteConfirmTitle', { account: record.account }),
      content: t('admin.deleteConfirmContent'),
      okText: t('common.confirm'),
      cancelText: t('common.cancel'),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          // While this promise is pending, the OK button shows a loading spinner.
          await managementApi.deleteAccount(record.id)
          message.success(t('admin.accountDeleted'))
          loadAccounts()
        } catch (error) {
          message.error(error instanceof ApiError ? error.message : t('admin.deleteFailed'))
          throw error  // keep the dialog open so the user can retry or cancel
        }
      },
    })
  }

  const resetAccountPassword = (record: AccountDetail) => {
    modal.confirm({
      title: t('admin.resetConfirmTitle', { account: record.account }),
      content: t('admin.resetConfirmContent'),
      okText: t('admin.confirmReset'),
      cancelText: t('common.cancel'),
      onOk: async () => {
        try {
          await managementApi.resetPassword(record.id)
          message.success(t('admin.resetSuccess'))
        } catch (error) {
          message.error(error instanceof ApiError ? error.message : t('admin.resetFailed'))
        }
      },
    })
  }

  const permissionSummary = (keys: string[]) => {
    const names = PERMISSION_MODULES.filter((module) =>
      keys.includes(`${module.key}.module`)
    ).map((module) => t(resourceLabelKey(`${module.key}.module`)))
    return names.length ? names.join(' · ') : '—'
  }

  const formatTime = (value: string | null) =>
    value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '—'

  const columns = [
    { title: t('admin.colAccount'), dataIndex: 'account' },
    { title: t('admin.colCompany'), dataIndex: 'company' },
    {
      title: t('admin.colSummary'),
      dataIndex: 'resource_keys',
      render: permissionSummary,
    },
    {
      title: t('admin.colStatus'),
      dataIndex: 'status',
      render: (value: string) =>
        value === 'active'
          ? <Badge status="success" text={t('status.active')} />
          : <Badge status="error" text={t('status.blocked')} />,
    },
    {
      title: t('admin.colCreated'),
      dataIndex: 'created_at',
      render: formatTime,
    },
    {
      title: t('admin.colLastLogin'),
      dataIndex: 'last_login_at',
      render: formatTime,
    },
    {
      title: t('common.actions'),
      render: (_: unknown, record: AccountDetail) => (
        <Dropdown menu={{ items: [
          { key: 'manage', label: t('admin.manageAccount'), onClick: () => onEditAccount(record.id) },
          { key: 'lock', label: record.status === 'active' ? t('admin.lockAccount') : t('admin.unlockAccount'), onClick: () => toggleStatus(record) },
          { key: 'reset', label: t('admin.resetPassword'), onClick: () => resetAccountPassword(record) },
          { type: 'divider' },
          { key: 'delete', label: t('admin.deleteAccount'), danger: true, onClick: () => removeAccount(record) },
        ] }}>
          <Button type="text" icon={<MoreOutlined />} />
        </Dropdown>
      ),
    },
  ]

  return <>
    <PageHeader title={t('admin.title')} sub={t('admin.sub')} actions={<Space>
      <Button icon={<LockOutlined />} onClick={() => setChangePasswordOpen(true)}>{t('admin.changePassword')}</Button>
      <Button type="primary" icon={<PlusOutlined />} onClick={onNewAccount}>{t('admin.newAccount')}</Button>
    </Space>} />
    <div className="admin-banner"><Avatar icon={<SafetyCertificateOutlined />} /><div><Text strong>{t('admin.bannerTitle')}</Text><Text type="secondary">{t('admin.bannerHint')}</Text></div></div>
    <Section title={t('admin.accountList')} meta={t('admin.accountListMeta', { count: accounts.length })}>
      <Table rowKey="id" columns={columns} dataSource={accounts} loading={loading} pagination={false} />
    </Section>
    <ChangePasswordModal
      open={changePasswordOpen}
      account={account}
      onClose={() => setChangePasswordOpen(false)}
      onChanged={onPasswordChanged}
    />
  </>
}

function Section({ title, meta, children }: { title: ReactNode; meta?: string; children: ReactNode }) { return <section className="section"><div className="section-head"><Title level={5}>{title}</Title>{meta && <Text type="secondary">{meta}</Text>}</div><Card className="table-card" bodyStyle={{ padding: 0 }}>{children}</Card></section> }

function Login() {
  const { t } = useI18n()
  const { login } = useAuth()
  const { message } = AntApp.useApp()
  const [loading, setLoading] = useState(false)

  const submit = async (values: { account: string; password: string }) => {
    setLoading(true)
    try {
      // Real backend authentication; ApiError carries the exact failure reason.
      await login(values.account, values.password)
    } catch (error) {
      message.error(error instanceof ApiError ? error.message : t('login.loginError'))
    } finally {
      setLoading(false)
    }
  }

  return <div className="login-page"><div className="login-visual"><div className="login-grid" /><div className="login-glow" /><div className="login-copy"><div className="brand-line"><span className="brand-mark">行</span><span>{t('login.brand')}</span></div><h1>{t('login.hero1')}<br /><em>{t('login.hero2')}</em></h1><p>{t('login.desc')}</p></div><svg className="login-chart" viewBox="0 0 430 165"><path className="area" d="M0 128 C53 112 54 105 96 110 S156 70 204 87 S256 43 299 66 S363 24 430 38 V165 H0Z" /><path d="M0 128 C53 112 54 105 96 110 S156 70 204 87 S256 43 299 66 S363 24 430 38" /></svg><div className="login-metrics"><div><strong>18.6k</strong><span>{t('login.metric1')}</span></div><div><strong>₦ 2.4m</strong><span>{t('login.metric2')}</span></div><div><strong>98.6%</strong><span>{t('login.metric3')}</span></div></div></div><div className="login-panel"><Card className="login-card"><Title level={2}>{t('login.welcome')}</Title><Text type="secondary">{t('login.sub')}</Text><Form layout="vertical" onFinish={submit} style={{ marginTop: 24 }}><Form.Item label={t('login.account')} name="account" rules={[{ required: true, message: t('login.enterAccount') }]}><Input placeholder={t('login.enterAccount')} /></Form.Item><Form.Item label={t('login.password')} name="password" rules={[{ required: true, message: t('login.enterPassword') }]}><Input.Password placeholder={t('login.enterPassword')} /></Form.Item><Button type="primary" htmlType="submit" block loading={loading}>{t('login.button')}</Button></Form><div className="login-footer">{t('login.footer')}</div></Card></div></div>
}

function NavMenu({ page, role, onSelect }: { page: PageKey; role: Role; onSelect: (key: PageKey) => void }) {
  const { can } = usePermission()
  const { t } = useI18n()
  const wrapRef = useRef<HTMLDivElement>(null)
  const [indicator, setIndicator] = useState({ top: 0, height: 0, ready: false })
  const shownNav = navItems.filter((item) => {
    if (item.key === 'admin') return role === 'admin'
    const moduleKey = MODULE_PERMISSION_BY_PAGE[item.key]
    return moduleKey === undefined || can(moduleKey)
  })

  const measure = useCallback(() => {
    const wrap = wrapRef.current
    const selected = wrap?.querySelector('.ant-menu-item-selected') as HTMLElement | null
    if (!wrap || !selected) return
    const wrapRect = wrap.getBoundingClientRect()
    const itemRect = selected.getBoundingClientRect()
    setIndicator({ top: itemRect.top - wrapRect.top, height: itemRect.height, ready: true })
  }, [])

  useLayoutEffect(() => { measure() }, [measure, page, role])
  useEffect(() => {
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [measure])

  return <div className="nav-menu-wrap" ref={wrapRef}>
    <div
      className={`nav-indicator${indicator.ready ? ' ready' : ''}`}
      style={{ transform: `translateY(${indicator.top}px)`, height: indicator.height }}
    />
    <Menu
      mode="inline"
      selectedKeys={[page]}
      onClick={({ key }) => onSelect(key as PageKey)}
      items={shownNav.map((item) => ({
        key: item.key,
        icon: item.icon,
        label: <div className="nav-label"><strong>{t(item.titleKey)}</strong><small>{t(item.descKey)}</small><span className="nav-arrow">↗</span></div>,
      }))}
    />
  </div>
}

function AppShell({ account, page, setPage, role, status, setStatus, refreshTick, onExport, onNewAccount, onEditAccount, onPasswordChanged, onLogout }: { account: string; page: PageKey; setPage: (p: PageKey) => void; role: Role; status: StatusMode; setStatus: (s: StatusMode) => void; refreshTick: number; onExport: () => void; onNewAccount: () => void; onEditAccount: (accountId: number) => void; onPasswordChanged: (newPassword: string) => void; onLogout: () => void }) {
  const { can, loaded } = usePermission()
  const { grant } = useAuth()
  const { t, toggleLanguage } = useI18n()
  const avatarChar = account.charAt(0).toUpperCase()
  const moduleKey = MODULE_PERMISSION_BY_PAGE[page]
  const pageAllowed = page === 'admin' ? role === 'admin' : moduleKey === undefined || can(moduleKey)

  useEffect(() => {
    if (loaded && !pageAllowed) {
      setPage('overview')
      setStatus('ready')
    }
  }, [loaded, pageAllowed, setPage, setStatus])

  const pageContent = page === 'overview' ? <OverviewDashboard /> : page === 'employees' ? <EmployeePage status={status} setStatus={setStatus} onExport={onExport} accountKey={account} /> : page === 'orders' ? <OrderPage status={status} setStatus={setStatus} onExport={onExport} accountKey={account} /> : page === 'recharge' ? <RechargePage status={status} setStatus={setStatus} onExport={onExport} accountKey={account} /> : <AdminPage account={account} role={role} refreshTick={refreshTick} onNewAccount={onNewAccount} onEditAccount={onEditAccount} onPasswordChanged={onPasswordChanged} />
  const content = pageAllowed ? pageContent : <NoAccessPanel />
  return <Layout className="dashboard-layout"><Sider width={280} className="side-nav"><div className="brand"><img src={lagrideLogo} alt="Lagride" className="brand-logo" /></div><div className="nav-caption">{t('nav.workspace')}</div><NavMenu page={page} role={role} onSelect={(key) => { setPage(key); setStatus('ready') }} /><div className="side-account"><Avatar style={{ background: '#dce9fb', color: '#2563eb' }}>{avatarChar}</Avatar><div><strong>{account}</strong><small>{role === 'admin' ? t('nav.roleAdmin') : t('nav.roleTenant')}</small></div><Tooltip title="退出登录"><Button type="text" icon={<LogoutOutlined />} onClick={onLogout} /></Tooltip></div></Sider><Layout><Header className="topbar"><Button type="text" className="company-name">{role === 'admin' ? 'Lagride' : (grant?.company ?? '')}</Button><div className="topbar-spacer" /><Space><Tag>{t('common.realtime')}</Tag><Tooltip title={t('common.switchLang')}><Button className="lang-button" onClick={toggleLanguage}><GlobalOutlined /><span>{t('common.langCode')}</span></Button></Tooltip><Dropdown menu={{ items: [{ key: 'logout', label: t('common.logout'), icon: <LogoutOutlined />, onClick: onLogout }] }}><Button className="user-button"><Avatar size={22} style={{ background: '#5682ab' }}>{avatarChar}</Avatar>{account}<DownOutlined /></Button></Dropdown></Space></Header><Content className="page-content" key={page}>{content}</Content></Layout></Layout>
}

function App() {
  return (
    <LanguageProvider>
      <AuthProvider>
        <AppRoot />
      </AuthProvider>
    </LanguageProvider>
  )
}

function AppRoot() {
  return (
    <AntApp>
      <AppRootInner />
    </AntApp>
  )
}

function AppRootInner() {
  const { t } = useI18n()
  const { message } = AntApp.useApp()
  const { status: authStatus, grant, logout } = useAuth()
  const [page, setPage] = useState<PageKey>('overview')
  const [status, setStatus] = useState<StatusMode>('ready')
  const [editor, setEditor] = useState<{ mode: 'new' | 'edit'; accountId?: number } | null>(null)
  const [refreshTick, setRefreshTick] = useState(0)
  const [exportOpen, setExportOpen] = useState(false)

  if (authStatus === 'loading') {
    return <div className="auth-loading"><Spin size="large" /></div>
  }
  if (authStatus === 'anonymous' || !grant) {
    return <Login />
  }

  const role: Role = grant.account === 'admin' ? 'admin' : 'tenant'
  return (
    <PermissionProvider>
    <AppShell
      account={grant.account}
      page={page} setPage={setPage}
      role={role}
      status={status} setStatus={setStatus}
      refreshTick={refreshTick}
      onExport={() => setExportOpen(true)}
      onNewAccount={() => setEditor({ mode: 'new' })}
      onEditAccount={(accountId: number) => setEditor({ mode: 'edit', accountId })}
      onPasswordChanged={() => {}}
      onLogout={logout}
    />
    {editor && (
      <AccountEditorModal
        mode={editor.mode}
        accountId={editor.accountId}
        onClose={() => setEditor(null)}
        onSaved={() => {
          setEditor(null)
          setRefreshTick((value) => value + 1)
        }}
      />
    )}
    <Modal title={t('exportModal.title')} open={exportOpen} onCancel={() => setExportOpen(false)} onOk={() => { setExportOpen(false); message.success(t('exportModal.success')) }} okText={t('exportModal.start')} cancelText={t('common.cancel')}>
      <Text type="secondary">{t('exportModal.content')}</Text>
      <Form layout="vertical" style={{ marginTop: 16 }}><Form.Item label={t('exportModal.fileName')}><Input defaultValue="企业用车数据_2026-10-30" /></Form.Item></Form>
      <Text type="secondary" style={{ fontSize: 12 }}>{t('exportModal.queueHint')}</Text>
    </Modal>
    </PermissionProvider>
  )
}

export default App