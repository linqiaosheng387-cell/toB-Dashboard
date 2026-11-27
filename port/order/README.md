# 订单明细（order）接口契约

> **一句话本质**：这个模块只回答“当前公司有哪些已完成的企业订单、金额与里程是多少、它们的审批/合规/处理状态如何”，并在后端按 `company_id` 强制公司隔离。

- 技术栈：FastAPI + SQLAlchemy + MySQL
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/order`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 同步节奏：启动即同步一次，之后每 **1 小时**扫描两个源表一次

## 数据源与口径

两个源表位于不同主机，无法跨库 JOIN，由同步服务分别读取后在应用内合并：

| 字段 | 来源 | 规则 |
|---|---|---|
| order_id | `gac_order.order_info` | 主键，幂等同步用；19 位 bigint，接口以字符串下发以防 JS 精度丢失 |
| company_id | `order_info.user_company_id` | 公司隔离字段；仅同步 `user_company_id > 0` 的企业订单 |
| dept_id | `order_info.user_company_dept_id` | 部门 ID，暂存本地、**不下发前端** |
| user_id / phone | `order_info.user_id` / `user_phone` | 用户 ID、乘客电话 |
| driver_id | `order_info.driver_id` | 司机 ID，可空 |
| start_city / end_city | `order_info` | 起/终点城市编码 |
| total_amount | `order_info.charge_total_amount` | 订单金额（优惠券折扣后） |
| distance | `order_info.charge_distance` | 行驶公里数，单位 km |
| create_time | `order_info.create_time` | 订单创建时间 |
| audit_matched | 同步时按 order_id 是否命中审计表计算 | 1-命中，0-未命中；驱动横杠显示 |
| is_approved / is_violation / violation_solved | `emobility_data_structure.corporate_daily_audit_0610` | 按 `order_id` 关联；未命中时按 0 存储但不参与派生 |

取数过滤（同时满足）：

- `order_info.status = 9`（已完成订单）；
- `order_info.user_company_id > 0`（企业订单，排除散客单）；
- `order_info.create_time >= 2026-05-01 00:00:00`（仅同步 2026 年 5 月起）。

### 三个状态码的派生规则（后端统一封装，前端只做 i18n 翻译）

审批表一天才同步一次，未命中（`audit_matched=0`）的订单属于"尚未进入审批/合规流程"，三列**一律返回 `not_applicable`、页面显示横杠**，不显示"未审批"以免歧义。命中（`audit_matched=1`）后的规则：

| 页面列 | 原始字段 | 派生 code |
|---|---|---|
| 审批状态 approval_status | is_approved | 0 → `pending`（未审批），1 → `approved`（已审批） |
| 合规状态 compliance_status | is_violation | 0 → `compliant`（正常），1 → `violation`（违规） |
| 处理状态 process_status | is_violation + violation_solved | is_violation=0 → `not_applicable`（页面显示横杠）；is_violation=1 且 violation_solved=0 → `processing`（未处理）；is_violation=1 且 violation_solved=1 → `completed`（已处理） |
| 未命中 audit_matched=0 | — | 三列均为 `not_applicable`（横杠） |

## 1. 端点总览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/order/companies` | admin 公司筛选下拉（仅返回有订单的公司，租户 403） |
| GET | `/order/list` | 分页订单列表，支持时间/关键字/公司/三类状态筛选 |
| GET | `/order/metrics` | 订单数、订单总金额两个指标卡片 |
| GET | `/order/status-options` | 三类状态实际存在的去重 code（驱动筛选下拉） |
| GET | `/order/sync-status` | 最近一次同步时间 |
| GET | `/order/export` | 按当前筛选导出全部匹配订单的 `.xlsx`（汇总+明细，不分页） |

## 2. 端点详情

### GET /api/v1/order/companies

admin 专用，租户调用返回 403。只返回本地表中实际有订单的公司，公司名称取自 GAC `gac_user.company_info`，名称缺失时回退为公司 ID。成功响应 `200`：

```json
{
  "items": [
    { "company_id": 2, "company_name": "REDHOOK" },
    { "company_id": 3, "company_name": "DEL-YORK" }
  ]
}
```

