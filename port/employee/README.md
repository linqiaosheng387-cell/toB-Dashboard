# 员工详情（employees）接口契约

> **一句话本质**：这个模块只回答"某个公司有哪些员工、他们的企业钱包有多少钱、本月花了多少、被充值多少"，并在后端按 `company_id` 强制公司隔离。

- 技术栈：FastAPI + SQLAlchemy（Core）+ MySQL，全部只读
- 默认地址：`http://127.0.0.1:6563`
- 接口前缀：`/api/v1/employees`
- 数据格式：`application/json; charset=utf-8`
- 认证：`Authorization: Bearer <access_token>`，所有接口强制 Token
- 数据源：`gac_user`、`gac_pay`（同实例两个 schema）、管理库 `emobility_data_structure`

## 取数口径

| 字段 | 来源表 | 规则 |
|---|---|---|
| user_id | gac_user.user_company | 基底，按 company_id 过滤 |
| user_name / phone | gac_user.user | 按 user_id 连接 |
| wallet_balance | gac_pay.pay_sub_account | sub_account_type=7，account_amount + frozen_amount |
| recharge_threshold | emobility.recharge_list | 仅华为（company_id=14）：命中取 recharge_amount，未命中默认 30000；其他公司 null |
| month_spend | gac_pay.pay_sub_account_journal | sub_account_type=7、按所选月份；-SUM(支付车费) - SUM(车费退款)，返回正数 |
| month_recharge | 同上 | journal_desc 为绑定如祺通/绑定企业钱包/Recharge the balance，SUM(amount) |
| 员工数（无环比） | gac_user.user_company.create_time | 截止时点员工数 = `create_time < 窗口截止` 的去重人数；未结束月窗口截止=当前时刻，历史月=月末 |
| 钱包（无环比） | gac_pay.pay_sub_account_journal | 截止时点钱包 = 当前余额 − 该时点之后 type=7 流水净额；所有 journal 计算先强制 sub_account_type=7 |
| 同期对齐 | time_windows.comparison_windows | 未结束月：本期 MTD 与上月对应时刻等长（精确到时分秒）；历史完整月：两个整月。本期/同期共用同一 compute_metrics |

## 1. 端点总览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/employees/companies` | 公司下拉清单（**仅 admin**，租户 403） |
| GET | `/employees/list` | 分页员工列表，支持关键字与公司筛选 |
| GET | `/employees/metrics` | 5 个员工指标卡片，支持公司筛选 |

## 2. 端点详情

### GET /api/v1/employees/companies

无业务参数，**仅超管（company_id=0）可调用**，返回在 `user_company` 中实际有员工的公司，按 company_id 升序。成功响应 `200`：

```json
{
  "items": [
    { "company_id": 1, "company_name": "ALPHA & JAM LTD" },
    { "company_id": 7, "company_name": "CIG  Motors" }
  ]
}
```

### GET /api/v1/employees/list

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| keyword | string | "" | 按 user_id / 姓名 / 手机号模糊搜索 |
| company_id | int | 无 | 仅 admin 生效；不传看全部，传值锁定该公司。租户传入会被忽略 |
| month | string | 当前月 | 月份，格式 `YYYY-MM`（如 2026-10）；所有账号可用，默认本月，非法格式 422 |
| page | int | 1 | 页码，≥1 |
| page_size | int | 10 | 每页条数，1–200 |

成功响应 `200`：

```json
{
  "items": [
    {
      "user_id": "1016074",
      "user_name": "Ridwan",
      "phone": "08140876740",
      "wallet_balance": "30614.00",
      "recharge_threshold": "30000",
      "month_spend": "0.00",
      "month_recharge": "0.00"
    }
  ],
  "total": 501,
  "page": 1,
  "page_size": 10
}
```

### GET /api/v1/employees/metrics

Query 参数：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| company_id | int | 无 | 仅 admin 生效；不传看全部，传值锁定该公司。租户传入会被忽略 |
| month | string | 当前月 | 月份，格式 `YYYY-MM`；所有账号可用，默认本月，非法格式 422 |

成功响应 `200`：

```json
{
  "employee_count": 1034,
  "wallet_total": "25503270.24",
  "taxi_employee_count": 364,
  "ride_amount": "39736575.00",
  "recharge_amount": "42136522.00",
  "taxi_employee_count_mom": 6.1,
  "ride_amount_mom": 47.5,
  "recharge_amount_mom": 15.6
}
```

| 字段 | 口径 |
|---|---|
| employee_count | 对比窗口截止时点（`create_time < 截止`）本公司去重员工数；本月未结束即当前员工数。**无环比** |
| wallet_total | 对比窗口截止时点各员工 type=7 钱包余额之和（无钱包按 0）；历史时点由"当前余额 − 该时点之后净流水"反推。**无环比** |
| taxi_employee_count | 对比窗口内有"支付车费"（type=7）的去重员工数 |
| ride_amount | 用车支出金额 = 对比窗口内支出之和（正数，= −支付车费 − 车费退款） |
| recharge_amount | 对比窗口内被充值之和 |
| *_mom（3 个） | 仅打车员工数、用车支出、被充值有环比 =（本期值 − 同期值）/ 同期值 × 100，1 位小数。**当前未结束月：本期 MTD 与上月对应时刻窗口长度精确相等；历史完整月：整月比整月。** 同期值为 0 时返回 null，前端显示 "-" |

## 3. 统一错误格式

```json
{ "detail": "错误原因" }
```

| 状态码 | 触发场景 |
|---|---|
| 401 | 未认证 / Token 失效 / 账号不存在 |
| 403 | 账号停用；或租户调用 `/employees/companies` |
| 422 | 参数校验失败（page/page_size 越界等） |
