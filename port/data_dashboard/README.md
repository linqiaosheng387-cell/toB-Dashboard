# 数据总览（data-dashboard）接口契约

> **一句话本质**：这个模块不拥有业务表，所有展示数据（企业待分配余额、员工数、月度卡片、三个可视化）都**每天定时同步一次**，落到本地快照表；看板读的是最新快照，而不是每次请求实时计算。

- 技术栈：FastAPI + SQLAlchemy + requests，读侧全部只读
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/data-dashboard`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 后端代码目录：`backend/data_dashboard/`

## 每日同步机制（核心）

- **同步时刻**：北京时间（`Asia/Shanghai`）每天 **17:00** 定点一次；后端启动时也会先同步一次保证有数据。
- **同步范围**：从历史起始月 `DASHBOARD_HISTORY_START_MONTH`（默认 2026-05）到当前月，覆盖"全部公司"（快照里记为 `company_id=0`）和每一家公司。
- **外部调用次数**：每次同步只登录 Lagride 一次、只调一次企业信息接口 `companyInfo/list`，其余都是对本地库的聚合。
- **幂等**：快照按 `snapshot_date` 唯一，当天重复执行只刷新行；读侧始终取最新 `snapshot_date`。

## 本地快照表（4 张，管理库，`tob_` 前缀）

| 表 | 维度 | 关键字段 |
|---|---|---|
| `tob_dashboard_company_snapshot` | 日期 × 公司 | available_balance、employee_count |
| `tob_dashboard_monthly_metrics` | 日期 × 公司 × 月 | recharge_total_amount、ride_amount、order_count |
| `tob_dashboard_daily_trend` | 日期 × 公司 × 天 | amount、order_count（只持有订单的天） |
| `tob_dashboard_order_composition` | 日期 × 公司 × 月 | approved、pending、violations |

表在同步开始时通过 `create_all(checkfirst=True)` 自动创建，无需手动建表。

## 指标口径与来源

| 分组 | 指标 | 来源 | 口径 |
|---|---|---|---|
| 固定（不随月份） | available_balance | Lagride 后台 `amountToAllocate` | 企业待分配余额；全部公司为各家之和 |
| 固定（不随月份） | employee_count | gac_user.user_company | 当前时点去重员工数（create_time < 当前时刻） |
| 月度（随月份） | recharge_total_amount | 本地充值表 | 所选自然月 `SUM(actual_amount)` |
| 月度（随月份） | ride_amount | 本地订单表 | 所选自然月 `SUM(total_amount)` |
| 月度（随月份） | order_count | 本地订单表 | 所选自然月记录笔数 |
| 图表（随月份） | 每日 amount / order_count | 本地订单表 | 按天聚合，只返回有订单的天，无订单天缺失（前端断线） |
| 图表（随月份） | approved / pending / violations | 本地订单表 | 仅 audit_matched=1，三段互斥 |

月份筛选只作用于月度指标与三个图表；固定指标只受公司筛选影响。租户隔离在读侧强制：普通账号只能读本公司快照，admin（company_id=0）可读全部或通过 `company_id` 收窄，租户传入的 `company_id` 一律忽略。

## 1. 端点总览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/data-dashboard/companies` | 公司下拉清单（**仅 admin**，租户 403） |
| GET | `/data-dashboard/snapshot` | 固定卡片（企业待分配余额 + 员工数，不随月份） |
| GET | `/data-dashboard/metrics` | 月度指标卡片（三张，随月份） |
| GET | `/data-dashboard/daily-trend` | 每日趋势点（折线/组合图，随月份+公司） |
| GET | `/data-dashboard/order-composition` | 审批构成三段（环形图，随月份+公司） |

## 2. 端点详情

### GET /api/v1/data-dashboard/companies

无业务参数，**仅超管（company_id=0）可调用**。复用员工模块的公司目录，返回实际有员工的公司。成功响应 `200`：

```json
{
  "items": [
    { "company_id": 1, "company_name": "ALPHA & JAM LTD" },
    { "company_id": 14, "company_name": "HUAWEI" }
  ]
}
```

