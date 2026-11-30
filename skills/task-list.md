---
name: task-list
description: Create and maintain a Markdown task registry with a TASK-LIST.md entry point, component records, permanent task IDs, and evidence-based status. Use when asked to show, add, plan, organize, start, pause, or update tracked project tasks and their acceptance or release records.
---

# Task List

Maintain a portable task registry for plugins, applications, scripts, infrastructure, documentation, or other project components. Keep the root list easy to scan and each task's detailed requirements in one authoritative record.

This is a self-contained skill source. It can be read directly from `skills/task-list.md`. For discovery by a skill loader, copy it into that loader's skill directory as `task-list/SKILL.md`; saving the source alone does not install it.

## Discover the project's conventions

Read applicable `AGENTS.md` instructions, `TASK-LIST.md`, and the relevant linked component records before editing. Inspect existing status, acceptance, and release conventions rather than assuming them from another project.

- Reuse existing file locations, task IDs, legacy aliases, and component ownership. Preserve or explicitly state whether source paths are repository-relative or component-relative.
- If a registry is absent, create `TASK-LIST.md` and the component file needed for the request. Avoid empty files for hypothetical components.
- Put component task files near their code or in the project's established documentation directory. Use relative Markdown links and backlinks to the root index. Wrap link destinations containing spaces in angle brackets.
- For read-only requests such as “show task list,” report from the files without reorganizing them.
- If the task is missing or a reference is ambiguous, inspect the registry and relevant conversation context; ask only when the intended task cannot be resolved.

## Registry structure

Use the following shape when introducing this convention; names and locations are examples, not required project directories:

```text
TASK-LIST.md                  Entry point: components, task index, conventions
development/Example/Example.md  Component requirements, evidence, and history
scripts/bash-script.md        Script-related tasks
infrastructure/Infrastructure.md  Infrastructure tasks
```

Keep one detailed canonical record per task. The root index and optional component summary tables contain links and concise current status, not duplicate requirements. Cross-link related tasks and evidence documents. Use separate linked tasks when work has independent ownership or acceptance.

Use stable explicit anchors before task headings:

```html
<a id="task-0123456789"></a>
```

The link fragment is the lowercase ID alone, independent of the title. Keep this anchor when renaming a heading. When moving a record, update references and retain a short forwarding link at an old published location when needed.

## Permanent identity

For new registries, use `TASK-` followed by **10 random lowercase hexadecimal characters**. Generate a candidate once, for example:

```bash
python3 -c 'import secrets; print("TASK-" + secrets.token_hex(5))'
```

Search the root index, all registered component files, and archived task records for a collision before assignment; regenerate on collision. Recheck before writing when others are editing the registry. Multiple links to one task are expected; multiple canonical definitions of one ID are not.

- IDs are identifiers, not content hashes or Git commit hashes. Do not recalculate them after edits or moves, and never reuse retired IDs.
- Retain an established ID format in an existing project unless migration is requested.
- Resolve a short ID prefix only if it matches exactly one distinct registered ID, including completed and on-hold tasks. Ask for the full ID when multiple tasks match; report no match instead of guessing.
- Preserve existing numeric references as legacy aliases. New tasks use permanent IDs. Display numbering, historical feature numbers, and application/menu option numbers do not create aliases.
- Store verified implementation commit SHAs separately. One task can span multiple commits, and one commit can reference multiple tasks. Do not attribute the current branch HEAD to a task without evidence.

## Handle the request

| Request | Action |
| --- | --- |
| Show/list tasks | Read the index and relevant current records. Show full ID, title, component, and status; include pending acceptance and blockers. Group long lists by status/component. Include approved and on-hold work unless the user asks for only pending tasks. |
| Add/plan/investigate | Search for an existing task first. Extend it for the same outcome, or create a new record and index entry. Record scope, intended result, acceptance criteria, and unresolved dependencies. Do only the planning or investigation requested. |
| Start/execute an ID | Resolve its canonical record, read dependencies and current status, then carry out the authorized work. Record implementation and actual validation evidence as work progresses. Updating the status alone does not execute a task. |
| Add a requirement | Preserve the task's ID and previous evidence. Record the new requirement and its pending state; earlier approval does not validate the addition. |
| Tested and approved | Record the user's approval, date, and stated scope. Keep untested environments and outstanding substeps explicit. Do not invent which checks the user performed. |
| Keep as RC | Record task acceptance separately from the component release channel; an approved task can remain in an RC. |
| Promote to Stable | Follow the component's release policy and the scope of the user's promotion request. Record the version and actual release evidence. A task-list edit alone does not build, publish, or deploy a release. |
| Hold/resume | Preserve the record and reason. Resume held work only when the user's request covers that task; “continue remaining tasks” does not silently resume held items. |
| Reorganize | Move records without changing their meaning or IDs. Update links, aliases, and summaries while retaining approvals, limitations, and historical evidence. |