### GET /api/v1/order/list

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| preset | string | `all` | 快速时间：today/yesterday/last_3_days/last_week/last_month/all |
| mode | string | `quick` | `quick` 用 preset；`detailed` 用 start_date/end_date |
| start_date | string(date) | - | 详细模式起始日期 `YYYY-MM-DD` |
| end_date | string(date) | - | 详细模式结束日期 `YYYY-MM-DD` |
| approval | string | "" | 审批筛选：pending/approved |
| compliance | string | "" | 合规筛选：compliant/violation |
| process | string | "" | 处理筛选：not_applicable/processing/completed |
| keyword | string | "" | 按订单 ID / 用户 ID / 乘客电话模糊搜索 |
| company_id | int | - | 仅 admin 生效；租户传值被忽略，仍强制本公司 |
| page | int | 1 | 页码，≥1 |
| page_size | int | 10 | 每页条数，1–200 |

成功响应 `200`（`order_id` 为字符串：19 位 bigint 超出 JS 安全整数范围，用字符串才能保留完整数字）：

```json
{
  "items": [
    {
      "order_id": "7711640598096117761",
      "user_id": 1243343,
      "driver_id": 25714,
      "phone": "07035633299",
      "start_city": "EtiOsa",
      "end_city": "EtiOsa",
      "total_amount": "5131.00",
      "distance": "5.36",
      "create_time": "2026-11-24T08:44:04",
      "approval_status": "not_applicable",
      "compliance_status": "not_applicable",
      "process_status": "not_applicable"
    }
  ],
  "total": 20401,
  "page": 1,
  "page_size": 10
}
```

### GET /api/v1/order/metrics

Query 参数与 `/list` 相同（无分页参数）。成功响应 `200`：

```json
{ "order_count": 20401, "total_amount": "283483049.00" }
```

| 字段 | 口径 |
|---|---|
| order_count | 同一筛选口径下的订单笔数 |
| total_amount | 同一筛选口径下 `SUM(total_amount)`，保留两位小数 |

### GET /api/v1/order/status-options

无业务参数。返回当前账号可见范围内实际存在的去重状态 code：

```json
{
  "approval": ["pending", "approved"],
  "compliance": ["compliant", "violation"],
  "process": ["completed", "not_applicable", "processing"]
}
```

### GET /api/v1/order/sync-status

无业务参数。成功响应 `200`：

```json
{ "last_synced_at": "2026-11-24T16:27:26" }
```

无数据时 `last_synced_at` 为 `null`。

### GET /api/v1/order/export

按当前筛选条件导出全部匹配订单的 `.xlsx`，不分页；公司隔离与 `/list`、`/metrics` 完全一致。成功响应 `200` 为二进制文件（无 Pydantic 模型），`Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`，`Content-Disposition` 携带 UTF-8 文件名（默认 `订单明细_YYYYMMDD.xlsx` / `OrderExport_YYYYMMDD.xlsx`）。

Query 参数（筛选部分与 `/list` 相同，另加导出控制）：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| preset / mode / start_date / end_date | - | all / quick / - / - | 时间窗口，口径同 `/list` |
| approval / compliance / process | string | "" | 三类状态筛选，空=不过滤 |
| keyword | string | "" | 手机号 / 订单 / 员工 / 司机 ID 关键字 |
| company_id | int | - | 仅 admin 生效；租户传值被忽略 |
| columns | string | 全部列 | 逗号分隔的**有序**列 key，空=全部 12 列，未知 key 忽略 |
| lang | string | zh | `zh` / `en`，决定表头、状态标签与文件名，其他值回退 zh |
| include_summary | bool | true | 是否生成"汇总"工作表 |
| include_detail | bool | true | 是否生成"订单明细"工作表 |

明细列 key（12 列，按序）：`id`、`employee`、`driver`、`phone`、`amount`、`time`、`startCity`、`endCity`、`distance`、`approval`、`compliance`、`process`。

- **汇总 sheet**：报告标题、导出范围/生成时间/数据更新时间、7 项核心指标（订单数、GMV、平均客单价、总里程、平均里程、活跃员工数、活跃司机数）与审批/合规/处理三维状态分布。
- **订单明细 sheet**：蓝底白字表头、边框、隔行斑马纹、`A2` 冻结、全表自动筛选；金额为带 `₦` 格式的真实货币数字、里程与日期为真实数字/日期，可在 Excel 内直接求和、筛选、透视。

## 3. 统一错误格式

```json
{ "detail": "错误原因" }
```

| 状态码 | 触发场景 |
|---|---|
| 401 | 未认证 / Token 失效 / 账号不存在 |
| 403 | 账号停用 / 租户访问 `/order/companies` |
| 422 | 参数校验失败（page/page_size 越界、日期格式错误等） |