### GET /api/v1/data-dashboard/snapshot

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| company_id | int | 无 | 仅 admin 生效；不传看全部，传值锁定该公司。租户传入被忽略 |

成功响应 `200`：

```json
{
  "company_id": null,
  "available_balance": "222838148.39",
  "employee_count": 1034
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| company_id | int \| null | 公司筛选回显；null = 全部公司 |
| available_balance | string | 企业待分配余额（两位小数） |
| employee_count | int | 当前时点员工数 |

### GET /api/v1/data-dashboard/metrics

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| month | string | 当前月 | 月份，格式 `YYYY-MM`（如 2026-10）；非法格式 422 |
| company_id | int | 无 | 仅 admin 生效；不传看全部，租户传入被忽略 |

成功响应 `200`：

```json
{
  "month": "2026-10",
  "company_id": null,
  "recharge_total_amount": "47335900.00",
  "ride_amount": "35984577.00",
  "order_count": 2709
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| month | string | 实际生效月份（回显） |
| company_id | int \| null | 公司筛选回显；null = 全部公司 |
| recharge_total_amount | string | 充值总额（两位小数） |
| ride_amount | string | 用车金额（两位小数） |
| order_count | int | 订单数 |

### GET /api/v1/data-dashboard/daily-trend

按天返回所选月有订单的日历日，支撑"消耗趋势"与"订单量与每单均价"两张图。月内无订单的天缺失，前端据此断线；**若整月都没有订单，返回 `items: []`（HTTP 200，不报错）**，图表渲染空状态。只有当整张快照都不存在（从未同步过）时才返回 503。

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| month | string | 当前月 | 月份，格式 `YYYY-MM`；非法格式 422 |
| company_id | int | 无 | 仅 admin 生效；租户传入被忽略 |

成功响应 `200`：

```json
{
  "month": "2026-10",
  "company_id": null,
  "items": [
    { "date": "2026-10-01", "amount": "1061473.00", "order_count": 74 },
    { "date": "2026-10-02", "amount": "1062895.00", "order_count": 77 }
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| items[].date | string | 日历日 `YYYY-MM-DD` |
| items[].amount | string | 当日金额合计（两位小数） |
| items[].order_count | int | 当日订单数 |

> items 的 amount 之和、order_count 之和分别等于同参数 metrics 的 ride_amount、order_count（已实测一致）。

### GET /api/v1/data-dashboard/order-composition

仅统计 `audit_matched = 1` 的订单，三段互斥：`violations`（is_violation=1 且 violation_solved=0，优先）、`approved`（非违规且 is_approved=1）、`pending`（非违规且 is_approved=0）。已处理违规单按审批状态归类，未命中审计表的订单不进图。

成功响应 `200`：

```json
{
  "month": "2026-10",
  "company_id": null,
  "approved": 2144,
  "pending": 33,
  "violations": 19
}
```

## 3. Lagride 上游对接（仅后端）

- 登录：`POST {LAGRIDE_BASE_URL}/login/v1/complex`，`application/x-www-form-urlencoded`，字段 `phone="#account_"+账号`、`smsCode="1"`、`password` 为 CryptoJS 兼容的 **AES-128-CBC（PKCS7，base64）** 密文。
- 取数：`POST {LAGRIDE_BASE_URL}/qiuser/companyInfo/list`，JSON 体 `{"pageNo":1,"pageSize":100}`，带自定义头 `comm_header`、`module`、`local-language`。
- 账号密码与所有配置统一在 **`port/.env`**（`LAGRIDE_*`、`DASHBOARD_*`），不写进前端、不下发到浏览器。

## 4. 统一错误格式

```json
{ "detail": "错误原因" }
```

| 状态码 | 触发场景 |
|---|---|
| 401 | 未认证/Token 失效/账号已删除 |
| 403 | 无权限（租户访问 companies）/账号停用 |
| 422 | 参数校验失败（month 格式非法） |
| 503 | 快照尚未生成或上游不可用 |
