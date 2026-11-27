# 充值明细（recharge）接口契约

> **一句话本质**：这个模块只回答"当前筛选范围内有哪些充值记录、充值总金额/队列数/被充值员工数是多少"，并在后端按 `company_id` 强制公司隔离。

- 技术栈：FastAPI + SQLAlchemy + MySQL
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/recharge`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 本地表：`tob_recharge_records`（数据源 `gac_pay.pay_sub_account_journal`，每两小时同步）
- 后端代码目录：`backend/recharge/`

## 1. 端点总览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/recharge/records` | 分页充值记录 |
| GET | `/recharge/metrics` | 三张指标卡片 |
| GET | `/recharge/status-options` | 充值状态可选项 |
| GET | `/recharge/sync-status` | 最近同步时间 |
| GET | `/recharge/export` | 导出 Excel（.xlsx，双 sheet、字段可勾选） |

## 2. 端点详情

### GET /api/v1/recharge/records

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| preset | string | `today` | 快速时间：today/yesterday/last_3_days/last_week/last_month/all |
| mode | string | `quick` | `quick` 用 preset；`detailed` 用 start_date/end_date |
| start_date | string(date) | - | 详细模式起始日期 `YYYY-MM-DD` |
| end_date | string(date) | - | 详细模式结束日期 `YYYY-MM-DD`（含当日） |
| status | string | `all` | 充值状态，取值来自 status-options |
| keyword | string | - | 按员工 ID 或手机号模糊搜索 |
| company_id | int | - | 仅 admin 生效；不传看全部，传值锁定该公司。租户传入被忽略 |
| page | int | 1 | 页码，≥1 |
| page_size | int | 10 | 每页条数，1–200 |

成功响应 `200`：

```json
{
  "items": [
    {
      "recharge_id": 67724,
      "employee_id": "1240006",
      "phone": "08035588457",
      "actual_amount": "6188.00",
      "balance_after": "30000.00",
      "create_time": "2026-11-23T18:39:58",
      "rpa_status": "COMPLETED",
      "result_label": "COMPLETED"
    }
  ],
  "total": 7962,
  "page": 1,
  "page_size": 10
}
```

### GET /api/v1/recharge/metrics

Query 参数与 records 相同（含 `company_id`），无分页参数。成功响应 `200`：

```json
{ "total_amount": "169387021.00", "queue_count": 7962, "employee_count": 519 }
```

| 字段 | 类型 | 说明 |
|---|---|---|
| total_amount | string | 充值总金额 = SUM(actual_amount) |
| queue_count | int | 充值队列数 = 记录笔数 |
| employee_count | int | 被充值员工数 = COUNT(DISTINCT employee_id) |

### GET /api/v1/recharge/status-options

成功响应 `200`：

```json
[{ "value": "COMPLETED", "label": "COMPLETED" }]
```

### GET /api/v1/recharge/sync-status

成功响应 `200`：

```json
{ "last_synced_at": "2026-11-23T16:54:26" }
```

### GET /api/v1/recharge/export

按当前筛选范围导出真实 `.xlsx` 文件（不是假下载），公司隔离与 records/metrics 完全一致。

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| preset | string | `today` | 同 records，快速时间范围 |
| mode | string | `quick` | `quick` 用 preset；`detailed` 用 start_date/end_date |
| start_date | string(date) | - | 详细模式起始日期 |
| end_date | string(date) | - | 详细模式结束日期 |
| status | string | `all` | 充值状态过滤 |
| keyword | string | - | 员工 ID 或手机号关键词 |
| company_id | int | - | 仅 admin 生效，租户传入被忽略 |
| columns | string | 空 | 逗号分隔的**有序**列 key，空=全部 8 列；非法 key 自动忽略 |
| lang | string | `zh` | `zh`/`en`，决定表头、状态标签与默认文件名 |
| include_summary | bool | `true` | 是否生成汇总 sheet |
| include_detail | bool | `true` | 是否生成明细 sheet |

`columns` 可选 key（顺序即导出顺序）：

| key | 内容 | 单元格类型 |
|---|---|---|
| rechargeId | 充值ID | 数字 |
| id | 被充值用户ID（空显示 —） | 文本 |
| phone | 手机号码 | 文本 |
| amount | 充值金额 | 数字 + 货币格式 `"₦"#,##0.00` |
| walletAfter | 充值后钱包金额 | 数字 + 货币格式 |
| time | 充值时间 | 日期格式 `yyyy-mm-dd hh:mm` |
| status | 充值状态（本地化） | 文本 |
| result | 处理结果（本地化） | 文本 |

成功响应 `200`：

- `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
- `Content-Disposition: attachment; filename*=UTF-8''...`（中文文件名经 URL 编码，默认 `充值明细_YYYYMMDD.xlsx` / `RechargeExport_YYYYMMDD.xlsx`）
- 响应体为二进制工作簿，含两个 sheet：
  - **汇总指标**：关闭网格线，含报告标题、导出范围/生成时间/数据更新时间、6 项核心指标（笔数、总金额、人数、平均/最大/最小单笔）与状态分布表
  - **充值明细**：蓝色表头白字、thin 边框、隔行斑马纹、`A2` 冻结首行、全表自动筛选；金额是可参与求和的真实数字（非文本），财务可直接二次计算

> 两个 sheet 开关都关闭时后端仍会返回工作簿；前端弹窗会拦截并提示至少选择一个工作表。

## 3. 统一错误格式

```json
{ "detail": "错误原因" }
```

| 状态码 | 触发场景 |
|---|---|
| 401 | 未认证/Token 失效/账号已删除 |
| 403 | 账号停用 |
| 422 | 参数校验失败 |
| 503 | 上游数据库不可用 |
