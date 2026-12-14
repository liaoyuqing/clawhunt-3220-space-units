# 空间单元增删改查接口（S2-SPACE-004）

会员空间平台的「空间单元」主数据服务：单元列表筛选分页、新建、部分更新、停用与软删除，
并在每次读取时实时计算每个单元的**占用 / 空置工位数**。写操作仅限运营主管与招商负责人，
普通员工只读，会员端（member）不可访问。

- 技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2.0 / Alembic / PostgreSQL 16（测试亦可跑 SQLite）
- 业务主键：UUID；所有业务表带 `org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）
- 占用数不落冗余列：由生效租约（`space_unit_lease`）在查询时聚合，租约变化立即反映
- 无任何外部服务依赖：测试默认使用内存 SQLite，离线可跑

## 目录结构

```
app/                 FastAPI 应用（api / service / models / occupancy / iam / schemas / errors）
migrations/          Alembic 迁移（0001_initial 建 space_unit 与 space_unit_lease）
tests/               pytest 用例：AC1 停用保护、AC2 占用计算、AC3 权限、CRUD、列表筛选
scripts/             可独立运行的验收脚本（19 项 AC 断言、PG 约束验证）
docs/api.md          接口契约（请求/响应/错误码）
docs/checks/         本机实跑日志（pytest、alembic、验收脚本）
conftest.py          测试夹具与样例数据（6 个单元 / 6 条租约）
```

## 快速开始（离线，默认 SQLite）

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q          # 期望：50 passed，EXIT=0
python -m uvicorn app.main:app --port 8000   # OpenAPI: /docs
```

不启动数据库也能跑完整用例：`conftest.py` 默认建内存 SQLite，用例之间清表隔离。

## 使用 PostgreSQL 16

