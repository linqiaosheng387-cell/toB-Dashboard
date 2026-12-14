/**
 * 权限管理服务的 HTTP client（fetch 封装）。
 * Base URL 可通过 Vite 环境变量 VITE_API_BASE 覆盖，默认指向本地后端。
 */

// 生产环境由 Nginx 同源托管，使用相对路径 /api/v1；本地开发由 vite.config.ts 的 proxy 转发。
const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ?? "/api/v1";

export type AccountStatus = "active" | "blocked";

export interface CompanyInfo {
  company_id: number;
  company_name: string;
}

export interface AccountDetail {
  id: number;
  account: string;
  company_id: number;
  company: string;
  status: AccountStatus;
  created_at: string;
  last_login_at: string | null;
  resource_keys: string[];
}

export interface TemplateDetail {
  id: number;
  name: string;
  description: string | null;
  is_builtin: number;
  created_at: string;
  updated_at: string;
  resource_keys: string[];
}

export interface LoginGrant {
  access_token: string;
  account: string;
  company_id: number;
  company: string;
  status: AccountStatus;
  resource_keys: string[];
}

// ----- 充值明细（recharge）：与其他接口同一应用、同一端口 -----
export interface RechargeRecord {
  recharge_id: number;
  employee_id: string | null;
  phone: string;
  actual_amount: string;
  balance_after: string;
  create_time: string;
  rpa_status: string;
  result_label: string;
}

export interface RechargeList {
  items: RechargeRecord[];
  total: number;
  page: number;
  page_size: number;
}

export interface RechargeMetrics {
  total_amount: string;
  queue_count: number;
  employee_count: number;
}

export interface RechargeStatusOption {
  value: string;
  label: string;
}

export interface RechargeSyncStatus {
  last_synced_at: string | null;
}

export interface RechargeQuery {
  preset?: string;
  mode?: string;
  start_date?: string;
  end_date?: string;
  status?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}

// ----- 员工详情（employees）：与其他接口同一应用、同一端口 -----
export interface EmployeeRecord {
  user_id: string;
  user_name: string | null;
  phone: string | null;
  wallet_balance: string | null;
  recharge_threshold: string | null;
  month_spend: string;
  month_recharge: string;
}

export interface EmployeeList {
  items: EmployeeRecord[];
  page: number;
  page_size: number;
  total: number;
}

export interface EmployeeMetrics {
  employee_count: number;
  wallet_total: string;
  taxi_employee_count: number;
  ride_amount: string;
  recharge_amount: string;
  // Month-over-month percentage vs the previous calendar month; null = N/A.
  taxi_employee_count_mom: number | null;
  ride_amount_mom: number | null;
  recharge_amount_mom: number | null;
}

export interface EmployeeQuery {
  keyword?: string;
  company_id?: number;
  month?: string;
  page?: number;
  page_size?: number;
}

export interface CompanyOption {
  company_id: number;
  company_name: string;
}

export interface CompanyList {
  items: CompanyOption[];
}

// ----- 订单明细（order）：与其他接口同一应用、同一端口 -----
export interface OrderRecord {
  // 19-digit bigint; sent as a string to avoid JS number precision loss.
  order_id: string;
  // Journal id, used as a stable React row key (not shown as a column).
  journal_id: string;
  user_id: number;
  driver_id: number | null;
  phone: string;
  start_city: string;
  end_city: string;
  start_address: string;
  end_address: string;
  car_type_name: string;
  car_number: string;
  car_model: string;
  amount: string;
  distance: string;
  order_create_time: string;
  pay_time: string;
  approval_status: string;
  compliance_status: string;
  process_status: string;
}

export interface OrderList {
  items: OrderRecord[];
  total: number;
  page: number;
  page_size: number;
}

export interface OrderMetrics {
  order_count: number;
  total_amount: string;
}

export interface OrderStatusOptions {
  approval: string[];
  compliance: string[];
  process: string[];
}

export interface OrderSyncStatus {
  last_synced_at: string | null;
}

export interface OrderCompanyOption {
  company_id: number;
  company_name: string;
}

export interface OrderCompanyList {
  items: OrderCompanyOption[];
}

export interface OrderQuery {
  preset?: string;
  mode?: string;
  start_date?: string;
  end_date?: string;
  approval?: string;
  compliance?: string;
  process?: string;
  keyword?: string;
  company_id?: number;
  page?: number;
  page_size?: number;
}

export interface AccountCreatePayload {
  account: string;
  password: string;
  company_id: number;
  company: string;
  resource_keys: string[];
}

export interface AccountUpdatePayload {
  company_id?: number;
  company?: string;
  password?: string;
  status?: AccountStatus;
  resource_keys?: string[];
}

export interface TemplateCreatePayload {
  name: string;
  description?: string | null;
  resource_keys: string[];
}

export interface TemplateUpdatePayload {
  name?: string;
  description?: string | null;
  resource_keys?: string[];
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  token?: string;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }
  const init: RequestInit = {
    method: options.method ?? "GET",
    headers,
  };
  if (options.body !== undefined) {
    init.body = JSON.stringify(options.body);
  }

  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    throw new ApiError(response.status, await readErrorDetail(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

async function readErrorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return typeof body.detail === "string" ? body.detail : response.statusText;
  } catch {
    return response.statusText;
  }
}

function buildQueryString<T extends object>(params: T): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  });
  const query = search.toString();
  return query ? `?${query}` : "";
}

// Authenticated binary download (used for the .xlsx export). JSON error
// responses are still parsed into ApiError so the UI can show the message.
async function downloadBlob(path: string, token: string): Promise<Blob> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readErrorDetail(response));
  }
  return response.blob();
}

