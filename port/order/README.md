# 订单明细（order）接口契约

> **一句话本质**：这个模块只回答"当前公司有哪些企业支付车费流水、它们的打车扣款与里程是多少、起终点详细地址与车辆信息、以及审批/合规/处理状态如何"，并在后端按支付钱包冻结归属、用 `company_id` 强制公司隔离。

- 技术栈：FastAPI + SQLAlchemy + MySQL
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/order`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 同步节奏：启动即同步一次，之后每 **1 小时**扫描源表一次

## 数据粒度与数据源

**粒度 = 一笔"支付车费"流水**，不是一个订单。同一订单若企业钱包分多次扣款，就会产生多行；`order_id` 因此**不唯一**，由 journal 流水的 `id`（存为 `journal_id`）作为全局唯一、幂等的主键。

只纳入打车扣款（`journal_desc = '支付车费'`）；**车费退款、钱包充值、绑定企业钱包等其他流水一律不进本表**。

| 来源 | 位置 | 说明 |
|---|---|---|
| `gac_pay.pay_sub_account_journal` | GAC 实例 | **驱动粒度**，提供扣款金额、支付时间与支付钱包 |
| `gac_order.order_info` | 与 journal **同一 GAC 实例** | 按 order_id 分批索引回查，提供订单级显示字段 |
| `tob_wallet_registry` | 管理库（本地） | 支付钱包 → 公司冻结归属，只增不改 |
| `corporate_daily_audit_0610` | 管理库（不同主机） | 审批/合规三标志，按 order_id 关联 |

同步以 journal 为驱动：先取全年支付车费流水，再按其 order_id 分批（每批 500）对 order_info 做索引点查，避免 `CAST` 大表 JOIN 全表扫描，也不全表拉取数十万散客单。

## 公司归属：钱包冻结（解决员工换公司串账）

员工换公司时 `user_id`、手机号不变，但源系统会生成**新的企业支付钱包 `sub_account_id`**。因此：

- `tob_wallet_registry` 把每个 `sub_account_id` 永久绑定到一个 `company_id`，**只增不改**；
- 新钱包首次出现即按当时 `user_company` 注册并冻结，之后不再回查；
- 历史已物理删除的旧钱包，用该钱包下订单"占主导的非零公司"回填（`source=dominant`），全为 0 才用当前 `user_company` 兜底（`source=current`）；
- 结果：**旧订单永远归属旧公司、新订单归属新公司**，不会把上一家公司的账单带到新公司。

## 字段与口径

| 本地字段 | 来源 | 规则 |
|---|---|---|
| journal_id | `pay_sub_account_journal.id` | 唯一键、幂等 upsert 用 |
| order_id | `order_info.order_id` | **非唯一**；19 位 bigint，接口以字符串下发以防 JS 精度丢失 |
| company_id | `tob_wallet_registry` 按支付钱包冻结下发 | 公司隔离字段；不取 order_info 快照，漏标单也能正确归属 |
| dept_id | `order_info.user_company_dept_id` | 部门 ID，暂存本地、**不下发前端** |
| user_id / phone | `order_info.user_id` / `user_phone` | 用户 ID、乘客电话 |
| driver_id | `order_info.driver_id` | 司机 ID，可空 |
| start_city / end_city | `order_info` | 起/终点城市编码 |
| start_address / end_address | `order_info` | 起/终点**详细地址** |
| car_type_name | `order_info` | 车型（服务档次，如 经济型/豪华型） |
| car_number | `order_info` | 车牌号 |
| car_model | `order_info` | **按约定作为品牌名称**（不使用 car_brand） |
| amount | `pay_sub_account_journal.amount` | 带符号打车扣款（负或 0），接口下发为正数展示值 |
| distance | `order_info.charge_distance` | 行驶公里数，单位 km |
| order_create_time | `order_info.create_time` | 下单时间 |
| pay_time | `pay_sub_account_journal.create_time` | **支付时间，时间筛选与月度金额都用它** |
| audit_matched | 同步时按 order_id 是否命中审计表计算 | 1-命中，0-未命中；驱动横杠显示 |
| is_approved / is_violation / violation_solved | `corporate_daily_audit_0610` | 按 `order_id` 关联；未命中时按 0 存储但不参与派生 |

取数过滤：

- journal 侧 `sub_account_type = 7` 且 `journal_desc = '支付车费'`，`create_time >= 2026-01-01 00:00:00`（整个 2026 年）；
- order_info 按 journal 涉及的 order_id 分批索引回查，**不做 status 过滤**（等待费 status=10 等所有状态都纳入）、不做 `user_company_id` 过滤（漏标单保留）；
- 公司 `company_id` 由钱包冻结表按 `sub_account_id` 下发。

匹配不到 order_info 的 journal 流水视为孤儿，直接跳过（当前实测 0 孤儿）。

### 三个状态码的派生规则（后端统一封装，前端只做 i18n 翻译）

审批表一天才同步一次，未命中（`audit_matched=0`）的订单属于"尚未进入审批/合规流程"，三列**一律返回 `not_applicable`、页面显示横杠**，不显示"未审批"以免歧义。命中（`audit_matched=1`）后的规则：

| 页面列 | 原始字段 | 派生 code |
|---|---|---|
| 审批状态 approval_status | is_approved | 0 → `pending`（未审批），1 → `approved`（已审批） |
| 合规状态 compliance_status | is_violation | 0 → `compliant`（正常），1 → `violation`（违规） |
| 处理状态 process_status | is_violation + violation_solved | is_violation=0 → `not_applicable`（横杠）；is_violation=1 且 violation_solved=0 → `processing`（未处理）；is_violation=1 且 violation_solved=1 → `completed`（已处理） |
| 未命中 audit_matched=0 | — | 三列均为 `not_applicable`（横杠） |

## 1. 端点总览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/order/companies` | admin 公司筛选下拉（仅返回有订单的公司，租户 403） |
| GET | `/order/list` | 分页扣款流水列表，支持时间/关键字/公司/三类状态筛选 |
| GET | `/order/metrics` | 订单数、订单总金额两个指标卡片 |
| GET | `/order/status-options` | 三类状态实际存在的去重 code（驱动筛选下拉） |
| GET | `/order/sync-status` | 最近一次同步时间 |
| GET | `/order/export` | 按当前筛选导出全部匹配流水的 `.xlsx`（汇总+明细，不分页） |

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