数据库连接只从环境变量读取，仓库内不含任何口令或真实地址：

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://<user>:<password>@<host>:<port>/<database>'
python -m alembic upgrade head                 # 建表 + CHECK + 部分唯一索引
python scripts/verify_pg_constraints.py        # 期望：4 checks, 4 passed
python scripts/demo_acceptance.py              # 期望：19 checks, 19 passed
$env:TEST_DATABASE_URL = $env:DATABASE_URL
python -m pytest -q                            # 期望：50 passed（同一套用例跑在 PG 上）
python -m alembic downgrade base               # 可选：回滚
```

`scripts/demo_acceptance.py` 直接用 ASGI TestClient 打接口，逐条打印 `expected / actual / PASS`，
可脱离 pytest 单独作为验收演示；`scripts/verify_pg_constraints.py` 用原生 SQL 证明
`CHECK (unit_type IN (...))` 与部分唯一索引 `WHERE deleted_at IS NULL` 在真实 PG 上生效。

## 认证与权限（S2-IAM 接口桩）

网关透传以下请求头，应用内 `app/iam.py` 作为 S2-IAM 的接口桩解析身份：

| 请求头 | 含义 |
| --- | --- |
| `X-Actor-Id` | 操作人 ID |
| `X-Actor-Org-Id` | 所属组织（UUID），跨组织数据不可见 |
| `X-Actor-Roles` | 逗号分隔角色：`ops_supervisor` / `leasing_lead` / `employee` / `member` |
| `X-Actor-Site-Ids` | 可选，限定可见站点（缺省=组织内全部站点） |

| 场景 | 结果 |
| --- | --- |
| 缺少或非法身份头 | `401 unauthenticated` |
| `employee` 读列表/详情 | `200` |
| `employee` 调 POST / PATCH / 停用 / DELETE | `403 read_only_role` |
| `member` 访问任意接口 | `403 member_portal_not_allowed` |
| `ops_supervisor`、`leasing_lead` 写操作 | 允许；仅限本站点范围 |

## 验收标准（AC）覆盖

### AC1 有有效租约的单元不可停用 → 409

`tests/test_ac1_deactivate.py`（9 个用例）+ `scripts/demo_acceptance.py` 的 AC1.1–AC1.6：

- 生效租约（`status=active` 且 `starts_on <= 今天 <= ends_on` 且未软删）存在时，停用 / DELETE / PATCH 置 `inactive` 一律 409，
  错误码 `unit_has_active_lease`，`details` 带 `effective_leases` 与 `occupied_workstations`；
- 租约到期、租约 `ended`、租约软删、无租约 → 停用 200；重复停用 409 `unit_already_inactive`；
- 断言单元状态在 409 后仍为 `active`，且判定只读数据库事实而非请求体。

```powershell
python -m pytest -q tests/test_ac1_deactivate.py   # 9 passed
```

### AC2 列表返回的占用 / 空置工位数与样例一致

`tests/test_ac2_occupancy.py`（7 个用例）+ demo AC2.1–AC2.5。样例（`conftest.py` 的 `SAMPLE_EXPECTED`）：

| 单元 | 楼层 | 类型 | 容量 | 租约情况 | 占用 | 空置 |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | 3 | office | 12 | 生效 8 座 | 8 | 4 |
| A02 | 3 | office | 10 | 已结束租约 6 座 | 0 | 10 |
| A03 | 3 | meeting | 4 | 两条生效租约 2+2 | 4 | 0 |
| B01 | 5 | open_desk | 20 | 生效 5 座 | 5 | 15 |
| B02 | 5 | studio | 6 | 租约超期（2020 年结束） | 0 | 6 |
| B03 | 5 | office | 8 | 无租约、已停用 | 0 | 8 |

另外覆盖：租约变更后重新计算、超订时空置钳制为 0 且 `overbooked=true`、未开始租约不计、
软删租约不计、他单元租约不串户、多条生效租约求和。

```powershell
python -m pytest -q tests/test_ac2_occupancy.py    # 7 passed
```

### AC3 只读角色调用写接口 → 403

`tests/test_ac3_permissions.py`（14 个用例）+ demo AC3.1–AC3.8：员工 POST/PATCH/停用/DELETE 全部 403 `read_only_role`，
但读列表与详情 200；会员端读也 403 `member_portal_not_allowed`；运营主管可建、招商负责人可改可删（空置单元）；
身份缺失 401、未知角色 403、站点范围外 403 `site_out_of_scope`。

```powershell
python -m pytest -q tests/test_ac3_permissions.py  # 14 passed
```

### 接口完整性

`tests/test_crud.py`（10 个用例）与 `tests/test_list_filters.py`（10 个用例）：创建返回 201 与默认值、
编号冲突 409、软删后编号可复用、PATCH 为部分更新且容量不得低于占用（409 `capacity_below_occupied`）、
未知单元 404、字段校验 422、楼层/类型/状态筛选与组合、分页切片、`floor_no`+`unit_no` 排序、
软删后列表与详情均不可见、跨组织不可见、OpenAPI 契约存在。

## 数据模型

- `space_unit`：`id`(UUID) / `org_id` / `site_id` / `unit_no` / `floor_no` / `unit_type` / `status` /
  `capacity_workstations` / `area_sqm` / `notes` + 审计列；`CHECK` 约束枚举取值；
  部分唯一索引 `uq_space_unit_live_no (org_id, site_id, unit_no) WHERE deleted_at IS NULL`。
- `space_unit_lease`：`id` / `org_id` / `site_id` / `unit_id`(FK) / `lease_no` / `tenant_name` / `status` /
  `seats` / `starts_on` / `ends_on` + 审计列；`CHECK seats > 0`、日期区间合法。
- 删除一律软删（写 `deleted_at`），列表、详情、占用统计、唯一性判断都排除已软删行。

## 实跑证据（docs/checks）

| 日志 | 命令 | 结果 |
| --- | --- | --- |
| `pytest-sqlite.log` | `python -m pytest -q`（SQLite） | 50 passed，EXIT=0 |
| `demo-acceptance-sqlite.log` | `python scripts/demo_acceptance.py`（SQLite） | 19 checks, 19 passed，EXIT=0 |
| `pytest-pg16.log` | `TEST_DATABASE_URL=... python -m pytest -q`（PG 16.16） | 50 passed，EXIT=0 |
| `demo-acceptance-pg16.log` | `python scripts/demo_acceptance.py`（PG） | 19 checks, 19 passed，EXIT=0 |
| `pg-constraints.log` | `python scripts/verify_pg_constraints.py` | 4 checks, 4 passed，EXIT=0 |
| `alembic-upgrade-pg16.log` | `python -m alembic upgrade head` | EXIT=0 |
| `alembic-downgrade-pg16.log` | `python -m alembic downgrade base` | EXIT=0 |

## 说明

- 样例中的租户名、人员 ID 均为虚构数据；仓库不含任何真实凭据、内网地址或生产数据。
- 占用数按 UTC 当日计算生效区间，边界含首尾两天；容量与占用不一致时以租约求和为准并标记 `overbooked`。