When a user selects a displayed number, resolve it against the numbered list they were shown or the documented legacy mapping, not a reordered index or a menu number. Ask if those interpretations conflict.

## Status, evidence, and releases

Keep these facts distinct: implementation progress, validation coverage, user acceptance, and release state. A concise status can combine them, for example: “Implemented in v1.2.0-rc.1; isolated tests passed; production acceptance pending.”

Use the project's existing vocabulary. For a new registry, practical states include **Planned**, **In progress**, **Implemented—validation pending**, **Tested and approved**, **Blocked**, and **On hold**. Record a concrete dependency for Blocked and an explicit pause for On hold. Do not assign new dates or outcomes to old evidence.

- Record checks actually run, their environment and result, and remaining limitations. Distinguish source inspection, fixtures, isolated integration tests, and live testing.
- If an implemented task gains new scope, describe the approved part and pending addition separately. Split out a new task when the addition has an independent outcome.
- Keep historical release records as recorded. Maintain a clear current summary using later explicit decisions and evidence. Section headings such as “Planned work” can be stale; do not infer status from placement alone. Correct stale current summaries; do not rewrite old evidence to claim later success.
- Scope release rules to their component. Reuse an active RC across edits when that is the project's policy; do not introduce a version bump for every task by default. Preserve approved release artifacts according to that policy.
- Do not infer Stable promotion from “tested and approved” when a component requires a separate promotion request. Conversely, act on an explicit promotion request without asking for the same authorization again.
- A documentation reorganization does not approve, reopen, implement, or release work. References to old requirements are context, not instructions to execute unrelated tasks.

## Minimal templates

Replace the example ID, names, dates, and paths with actual project values. Omit optional fields that add no useful information.

Root `TASK-LIST.md`:

```markdown
# Task list

Entry point for current tasks. Details and evidence live in the component records.

## Components

| Component | Canonical task file | Scope |
| --- | --- | --- |
| Example | [Example.md](development/Example/Example.md) | Application features |

## Task index

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-0123456789](development/Example/Example.md#task-0123456789) | — | Export records | Planned |
```

Component task file:

```markdown
# Example — Tasks

[All project tasks](../../TASK-LIST.md)

Scope: application features. Source paths in backticks are repository-relative.

<a id="task-0123456789"></a>

### TASK-0123456789 — Export records

**Added:** YYYY-MM-DD
**Current status:** Planned
**Legacy reference:** None

**Goal and scope:** Export the user's selected records as CSV.

**Requirements:** Respect selected filters and preserve field values.

**Acceptance:** Exported rows match the selection; empty results and quoted fields work.

**Dependencies / remaining work:** Confirm the required export columns.

**Validation:** Not run.
**User acceptance:** Pending.
```

Add implementation notes, artifact paths, release versions, verified commit references, and dated decisions when evidence exists. Link lengthy test reports instead of copying them.

## Check and report the update

After edits, verify that each task has one canonical definition; IDs and legacy aliases remain stable; index links and anchors resolve; and current summaries agree with canonical status. A broad reorganization also needs a before/after check that no task, acceptance record, or limitation was lost.

Review only the changed files for unintended edits and Markdown problems. Task-list maintenance does not require application builds or runtime tests. Do not claim a CLI resolver or automated validator exists unless one is actually present.

Report the affected task IDs, status changes, and clickable file locations. When asked for Git commands, scope them to the intended files and include relevant task IDs in suggested commit messages. Creating or maintaining this registry does not itself commit or push changes.
