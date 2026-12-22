# The All Tasks "View" button — verified source trace

Deliverable 1. Traced in the repository at commit `5297d380`, then confirmed against live
data: 37 of 37 tasks retrieved, 0 failures.

---

## 1. Button → component → API → view

```
TASKS → All Tasks            /management/lod-tasks
  │
  │  features/lod/columns.tsx:927-935
  │    <Button variant="outline" onClick={() => onViewDetails(row.original)}
  │            data-testid={`view-details-${row.original.id}`}>View</Button>
  ▼
  │  features/lod/admin/LodAllTasksPage.tsx:125
  │    onViewDetails: (row) => setViewTask(row.id)
  ▼
  │  LodAllTasksPage.tsx:353
  │    <TaskDetailDialog taskId={viewTask} onClose={...} />
  ▼
  │  features/lod/TaskDetailDialog.tsx:53-57
  │    useQuery({ queryKey: ["lod","task",taskId], queryFn: () => lodApi.task(taskId) })
  ▼
  │  api/endpoints.ts:1553
  │    task: (id) => apiRequest(`/lod/tasks/${id}`)
  ▼
  │  apps/lod/api/urls.py:169
  │    path("lod/tasks/<int:pk>", TaskDetailView.as_view(), name="lod-task-detail")
  ▼
     apps/lod/api/workflow_views.py:533  TaskDetailView.get()
```

**The endpoint is `GET /api/v1/lod/tasks/{id}`.** The source comment is explicit about what
the button is for:

> *"**View** is read-only evidence and reuses the existing task dialog: the action plan, the
> listing snapshot, What Changed, the verification timeline and the task's exceptions. It
> duplicates no snapshot, diff or performance engine — it opens the one that already exists."*

### Access

- `permission_classes = [IsAuthenticatedWithCurrentPassword]`
- `_task_for()` (workflow_views.py:217) allows another person's task when
  `ownership.may_view_all_pools(user)` is true. Our account is **ADMIN**, so every task is
  readable, and the response sets `read_only: true`.
- Not found and not permitted both raise without distinguishing which — *"Never 404-vs-403
  leaks which."*

---

## 2. Is this already in `GET /lod/admin/tasks`?

**No.** Answering requirement 4 of Phase 1 directly:

| | All Tasks list | View detail |
|---|---|---|
| Task fields | fewer | **65** |
| `diff` (before/after) | absent | **present** |
| `verification` timeline | partial | **present** |
| `checklist` | absent | present |
| `baseline` provenance | absent | present |
| `exceptions` | absent | present |
| `started_at`, `completion_summary`, `actions_taken`, `no_change_explanation`, `carry_history` | absent | **present** |

The list view is the right source for *which tasks exist*; the detail view is the only source
for *what was actually done*. Both are used: one list call, then one detail call per task.

**No new endpoint was built, and none is needed.**

---

## 3. The 13 sections the View payload returns

Confirmed live on task 1351.

| Section | What it carries |
|---|---|
| `task` | 65 fields, `LodTaskDetailSerializer` |
| `diff` | **the before/after evidence** — see §4 |
| `checklist` | `ready`, `missing[]` — server-authored, the dialog cannot disagree with it |
| `observations` | scheduled performance observations |
| `read_only` | `assignee_id != request.user.id` |
| `baseline` | `captured`, `lifecycle`, `captured_at`, `for_workday` |
| `action_plan` | the playbook for the matched segment, or `available: false` with a reason |
| `listing` | current listing view, stage, fallback flag, baseline/after presence |
| `pre_work_change` | did the listing move between selection and start — excluded from the worker's own diff |
| `verification` | outcome, checks, observations, window, `not_verifiable_fields` |
| `exceptions` | the worker's own explanation for a missed deadline, rejections kept in full |
| `hold_request_pending` / `cancel_request_pending` | a request awaiting an administrator |

---

## 4. `diff` — the only automated evidence that exists

```
diff
├── available              bool
├── comparable             bool          + note when false
├── material_changes       int
├── business_state_changes int
├── no_changes             bool
├── before_provenance      e.g. "snapshot"
├── after_provenance       e.g. "snapshot"
├── fields[12]             field, label, state, before, after, is_configuration, details
└── variations[]           sku, state, is_configuration
```

`state` values observed live: `unchanged`, `changed`, `missing` (lowercase).

