# 接口契约：/api/space/units

所有接口均需 S2-IAM 透传身份头（见 README「认证与权限」）。响应为 `application/json`；
错误统一为 `{"error": {"code": str, "message": str, "details": object|null}}`。

通用错误：

| HTTP | code | 场景 |
| --- | --- | --- |
| 401 | `unauthenticated` | 缺少/非法身份头 |
| 403 | `read_only_role` | 只读角色调用写接口 |
| 403 | `member_portal_not_allowed` | 会员端访问管理接口 |
| 403 | `site_out_of_scope` | 操作者站点范围外 |
| 404 | `unit_not_found` | 单元不存在或已软删 |
| 409 | `unit_has_active_lease` | AC1：存在有效租约仍要停用/删除 |
| 409 | `unit_already_inactive` | 对已停用单元再次停用 |
| 409 | `unit_no_conflict` | 同站点下编号与在用单元重复 |
| 409 | `capacity_below_occupied` | PATCH 容量低于当前占用 |
| 422 | `validation_error` | 字段校验失败（FastAPI 标准结构） |

## 单元对象 UnitOut

```json
{
  "id": "6f0c1a2e-6d7b-4a94-9f0e-3f7a1b2c3d4e",
  "org_id": "0f1e2d3c-4b5a-6978-8695-a4b3c2d1e0f1",
  "site_id": "1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f801",
  "unit_no": "A01",
  "floor_no": 3,
  "unit_type": "office",
  "status": "active",
  "capacity_workstations": 12,
  "occupied_workstations": 8,
  "vacant_workstations": 4,
  "overbooked": false,
  "area_sqm": 60,
  "notes": null,
  "created_at": "2026-12-01T02:00:00Z",
  "created_by": "emp-ops-01",
  "updated_at": "2026-12-01T02:00:00Z",
  "deleted_at": null
}
```

`occupied_workstations` 与 `vacant_workstations` 每次请求实时计算：
汇总该单元**生效租约**（`status=active`、`deleted_at IS NULL`、`starts_on <= UTC 今日 <= ends_on`）的 `seats`；
`vacant = max(0, capacity - occupied)`，`overbooked = occupied > capacity`。占用数据不落库。

## GET /api/space/units

查询参数（全部可选）：

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `floor` | int | - | 楼层，-5..200 |
| `unit_type` | enum | - | `office` / `meeting` / `open_desk` / `studio` |
| `status` | enum | - | `active` / `inactive` |
| `page` | int | 1 | 页码，从 1 开始 |
| `page_size` | int | 20 | 1..100 |

仅返回未软删、且在操作者组织与站点范围内的单元，按 `floor_no, unit_no` 升序。

```json
{
  "items": [ { "unit_no": "A01", "occupied_workstations": 8, "vacant_workstations": 4 } ],
  "page": 1,
  "page_size": 20,
  "total": 6,
  "total_pages": 1
}
```

## POST /api/space/units

写角色：`ops_supervisor`、`leasing_lead`。成功 `201`，响应为 UnitOut（新单元占用为 0）。

```json
{
  "site_id": "1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f801",
  "unit_no": "C01",
  "floor_no": 6,
  "unit_type": "office",
  "capacity_workstations": 10,
  "area_sqm": 55,
  "notes": "朝南"
}
```

字段约束：`unit_no` 2–32 位，字母数字开头，允许 `- _`；`capacity_workstations` 0..10000；
未知字段被拒绝（`extra=forbid`）。同一 `(org_id, site_id, unit_no)` 下已有未软删单元时 `409 unit_no_conflict`。

## GET /api/space/units/{unit_id}

读角色即可；返回单个 UnitOut，含实时占用。不存在/已软删/跨组织/跨站点 → `404 unit_not_found`。

## PATCH /api/space/units/{unit_id}

写角色；部分更新，只改传入字段。`unit_no`、`floor_no`、`unit_type`、`status`、`capacity_workstations`、`area_sqm`、`notes` 均可选。

业务校验：

- 新容量小于当前占用 → `409 capacity_below_occupied`（details 带 `occupied_workstations`）；
- `status` 置 `inactive` 时按 AC1 校验有效租约 → `409 unit_has_active_lease`；
- `unit_no` 改为同站点在用编号 → `409 unit_no_conflict`。

## POST /api/space/units/{unit_id}/deactivate

写角色；停用单元（`status=inactive`）。**AC1**：存在有效租约时 `409 unit_has_active_lease`，
`details.effective_leases` 为冲突租约条数，`details.occupied_workstations` 为其座位合计（即当前占用）；
单元状态保持不变。已停用 → `409 unit_already_inactive`。

```json
{
  "error": {
    "code": "unit_has_active_lease",
    "message": "Unit has effective leases and cannot be deactivated.",
    "details": {
      "unit_id": "...",
      "effective_leases": 1,
      "occupied_workstations": 8
    }
  }
}
```

## DELETE /api/space/units/{unit_id}

写角色；软删除（写 `deleted_at`，`created_by` 保留），成功 `200` 返回被删 UnitOut。
AC1 同样生效：有效租约存在 → `409 unit_has_active_lease`。软删后编号可在同站点复用（部分唯一索引只约束未删行）。