时间过滤统一作用在 `pay_time`。成功响应 `200`（`order_id`、`journal_id` 均为字符串：bigint 超出 JS 安全整数范围，用字符串保留完整数字）：

```json
{
  "items": [
    {
      "order_id": "7717462696668430337",
      "journal_id": "72632",
      "user_id": 1475362,
      "driver_id": 19927,
      "phone": "08086482945",
      "start_city": "EtiOsa",
      "end_city": "Ikeja",
      "start_address": "4 Wilmot Point Rd, Victoria Island, Lagos 106104, Lagos, Nigeria",
      "end_address": "Hope Estate, 11 Suitelife Cl, Ago Palace Way, Oshodi-Isolo, Lagos 102214, Lagos, Nigeria",
      "car_type_name": "豪华型",
      "car_number": "BDG-870KV",
      "car_model": "Bingo",
      "amount": "24952.00",
      "distance": "27.17",
      "order_create_time": "2026-12-10T01:16:48",
      "pay_time": "2026-12-10T02:52:15",
      "approval_status": "not_applicable",
      "compliance_status": "not_applicable",
      "process_status": "not_applicable"
    }
  ],
  "total": 30313,
  "page": 1,
  "page_size": 10
}
```

### GET /api/v1/order/metrics

Query 参数与 `/list` 相同（无分页参数）。成功响应 `200`：

```json
{ "order_count": 30211, "total_amount": "409497612.64" }
```

| 字段 | 口径 |
|---|---|
| order_count | 同一筛选口径下 `COUNT(DISTINCT order_id)`，分次扣款不重复计单 |
| total_amount | 同一筛选口径下 `-SUM(amount)`（打车扣款合计），保留两位小数 |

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
{ "last_synced_at": "2026-12-11T11:07:29" }
```

无数据时 `last_synced_at` 为 `null`。

### GET /api/v1/order/export

按当前筛选条件导出全部匹配流水的 `.xlsx`，不分页；公司隔离与 `/list`、`/metrics` 完全一致。成功响应 `200` 为二进制文件（无 Pydantic 模型），`Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`，`Content-Disposition` 携带 UTF-8 文件名（默认 `订单明细_YYYYMMDD.xlsx` / `OrderExport_YYYYMMDD.xlsx`）。

Query 参数（筛选部分与 `/list` 相同，另加导出控制）：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| preset / mode / start_date / end_date | - | all / quick / - / - | 时间窗口，作用在 pay_time，口径同 `/list` |
| approval / compliance / process | string | "" | 三类状态筛选，空=不过滤 |
| keyword | string | "" | 手机号 / 订单 / 员工 / 司机 ID 关键字 |
| company_id | int | - | 仅 admin 生效；租户传值被忽略 |
| columns | string | 全部列 | 逗号分隔的**有序**列 key，空=全部 18 列，未知 key 忽略 |
| lang | string | zh | `zh` / `en`，决定表头、状态标签与文件名，其他值回退 zh |
| include_summary | bool | true | 是否生成"汇总"工作表 |
| include_detail | bool | true | 是否生成"订单明细"工作表 |

明细列 key（18 列，按序）：`id`、`employee`、`driver`、`phone`、`amount`、`payTime`、`orderTime`、`startCity`、`endCity`、`startAddress`、`endAddress`、`carType`、`carBrand`、`carNumber`、`distance`、`approval`、`compliance`、`process`。

- **汇总 sheet**：报告标题、导出范围/生成时间/数据更新时间、8 项核心指标（订单数、扣款笔数、支付金额 GMV、平均客单价、总里程、平均里程、活跃员工数、活跃司机数）与审批/合规/处理三维状态分布。
- **订单明细 sheet**：蓝底白字表头、边框、隔行斑马纹、`A2` 冻结、全表自动筛选；金额为带 `₦` 格式的真实货币数字、里程与日期为真实数字/日期，可在 Excel 内直接求和、筛选、透视。

## 3. 字段权限

订单字段对应 `tob_permission_resources` 中 `module_key='orders'`、`resource_type='field'` 的 18 个资源，key 形如 `orders.field.<标识>`。账号/模板勾选后该列才显示，未授权字段后端不下发。新增字段（支付时间、详细地址、车型、品牌、车牌）已加入资源字典，admin 与全量管理员模板默认全部启用。

## 4. 统一错误格式

```json
{ "detail": "错误原因" }
```

| 状态码 | 触发场景 |
|---|---|
| 401 | 未认证 / Token 失效 / 账号不存在 |
| 403 | 账号停用 / 租户访问 `/order/companies` |
| 422 | 参数校验失败（page/page_size 越界、日期格式错误等） |
