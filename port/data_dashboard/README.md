# 数据总览（data-dashboard）接口契约

> **一句话本质**：这个模块不拥有业务表。**企业待分配余额在每次请求时实时直查 `gac_pay.company_balance`（不读快照、不爬前端）**；其余数据（员工数、月度卡片、三个可视化）每天定时同步一次、落到本地快照表，卡片主值读最新快照，而月度卡片的**同口径环比**在读时按时间对齐窗口实时计算（当前月截到今天、上月同天数，历史月整月对比）。

- 技术栈：FastAPI + SQLAlchemy + requests，读侧全部只读
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/data-dashboard`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 后端代码目录：`backend/data_dashboard/`

## 每日同步机制（核心）

- **同步时刻**：北京时间（`Asia/Shanghai`）每天 **17:00** 定点一次；后端启动时也会先同步一次保证有数据。
- **同步范围**：从历史起始月 `DASHBOARD_HISTORY_START_MONTH`（默认 2026-05）到当前月，覆盖"全部公司"（快照里记为 `company_id=0`）和每一家公司。
- **取数方式**：同步时公司余额与名称直接从只读 gac 实例读取（`gac_pay.company_balance`、`gac_user.company_info`），不登录外部系统；其余都是对本地库的聚合。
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
| 固定（请求时实时） | available_balance | gac_pay `company_balance.amount_to_allocate` | 每次请求实时查询；全部公司 SUM、单公司点查、无行按 0 |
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
| GET | `/data-dashboard/snapshot` | 固定卡片（余额实时查 gac_pay + 员工数读快照，不随月份） |
| GET | `/data-dashboard/metrics` | 月度指标卡片（三张，随月份）+ 同口径环比 |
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
| available_balance | string | 企业待分配余额（两位小数，实时查 gac_pay `company_balance`） |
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
  "order_count": 2709,
  "recharge_total_amount_mom": 5.3,
  "ride_amount_mom": -4.5,
  "order_count_mom": -3.0
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| month | string | 实际生效月份（回显） |
| company_id | int \| null | 公司筛选回显；null = 全部公司 |
| recharge_total_amount | string | 充值总额（两位小数） |
| ride_amount | string | 用车金额（两位小数） |
| order_count | int | 订单数 |
| recharge_total_amount_mom | decimal \| null | 充值总额环比百分比（1 位小数）；对比期为 0/缺失时为 null |
| ride_amount_mom | decimal \| null | 用车金额环比百分比（1 位小数）；规则同上 |
| order_count_mom | decimal \| null | 订单数环比百分比（1 位小数）；规则同上 |

> **环比口径（同天数对齐）**：复用 `employee.services.time_windows.comparison_windows` 产出对齐窗口。所选月为当前未结束月份时，本期截到今天、对比期取上月同样日期天数（如 12-01～12-08 对比 11-01～11-08）；历史完整月整月对比整月。百分比复用 `employee.services.mom_service._mom_pct`，对比期为 0 时返回 null。卡片主值仍读快照，环比在读时实时计算。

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

## 3. 实时余额取数与连接保活（仅后端）

**实时查询**：`GET /snapshot` 不再登录外部系统，而是在每次请求时通过只读 gac 引擎查询 `gac_pay.company_balance`——全部公司走 `SUM(amount_to_allocate)`、单公司按主键点查、无行按 0。逻辑封装在 `data_dashboard/services/balance_service.py`，并与管理库的员工数查询用线程池并行执行，两段耗时互不叠加。

**为什么要预热与保活**：远程库新建一条物理连接（TCP + MySQL 握手）约 3.3 秒，会突破 3 秒时效；而连接建立后单次查询仅约 0.2–0.4 秒。因此应用启动时即对管理库与 gac 库各建一条连接（预热），之后每 300 秒执行一次 `SELECT 1`（保活），间隔小于引擎的 `pool_recycle=3600`，保证真实请求永远复用热连接、不承担建连开销。实测首个外部请求约 1.9 秒、稳态约 1.35 秒，均在 3 秒内。

**凭证管理**：gac 与管理库的账号密码统一在 **`port/.env`**（`GAC_USER_*`、`GAC_PAY_*`、`MGMT_*`），只在后端读取，不写进前端、不下发到浏览器。

> 历史 Lagride 爬取链路（`data_dashboard/core/lagride_client.py` 及 `.env` 中的 `LAGRIDE_*`）已不再被任何代码调用，仅作备用保留；确认无需后可删除该文件与相关配置。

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