export const managementApi = {
  // 认证
  login(account: string, password: string): Promise<LoginGrant> {
    return request("/auth/login", {
      method: "POST",
      body: { account, password },
    });
  },
  getMe(token: string): Promise<LoginGrant> {
    return request("/auth/me", { token });
  },
  changePassword(
    account: string,
    oldPassword: string,
    newPassword: string
  ): Promise<AccountDetail> {
    return request("/auth/change-password", {
      method: "POST",
      body: {
        account,
        old_password: oldPassword,
        new_password: newPassword,
      },
    });
  },

  // 公司（读取 gac_user.company_info）
  listCompanies(): Promise<CompanyInfo[]> {
    return request("/companies");
  },

  // 账号
  listAccounts(): Promise<AccountDetail[]> {
    return request("/accounts");
  },
  getAccount(accountId: number): Promise<AccountDetail> {
    return request(`/accounts/${accountId}`);
  },
  createAccount(payload: AccountCreatePayload): Promise<AccountDetail> {
    return request("/accounts", { method: "POST", body: payload });
  },
  updateAccount(
    accountId: number,
    payload: AccountUpdatePayload
  ): Promise<AccountDetail> {
    return request(`/accounts/${accountId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  deleteAccount(accountId: number): Promise<void> {
    return request(`/accounts/${accountId}`, { method: "DELETE" });
  },
  resetPassword(
    accountId: number,
    newPassword?: string
  ): Promise<AccountDetail> {
    return request(`/accounts/${accountId}/reset-password`, {
      method: "POST",
      body: { new_password: newPassword ?? null },
    });
  },
  applyTemplate(accountId: number, templateId: number): Promise<AccountDetail> {
    return request(
      `/accounts/${accountId}/apply-template?template_id=${templateId}`,
      { method: "POST" }
    );
  },

  // 模板
  listTemplates(): Promise<TemplateDetail[]> {
    return request("/templates");
  },
  getTemplate(templateId: number): Promise<TemplateDetail> {
    return request(`/templates/${templateId}`);
  },
  createTemplate(payload: TemplateCreatePayload): Promise<TemplateDetail> {
    return request("/templates", { method: "POST", body: payload });
  },
  updateTemplate(
    templateId: number,
    payload: TemplateUpdatePayload
  ): Promise<TemplateDetail> {
    return request(`/templates/${templateId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  deleteTemplate(templateId: number): Promise<void> {
    return request(`/templates/${templateId}`, { method: "DELETE" });
  },

  // 充值明细（同一应用、同一端口）
  listRechargeRecords(
    token: string,
    query: RechargeQuery
  ): Promise<RechargeList> {
    return request(`/recharge/records${buildQueryString(query)}`, { token });
  },
  getRechargeMetrics(
    token: string,
    query: RechargeQuery
  ): Promise<RechargeMetrics> {
    return request(`/recharge/metrics${buildQueryString(query)}`, { token });
  },
  listRechargeStatusOptions(
    token: string
  ): Promise<RechargeStatusOption[]> {
    return request("/recharge/status-options", { token });
  },
  getRechargeSyncStatus(token: string): Promise<RechargeSyncStatus> {
    return request("/recharge/sync-status", { token });
  },

  // 员工详情（同一应用、同一端口）
  listEmployeeCompanies(token: string): Promise<CompanyList> {
    return request("/employees/companies", { token });
  },
  listEmployees(
    token: string,
    query: EmployeeQuery
  ): Promise<EmployeeList> {
    return request(`/employees/list${buildQueryString(query)}`, { token });
  },
  getEmployeeMetrics(
    token: string,
    query?: { company_id?: number; month?: string }
  ): Promise<EmployeeMetrics> {
    return request(`/employees/metrics${buildQueryString(query ?? {})}`, { token });
  },

  // 订单明细（同一应用、同一端口）
  listOrderRecords(token: string, query: OrderQuery): Promise<OrderList> {
    return request(`/order/list${buildQueryString(query)}`, { token });
  },
  getOrderMetrics(token: string, query: OrderQuery): Promise<OrderMetrics> {
    return request(`/order/metrics${buildQueryString(query)}`, { token });
  },
  listOrderStatusOptions(token: string): Promise<OrderStatusOptions> {
    return request(`/order/status-options`, { token });
  },
  getOrderSyncStatus(token: string): Promise<OrderSyncStatus> {
    return request(`/order/sync-status`, { token });
  },
  listOrderCompanies(token: string): Promise<OrderCompanyList> {
    return request(`/order/companies`, { token });
  },
  // 导出当前筛选范围的 Excel（汇总+明细），返回二进制文件
  exportOrderRecords(
    token: string,
    query: Record<string, string | number | boolean | undefined>
  ): Promise<Blob> {
    return downloadBlob(`/order/export${buildQueryString(query)}`, token);
  },
  // 导出充值当前筛选范围的 Excel（汇总+明细），返回二进制文件
  exportRechargeRecords(
    token: string,
    query: Record<string, string | number | boolean | undefined>
  ): Promise<Blob> {
    return downloadBlob(`/recharge/export${buildQueryString(query)}`, token);
  },
  // 导出员工当前筛选范围的 Excel（汇总+明细），返回二进制文件
  exportEmployees(
    token: string,
    query: Record<string, string | number | boolean | undefined>
  ): Promise<Blob> {
    return downloadBlob(`/employees/export${buildQueryString(query)}`, token);
  },
};
