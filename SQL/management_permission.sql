-- =====================================================================
-- 企业用车数据看板 · 权限管理（management）数据库初始化脚本
-- DB      : MySQL 5.7（同时兼容 8.0）
-- Charset : utf8mb4 / utf8mb4_general_ci
-- 说明    : 账号 + 细粒度权限（模块/指标块/可视化/数据字段）+ 权限模板
-- 表前缀  : 所有业务表统一加 tob_ 前缀，便于与其他项目区分
-- 可重复执行：先按外键依赖反向删除，再重建
-- =====================================================================

CREATE DATABASE IF NOT EXISTS fleet_management
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_general_ci;
USE fleet_management;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS tob_account_permission_items;
DROP TABLE IF EXISTS tob_permission_template_items;
DROP TABLE IF EXISTS tob_permission_templates;
DROP TABLE IF EXISTS tob_accounts;
DROP TABLE IF EXISTS tob_permission_resources;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- 1. 权限资源字典：系统中所有可被授权的“点”
--    resource_type: module 模块 / metric 指标块 / chart 可视化 / field 数据字段
-- ---------------------------------------------------------------------
CREATE TABLE tob_permission_resources (
  resource_key   VARCHAR(96)  NOT NULL PRIMARY KEY,
  module_key     VARCHAR(16)  NOT NULL,
  resource_type  ENUM('module','metric','chart','field') NOT NULL,
  resource_name  VARCHAR(64)  NOT NULL,
  sort_order     INT          NOT NULL DEFAULT 0,
  INDEX idx_module (module_key, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- ---------------------------------------------------------------------
-- 2. 登录账号
-- ---------------------------------------------------------------------
CREATE TABLE tob_accounts (
  id             BIGINT       NOT NULL PRIMARY KEY AUTO_INCREMENT,
  account        VARCHAR(128) NOT NULL UNIQUE,
  password_hash  VARCHAR(255) NOT NULL,
  company_id     BIGINT       NOT NULL DEFAULT 0 COMMENT '关联 gac_user.company_info.company_id，0=未绑定/超管',
  company        VARCHAR(128) NOT NULL,
  status         ENUM('active','blocked') NOT NULL DEFAULT 'active',
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login_at  DATETIME     NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- ---------------------------------------------------------------------
-- 3. 权限模板（一键配置的“方案”）
-- ---------------------------------------------------------------------
CREATE TABLE tob_permission_templates (
  id            BIGINT       NOT NULL PRIMARY KEY AUTO_INCREMENT,
  name          VARCHAR(64)  NOT NULL UNIQUE,
  description   VARCHAR(255) NULL,
  is_builtin    TINYINT(1)   NOT NULL DEFAULT 0,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                               ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- ---------------------------------------------------------------------
-- 4. 模板权限项：某模板勾选了哪些资源（存在即启用）
-- ---------------------------------------------------------------------
CREATE TABLE tob_permission_template_items (
  template_id   BIGINT       NOT NULL,
  resource_key  VARCHAR(96)  NOT NULL,
  enabled       TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (template_id, resource_key),
  INDEX idx_tpl (template_id),
  CONSTRAINT tob_fk_tpl_item_template
    FOREIGN KEY (template_id) REFERENCES tob_permission_templates(id) ON DELETE CASCADE,
  CONSTRAINT tob_fk_tpl_item_resource
    FOREIGN KEY (resource_key) REFERENCES tob_permission_resources(resource_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- ---------------------------------------------------------------------
-- 5. 账号权限项：某账号最终生效的资源（存在且 enabled=1 即可见）
-- ---------------------------------------------------------------------
CREATE TABLE tob_account_permission_items (
  account_id    BIGINT       NOT NULL,
  resource_key  VARCHAR(96)  NOT NULL,
  enabled       TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (account_id, resource_key),
  INDEX idx_account (account_id),
  CONSTRAINT tob_fk_acc_item_account
    FOREIGN KEY (account_id) REFERENCES tob_accounts(id) ON DELETE CASCADE,
  CONSTRAINT tob_fk_acc_item_resource
    FOREIGN KEY (resource_key) REFERENCES tob_permission_resources(resource_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- =====================================================================
-- 初始化数据：权限资源字典（4 个模块 + 52 个资源 = 56 个权限点）
-- =====================================================================

-- 数据总览 overview（模块 + 5 指标块 + 3 可视化）
INSERT INTO tob_permission_resources (resource_key, module_key, resource_type, resource_name, sort_order) VALUES
('overview.module',                       'overview', 'module', '数据总览',       0),
('overview.metric.available_balance',     'overview', 'metric', '企业可分配余额', 1),
('overview.metric.employee_count',        'overview', 'metric', '员工数',         2),
('overview.metric.recharge_amount',       'overview', 'metric', '被充值总额',     3),
('overview.metric.ride_amount',           'overview', 'metric', '用车金额',       4),
('overview.metric.order_count',           'overview', 'metric', '产生订单数',     5),
('overview.chart.weekly_spend',           'overview', 'chart',  '月度消耗趋势',   6),
('overview.chart.orders_consumption',     'overview', 'chart',  '订单与消费趋势', 7),
('overview.chart.order_composition',      'overview', 'chart',  '订单审批情况',   8);

-- 员工详情 employees（模块 + 5 指标块 + 8 数据字段）
INSERT INTO tob_permission_resources (resource_key, module_key, resource_type, resource_name, sort_order) VALUES
('employees.module',                      'employees', 'module', '员工详情',       0),
('employees.metric.total',                'employees', 'metric', '员工总数',       1),
('employees.metric.wallet_total',         'employees', 'metric', '员工企业钱包总额',2),
('employees.metric.taxi_count',           'employees', 'metric', '打车员工数',     3),
('employees.metric.ride_amount',          'employees', 'metric', '用车金额',       4),
('employees.metric.recharge_amount',      'employees', 'metric', '员工被充值金额', 5),
('employees.field.id',                    'employees', 'field',  '员工 ID',        6),
('employees.field.name',                  'employees', 'field',  '姓名',           7),
('employees.field.phone',                 'employees', 'field',  '手机号',         8),
('employees.field.corp',                  'employees', 'field',  '企业钱包余额',   9),
('employees.field.recharge_threshold',    'employees', 'field',  '员工充值阈值',  10),
('employees.field.spend',                 'employees', 'field',  '本月支出',      11),
('employees.field.income',                'employees', 'field',  '本月被充值金额',12),
('employees.field.actions',               'employees', 'field',  '操作',          13);

-- 订单明细 orders（模块 + 2 指标块 + 18 数据字段）
INSERT INTO tob_permission_resources (resource_key, module_key, resource_type, resource_name, sort_order) VALUES
('orders.module',                         'orders', 'module', '订单明细',      0),
('orders.metric.order_count',             'orders', 'metric', '订单数',        1),
('orders.metric.ride_amount',             'orders', 'metric', '订单金额',      2),
('orders.field.id',                       'orders', 'field',  '订单号',        3),
('orders.field.employee',                 'orders', 'field',  '员工 ID',       4),
('orders.field.driver',                   'orders', 'field',  '司机 ID',       5),
('orders.field.phone',                    'orders', 'field',  '乘客电话',      6),
('orders.field.amount',                   'orders', 'field',  '订单金额',      7),
('orders.field.time',                     'orders', 'field',  '下单时间',      8),
('orders.field.start_city',               'orders', 'field',  '起点城市',      9),
('orders.field.end_city',                 'orders', 'field',  '终点城市',     10),
('orders.field.distance',                 'orders', 'field',  '行程公里数',   11),
('orders.field.approval',                 'orders', 'field',  '审批状态',     12),
('orders.field.compliance',               'orders', 'field',  '合规状态',     13),
('orders.field.process',                  'orders', 'field',  '处理状态',     14),
('orders.field.pay_time',                 'orders', 'field',  '支付时间',     15),
('orders.field.start_address',            'orders', 'field',  '起始详细地址', 16),
('orders.field.end_address',              'orders', 'field',  '终点详细地址', 17),
('orders.field.car_type',                 'orders', 'field',  '车型',         18),
('orders.field.car_brand',                'orders', 'field',  '品牌名称',     19),
('orders.field.car_number',               'orders', 'field',  '车牌号',       20);

-- 充值明细 recharge（模块 + 3 指标块 + 8 数据字段；数据源为 gac_pay.pay_sub_account_journal）
INSERT INTO tob_permission_resources (resource_key, module_key, resource_type, resource_name, sort_order) VALUES
('recharge.module',                       'recharge', 'module', '充值明细',      0),
('recharge.metric.total_amount',          'recharge', 'metric', '充值总金额',    1),
('recharge.metric.queue_count',           'recharge', 'metric', '充值队列数',    2),
('recharge.metric.employee_count',        'recharge', 'metric', '被充值员工数',  3),
('recharge.field.recharge_id',           'recharge', 'field',  '充值记录 ID',   4),
('recharge.field.id',                     'recharge', 'field',  '用户 ID',       5),
('recharge.field.phone',                  'recharge', 'field',  '用户手机号',    6),
('recharge.field.amount',                'recharge', 'field',  '充值金额',      7),
('recharge.field.wallet_after',           'recharge', 'field',  '充值后钱包金额', 8),
('recharge.field.time',                   'recharge', 'field',  '充值时间',      9),
('recharge.field.status',                 'recharge', 'field',  '充值状态',     10),
('recharge.field.result',                 'recharge', 'field',  '处理结果',     11);

-- =====================================================================
-- 初始化数据：账号
--   仅保留 admin 一个管理员（密码 12345678，PBKDF2-SHA256 哈希存储）
--   admin 为超管，company_id=0 不绑定具体公司；其余账号由用户在界面自行创建
-- =====================================================================
INSERT INTO tob_accounts (account, password_hash, company_id, company, status, created_at, last_login_at) VALUES
('admin',
 'pbkdf2_sha256$260000$fa177389ba04829c35d882b87788136e$425bc85befe2f3a6ec22e29048bd91995c8dfdc6fb4ed8428f533e38b61893d2',
 0, '系统管理员', 'active', '2026-04-12 10:20:00', '2026-10-30 14:26:00');

-- =====================================================================
-- 初始化数据：内置权限模板
-- =====================================================================
INSERT INTO tob_permission_templates (id, name, description, is_builtin) VALUES
(1, '全量管理员模板', '包含全部四个模块及所有指标、图表、字段', 1),
(2, '财务对账模板',   '仅数据总览与充值明细，面向财务对账场景', 1);

-- 模板 1：全量（全部资源）
INSERT INTO tob_permission_template_items (template_id, resource_key, enabled)
SELECT 1, resource_key, 1 FROM tob_permission_resources;

-- 模板 2：财务对账（overview 与 recharge 两个模块的全部资源）
INSERT INTO tob_permission_template_items (template_id, resource_key, enabled)
SELECT 2, resource_key, 1
FROM tob_permission_resources
WHERE module_key IN ('overview', 'recharge');

-- =====================================================================
-- 初始化数据：账号权限
-- admin -> 全量（全部 56 个权限点）
-- =====================================================================
INSERT INTO tob_account_permission_items (account_id, resource_key, enabled)
SELECT a.id, r.resource_key, 1
FROM tob_accounts a
CROSS JOIN tob_permission_resources r
WHERE a.account = 'admin';

-- =====================================================================
-- 充值明细本地表：gac_pay.pay_sub_account_journal 加工后的同步副本
--   由单应用 lifespan 每两小时同步一次（启动时立即同步一次）
--   仅取 sub_account_type=7 且 journal_desc 为充值/绑定企业钱包的行
--   跨库 join gac_user 取 phone 与 company_id；匹配不到公司的行直接丢弃
--   recharge_id 对应 pay_sub_account_journal.id，用于幂等 upsert
--   状态/处理结果当前统一写死为 COMPLETED
-- =====================================================================
DROP TABLE IF EXISTS tob_recharge_records;
CREATE TABLE tob_recharge_records (
  id             BIGINT        NOT NULL PRIMARY KEY AUTO_INCREMENT,
  recharge_id    BIGINT UNSIGNED NOT NULL COMMENT '对应 pay_sub_account_journal.id，幂等同步用',
  employee_id    VARCHAR(32)   DEFAULT NULL COMMENT '用户 ID（pay_sub_account_journal.user_id）',
  company_id     VARCHAR(32)   NOT NULL COMMENT '公司 ID（gac_user.user_company.company_id）',
  phone          VARCHAR(32)   NOT NULL COMMENT '用户手机号（gac_user.user.phone）',
  actual_amount  DECIMAL(20,2) NOT NULL COMMENT '充值金额（pay_sub_account_journal.amount）',
  balance_after  DECIMAL(20,2) NOT NULL COMMENT '充值后钱包金额（pay_sub_account_journal.sum_amount）',
  rpa_status     VARCHAR(16)   NOT NULL COMMENT '充值状态（当前写死 COMPLETED）',
  result_label   VARCHAR(64)   NOT NULL COMMENT '处理结果 code（当前写死 COMPLETED）',
  create_time    DATETIME      NOT NULL COMMENT '充值时间（pay_sub_account_journal.create_time）',
  synced_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '同步时间',
  UNIQUE KEY uk_recharge_id (recharge_id),
  INDEX idx_recharge_company (company_id),
  INDEX idx_recharge_employee (employee_id),
  INDEX idx_recharge_status (rpa_status),
  INDEX idx_recharge_create (create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
  COMMENT='充值明细本地同步表（加工自 gac_pay.pay_sub_account_journal）';

-- =====================================================================
-- 订单明细本地表：gac_pay.pay_sub_account_journal（主表，驱动粒度）
--                 + gac_order.order_info（按 order_id 分批索引回查显示字段）
--                 + 审批表 corporate_daily_audit_0610
--   由单应用 lifespan 每小时同步一次（启动时立即同步一次）
--   粒度=一笔“支付车费”流水：journal_id 唯一、order_id 非唯一（分次扣款）
--   仅取 sub_account_type=7 且 journal_desc='支付车费' 的打车扣款；退款、充值等不进本表
--   order_info 不做 status 过滤（等待费等所有状态都纳入），pay_time>=2026-01-01（全年）
--   公司归属由 tob_wallet_registry 按支付钱包 sub_account_id 冻结下发，不看 order_info 快照
--   审批三标志来自同库 corporate_daily_audit_0610，按 order_id 关联，无审计行默认 0
--   dept_id 暂存 user_company_dept_id，当前不下发前端
-- =====================================================================
DROP TABLE IF EXISTS tob_order_records;
CREATE TABLE tob_order_records (
  id               BIGINT        NOT NULL PRIMARY KEY AUTO_INCREMENT,
  journal_id       BIGINT        NOT NULL COMMENT '对应 pay_sub_account_journal.id，幂等同步用',
  order_id         BIGINT        NOT NULL COMMENT '对应 gac_order.order_info.order_id（非唯一）',
  company_id       VARCHAR(32)   NOT NULL COMMENT '公司 ID（由钱包注册表按支付钱包冻结下发，不再取 order_info.user_company_id）',
  dept_id          BIGINT        NOT NULL DEFAULT 0 COMMENT '部门 ID（user_company_dept_id，暂存不下发）',
  user_id          BIGINT        NOT NULL COMMENT '用户 ID（order_info.user_id）',
  driver_id        INT           DEFAULT NULL COMMENT '司机 ID（order_info.driver_id）',
  phone            VARCHAR(20)   NOT NULL DEFAULT '' COMMENT '乘客电话（order_info.user_phone）',
  start_city       VARCHAR(64)   NOT NULL DEFAULT '' COMMENT '起点城市编码',
  end_city         VARCHAR(64)   NOT NULL DEFAULT '' COMMENT '终点城市编码',
  start_address    VARCHAR(255)  NOT NULL DEFAULT '' COMMENT '起始详细地址（order_info.start_address）',
  end_address      VARCHAR(255)  NOT NULL DEFAULT '' COMMENT '终点详细地址（order_info.end_address）',
  car_type_name    VARCHAR(64)   NOT NULL DEFAULT '' COMMENT '车型（order_info.car_type_name）',
  car_number       VARCHAR(32)   NOT NULL DEFAULT '' COMMENT '车牌号（order_info.car_number）',
  car_model        VARCHAR(64)   NOT NULL DEFAULT '' COMMENT '品牌名称（按约定取 order_info.car_model）',
  amount           DECIMAL(20,2) NOT NULL DEFAULT 0.00 COMMENT '带符号打车扣款（负或0，展示取正）',
  distance         DECIMAL(8,2)  NOT NULL DEFAULT 0.00 COMMENT '行驶公里数（charge_distance，km）',
  audit_matched    TINYINT       NOT NULL DEFAULT 0 COMMENT '是否命中审批表：0-未命中（未审批，三态显示横杠），1-已命中',
  is_approved      TINYINT       NOT NULL DEFAULT 0 COMMENT '审批标志：0-未审批，1-已审批',
  is_violation     TINYINT       NOT NULL DEFAULT 0 COMMENT '合规标志：0-正常，1-违规',
  violation_solved TINYINT       NOT NULL DEFAULT 0 COMMENT '处理标志：0-未处理，1-已处理',
  order_create_time DATETIME     DEFAULT NULL COMMENT '下单时间（order_info.create_time）',
  pay_time         DATETIME      DEFAULT NULL COMMENT '支付时间（pay_sub_account_journal.create_time）',
  synced_at        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '同步时间',
  UNIQUE KEY uk_journal_id (journal_id),
  INDEX idx_order_company (company_id),
  INDEX idx_order_user (user_id),
  INDEX idx_order_order (order_id),
  INDEX idx_order_matched (audit_matched),
  INDEX idx_order_approved (is_approved),
  INDEX idx_order_violation (is_violation),
  INDEX idx_order_solved (violation_solved),
  INDEX idx_order_pay_time (pay_time),
  INDEX idx_order_order_time (order_create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
  COMMENT='订单明细本地同步表（加工自 order_info、pay_sub_account_journal 与 corporate_daily_audit_0610）';

-- 企业钱包 -> 公司冻结注册表：只增不改。员工换公司时源系统会生成新的 sub_account_id，
-- 旧钱包的归属永久保留，保证历史账单不被串到新公司。
CREATE TABLE IF NOT EXISTS tob_wallet_registry (
  id               BIGINT        NOT NULL PRIMARY KEY AUTO_INCREMENT,
  sub_account_id   BIGINT        NOT NULL COMMENT '企业支付子账户（pay_sub_account_journal.sub_account_id）',
  company_id       VARCHAR(32)   NOT NULL COMMENT '冻结归属公司 ID',
  source           VARCHAR(20)   NOT NULL COMMENT '归属来源：dominant-钱包内主导公司，current-当前 user_company 兜底',
  first_seen_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次注册时间',
  UNIQUE KEY uk_wallet_sub_account (sub_account_id),
  INDEX idx_wallet_company (company_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
  COMMENT='企业钱包到公司的冻结归属注册表（只增不改）';