The 12 compared fields: `title`, `subtitle`, `category`, `price`, `currency`,
`description_text`, `images`, `item_specifics`, `shipping`, `returns`, `promotion`,
`quantity_available`.

Only the **permanent** pair is returned. The source is explicit:

> *"The PERMANENT pair is the completed-work evidence. A task still being worked has only a
> temporary baseline, and showing that as a before/after result would be the exact claim this
> lifecycle exists to stop."*

So a task in progress has **no** before/after by design. That is correct behaviour, not a gap.

### Fields the Dashboard itself declares unverifiable

`verification.not_verifiable_fields` returned `["shipping", "dispatch", "returns",
"promotion"]` on every Optimization task. Work in those four areas **cannot** be
automatically confirmed, whatever the worker did.

---

## 5. Field mapping into the workbook

| Workbook column | View payload path | Status |
|---|---|---|
| Task ID | `task.id` | VERIFIED |
| Employee | `task.assignee_name` | VERIFIED — display only |
| Employee Key | `task.assignee` | VERIFIED — **the join key** |
| Task Type | `task.work_type_label` | VERIFIED |
| Listing ID / SKU | `task.source_item_id` → `source_sku` → `published_listing_id` | VERIFIED |
| Account | `task.account` + `task.marketplace_name` | VERIFIED |
| **Assignment Created At** | `lod_task.created_at` | **NO SOURCE — absent from both serializers** |
| Assigned Deadline | `task.due_at` | VERIFIED — frozen at creation |
| Instruction | `task.instruction` | VERIFIED — empty on 24 of 37 tasks |
| Task State | `task.state` | VERIFIED |
| Assignment Source | `task.assignment_source_label` | VERIFIED |
| Started At | `task.started_at` | VERIFIED — detail only |
| Work Submitted At | `task.work_submitted_at` | VERIFIED |
| Completed At | `task.completed_at` | VERIFIED |
| Time Spent | `task.time_spent_minutes` | VERIFIED |
| Actual work performed | `task.completion_summary`, `task.actions_taken` | VERIFIED — worker's own words |
| Field Changed | `diff.fields[].field` where state ≠ unchanged | VERIFIED |
| Before / After | `diff.fields[].before` / `.after` | VERIFIED |
| Verification Outcome | `task.verification_outcome` | VERIFIED |
| Verified At | `task.verified_at` | VERIFIED |
| Verification Checks | `verification.checks`, `.observations` | VERIFIED |
| Deadline Outcome | `task.deadline_outcome` | VERIFIED — **carried, never recomputed** |
| Exceptions | `exceptions[]` | VERIFIED — 0 filed today |
| Proof URL | `task.listing_url` | VERIFIED |
| **EOD Submitted At** | — | **NO SOURCE — no such event exists** |
| **EOD Status** | — | **NO SOURCE** |
| **Submitted by 17:45?** | — | **NO SOURCE** |

### The one gap needing Dilaikshan

`lod_task.created_at` exists in the database (`workflow_models.py:528`) but is in neither
`LodTaskSerializer` nor `LodTaskDetailSerializer`. The nearest available proxy is
`task.original_workday`, which gives the day but not the time. The workbook writes
`NO SOURCE: lod_task.created_at is not exposed by the API` rather than guessing.

Without it, "was this assigned before 09:00?" cannot be answered from the API. `carry_count`
and `original_workday` answer the weaker question "was this carried over from an earlier day?"

---

## 6. What the live data proved about the mapping

**A task can be `COMPLETED`, `ON_TIME` and `CHANGE_DETECTED` while the assigned instruction
was not carried out.**

An Optimization task from the 03 December workday (task id withheld here; the row is
in the generated workbook, which is not committed):

| | |
|---|---|
| instruction | `"title and images"` |
| `title` | **unchanged** |
| `images` | **unchanged** |
| `item_specifics` | **changed** |
| `material_changes` | 1 |
| `verification_outcome` | `CHANGE_DETECTED` |
| `deadline_outcome` | `ON_TIME` |

The verification engine asks *"did any monitored field move?"* It never asks *"did the
requested field move?"* Nothing in the Dashboard compares the instruction against the
activity — which is exactly why requirement 5 of Phase 3 says a `CHANGE_DETECTED` result
establishes that a monitored field changed, not that the instructions were fulfilled.

This workbook adds that comparison. It routes the result to **REVIEW**, never to a failure:
the matching is heuristic, the instruction may have been written loosely, and an
administrator may have agreed to the change. It raises the question; a person answers it.
