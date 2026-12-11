# ATM Task List

Entry point for current tasks. Detailed requirements, evidence and acceptance live
in one canonical component record per permanent ID. Generated from
`skills/task-list.md` on 2026-11-30 (patch v0.0.1-L8.1). Maintenance now uses the
globally installed `atomy-task-list` skill. The index is at the repository root;
component details remain private local files in `internal-docs/`, unavailable
from a public GitHub checkout. Implementation update: 2026-12-11, v0.0.1-L9.

## Current State

- Active development branch: `v0.0.1`; runtime/plugin versions unchanged.
- Git / Git LFS plugin v0.0.1-L9: implemented; automated checks passed, human acceptance Pending.
- Docker Engine correction v0.0.1-L8: **Stable; tested and approved** on 2026-11-30.
- Native Linux amd64 CORE milestone: **Complete / Stable**; this is v0.0.2 history.
- Native plugin milestone: **13/16 original plugins**; remaining migration **Pending,
  paused by user**. AI preview is not production cutover. Legacy Secrets was added
  later and is not included in that historical denominator.
- Main dashboard redesign and legacy arrow navigation remain **Pending**.
- Other-platform runtime acceptance and release publication remain separate.
- Current task status below supersedes stale Pending/In Progress text in dated
  historical entries. Approval applies only to its reported scope.

## Components

| Component | Canonical records | Scope |
| --- | --- | --- |
| Legacy Docker | [legacy-docker.md](internal-docs/tasks/legacy-docker.md) | Engine, Desktop, sign-in and image archives |
| Legacy Backup & Restore | [legacy-backup.md](internal-docs/tasks/legacy-backup.md) | User/Apps/VS Code backups and Codex repair |
| Legacy Brave | [legacy-brave.md](internal-docs/tasks/legacy-brave.md) | Full/profile bookmarks backup and dry-run safety |
| Legacy Secrets | [legacy-secrets.md](internal-docs/tasks/legacy-secrets.md) | ATM and Default Flatpak modes |
| Legacy CORE | [legacy-core.md](internal-docs/tasks/legacy-core.md) | Catalog, ordering and branch-pinned updates |
| Git (Planned) | [git.md](internal-docs/tasks/git.md) | Git LFS install/remove plan |
| Other Legacy Plugins | [legacy-applications.md](internal-docs/tasks/legacy-applications.md) | Outstanding acceptance for existing app workflows |
| Localization | [localization.md](internal-docs/tasks/localization.md) | Legacy review and native translations |
| Native CORE | [native-core.md](internal-docs/tasks/native-core.md) | Accepted Linux milestone and remaining trust policy |
| Native Plugins | [native-plugins.md](internal-docs/tasks/native-plugins.md) | Sequential migration and per-plugin boundaries |
| Platforms And Releases | [platforms-releases.md](internal-docs/tasks/platforms-releases.md) | Windows plan, real hosts, signing/publication boundaries |
| Build Manager | [build-manager.md](internal-docs/tasks/build-manager.md) | Terminal/Wails, effects, assets and human packages |
| Deferred Design | [design.md](internal-docs/tasks/design.md) | Main dashboard and legacy arrow-key navigation |
| Task Registry | [registry.md](internal-docs/tasks/registry.md) | Registry maintenance and unresolved historical proposals |

## Task Index

### Legacy Docker

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-c35ba7b51b](internal-docs/tasks/legacy-docker.md#task-c35ba7b51b) | v0.0.1-L8 | Correct Docker Engine APT base detection | Stable; tested and approved |
| [TASK-6fe0a6dd75](internal-docs/tasks/legacy-docker.md#task-6fe0a6dd75) | v14.3 | Desktop release picker and complete uninstall | Implemented; human acceptance Pending |
| [TASK-9da75ee539](internal-docs/tasks/legacy-docker.md#task-9da75ee539) | v14.4 | Docker shutdown and sign-in prerequisites | Implemented; human acceptance Pending |
| [TASK-6f6431dc72](internal-docs/tasks/legacy-docker.md#task-6f6431dc72) | v14.5 | Export and restore Docker image archives | Implemented; human acceptance Pending |

### Legacy Backup & Restore

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-fb363aed1f](internal-docs/tasks/legacy-backup.md#task-fb363aed1f) | v22, v22.1, v22.1.1 | User snapshots and mounted backup destinations | Implemented; human acceptance Pending |
| [TASK-d3bc81ee28](internal-docs/tasks/legacy-backup.md#task-d3bc81ee28) | v0.0.1-L2 | Back up the complete Apps directory | Stable for tested backup flow |
| [TASK-1bcbf0dd6c](internal-docs/tasks/legacy-backup.md#task-1bcbf0dd6c) | v0.0.1-L2.1 | Apps preflight and application-close guidance | Implemented; human acceptance Pending |
| [TASK-9b97575d7d](internal-docs/tasks/legacy-backup.md#task-9b97575d7d) | v0.0.1-L7, v0.0.1-L7.4 | Full VS Code backup and automated cross-user restore | Implemented; automated restore acceptance Pending |
| [TASK-87363a6090](internal-docs/tasks/legacy-backup.md#task-87363a6090) | v0.0.1-L7.1, v0.0.1-L7.2, v0.0.1-L7.3 | Repair restored Codex history path metadata | Stable for tested cross-user repair |

### Legacy Brave

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-9da5fa73a4](internal-docs/tasks/legacy-brave.md#task-9da5fa73a4) | v0.0.1-L1 | Full Brave backup across installation types | Implemented; human acceptance Pending |
| [TASK-d8bbe46d3c](internal-docs/tasks/legacy-brave.md#task-d8bbe46d3c) | v19 | Bookmarks backup for every profile | Implemented; human acceptance Pending |
| [TASK-32a86192ce](internal-docs/tasks/legacy-brave.md#task-32a86192ce) | None | Prevent launcher side effects during dry-run status | Pending; fix not evidenced |

### Legacy Secrets

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-4d466473ed](internal-docs/tasks/legacy-secrets.md#task-4d466473ed) | v0.0.1-L6, v0.0.1-L6.1 | ATM and Default Flatpak installation modes | Implemented; human acceptance Pending |

### Legacy CORE

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-0d36c7d68a](internal-docs/tasks/legacy-core.md#task-0d36c7d68a) | v23, v26, v0.0.1-L3, v0.0.1-L5 | Independent updates pinned to legacy branch | Implemented; online/update acceptance Pending |
| [TASK-05e2baa796](internal-docs/tasks/legacy-core.md#task-05e2baa796) | v0.0.1-L6.2 | Preserve plugin-update failure diagnostics | Implemented; human retry Pending |
| [TASK-5057e6649e](internal-docs/tasks/legacy-core.md#task-5057e6649e) | v20 | Official plugin search and download menu | Implemented; human acceptance Pending |
| [TASK-58b1604509](internal-docs/tasks/legacy-core.md#task-58b1604509) | v20.1 | Plugin A-Z and Z-A ordering | Implemented; human acceptance Pending |

### Git (Planned)

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-33d87392a7](internal-docs/tasks/git.md#task-33d87392a7) | None | Git plugin: Git LFS Install / Remove | Implemented; automated checks passed; human acceptance Pending |

### Other Legacy Plugins

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-2a0a6a71e4](internal-docs/tasks/legacy-applications.md#task-2a0a6a71e4) | v17.2, v17.3, v17.4 | Legacy Node detection, destination and active version | Implemented; remaining workflow acceptance Pending |
| [TASK-7ec4be3839](internal-docs/tasks/legacy-applications.md#task-7ec4be3839) | v11.1, v11.2 | Legacy Go release and version-switch menus | Implemented; human acceptance Pending |
| [TASK-0813ea1c7f](internal-docs/tasks/legacy-applications.md#task-0813ea1c7f) | v25, v25.1 | Legacy REA lifecycle and detection without PATH | Implemented; user acceptance Pending |
| [TASK-4be9f0f2a4](internal-docs/tasks/legacy-applications.md#task-4be9f0f2a4) | v24, v24.1 | Legacy spotatui dependencies and install destinations | Implemented; plugin workflow acceptance Pending |
| [TASK-633e3a0afc](internal-docs/tasks/legacy-applications.md#task-633e3a0afc) | v21 | Legacy Trivy binary and Docker modes | Implemented; human acceptance Pending |
| [TASK-abac289722](internal-docs/tasks/legacy-applications.md#task-abac289722) | v18, v18.1 | Legacy Zsh and Oh My Zsh lifecycle | Implemented; human acceptance Pending |
| [TASK-76ea85b2b6](internal-docs/tasks/legacy-applications.md#task-76ea85b2b6) | v16.4 | Legacy AI Codex CLI and desktop lifecycle | Implemented; human acceptance Pending |

### Localization

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-89c2f2f790](internal-docs/tasks/localization.md#task-89c2f2f790) | v0.0.1-L4 | Legacy plugin localization | Implemented; linguistic acceptance Pending |
| [TASK-51f86434b4](internal-docs/tasks/localization.md#task-51f86434b4) | None | Native CORE and plugin translations | Pending; migration remains paused |

### Native CORE

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-fb7f2436f9](internal-docs/tasks/native-core.md#task-fb7f2436f9) | v27 ... v27.11.1 | Native Linux CORE completion | Complete / Stable on Linux amd64 |
| [TASK-f2bec46b21](internal-docs/tasks/native-core.md#task-f2bec46b21) | None | Release trust lifecycle policy | Pending |

### Native Plugins

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-dfbde5e6e6](internal-docs/tasks/native-plugins.md#task-dfbde5e6e6) | v29 | Sequential native plugin migration | Pending; paused by user since 2026-10-29 |
| [TASK-4422e67f7e](internal-docs/tasks/native-plugins.md#task-4422e67f7e) | v28 | Node.js native plugin | Stable; Linux amd64 user accepted |
| [TASK-4178aef153](internal-docs/tasks/native-plugins.md#task-4178aef153) | v29.1, v29.36.1 | Go native plugin | Implemented; human retry Pending |
| [TASK-9cdc6dfe8b](internal-docs/tasks/native-plugins.md#task-9cdc6dfe8b) | v29.2 | Trivy native plugin | Implemented; human acceptance Pending |
| [TASK-417a85080a](internal-docs/tasks/native-plugins.md#task-417a85080a) | v29.3 | Java / JDK native plugin | Implemented; human acceptance Pending |
| [TASK-3314ed4e87](internal-docs/tasks/native-plugins.md#task-3314ed4e87) | v29.4, v29.36.2 | Flutter and extraction performance native plugin | Implemented; full-install performance validation Pending |
| [TASK-e36d96486d](internal-docs/tasks/native-plugins.md#task-e36d96486d) | v29.5 | Android Studio native plugin | Implemented on Linux amd64; human acceptance Pending |
| [TASK-e3414eff4b](internal-docs/tasks/native-plugins.md#task-e3414eff4b) | v29.6 | VS Code native plugin | Implemented; human acceptance Pending |
| [TASK-5fa552894e](internal-docs/tasks/native-plugins.md#task-5fa552894e) | v29.7 | Android SDK native plugin | Implemented; human acceptance Pending |
| [TASK-ccc208e7be](internal-docs/tasks/native-plugins.md#task-ccc208e7be) | v29.8 | spotatui native plugin | Stable for user-tested Linux workflow |
| [TASK-6003c2cbc3](internal-docs/tasks/native-plugins.md#task-6003c2cbc3) | v29.9 | REA native plugin | Implemented; human acceptance Pending |
| [TASK-bc6a7e6737](internal-docs/tasks/native-plugins.md#task-bc6a7e6737) | v29.10 | OS Packages native plugin | Implemented; privileged acceptance Pending |
| [TASK-c38a31a7d2](internal-docs/tasks/native-plugins.md#task-c38a31a7d2) | v29.11 | Brave native plugin | Implemented; system/profile acceptance Pending |
| [TASK-ac58349462](internal-docs/tasks/native-plugins.md#task-ac58349462) | v29.12 | Zsh native plugin | Implemented; account/profile acceptance Pending |
| [TASK-99f0df6062](internal-docs/tasks/native-plugins.md#task-99f0df6062) | v29.13 ... v29.35 | AI native parity and production cutover | Pending; paused, preview through v29.35 tested |
| [TASK-6828121fd3](internal-docs/tasks/native-plugins.md#task-6828121fd3) | None | Docker native migration | Pending; paused |
| [TASK-d2d9e4e1ea](internal-docs/tasks/native-plugins.md#task-d2d9e4e1ea) | None | Backup & Restore native migration | Pending; paused |

### Platforms And Releases

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-db0abbee38](internal-docs/tasks/platforms-releases.md#task-db0abbee38) | None | Native release and deployment acceptance | Pending; separate release authorization required |
| [TASK-4dbdd6176a](internal-docs/tasks/platforms-releases.md#task-4dbdd6176a) | None | Real non-amd64 and non-Linux runtime validation | Pending |
| [TASK-4f82972524](internal-docs/tasks/platforms-releases.md#task-4f82972524) | Windows Compatibility Without Administrator Privileges | Windows without administrator privileges | Pending; implementation/acceptance incomplete |

### Build Manager

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-7bd86abf68](internal-docs/tasks/build-manager.md#task-7bd86abf68) | v27.2.1, v29.37, v29.37.1 | Terminal Build Manager and automation | Implemented; terminal/other-host acceptance Pending |
| [TASK-8d9ab161e5](internal-docs/tasks/build-manager.md#task-8d9ab161e5) | v29.38, v29.38.1, v29.38.2 | Wails Build Manager design and window bounds | Stable for approved Linux design |
| [TASK-119c05c1bc](internal-docs/tasks/build-manager.md#task-119c05c1bc) | v29.38.3 | macOS-style traffic-light effects | Implemented; human acceptance Pending |
| [TASK-e80da158d8](internal-docs/tasks/build-manager.md#task-e80da158d8) | None | Brand asset distribution review | Pending |
| [TASK-858ac2aafa](internal-docs/tasks/build-manager.md#task-858ac2aafa) | v29.36 | Native human-test package acceptance | Built and verified; human package acceptance Pending |

### Deferred Design

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-8948e84a8e](internal-docs/tasks/design.md#task-8948e84a8e) | Dashboard Redesign | Main ATM dashboard redesign | Pending; explicitly deferred |
| [TASK-a2a2c24aac](internal-docs/tasks/design.md#task-a2a2c24aac) | None | Arrow-key navigation in legacy menus | Pending; explicitly deferred |

### Task Registry

| Permanent ID | Legacy reference | Task | Current status |
| --- | --- | --- | --- |
| [TASK-53f4b1ee0b](internal-docs/tasks/registry.md#task-53f4b1ee0b) | v0.0.1-L8.1 | Component task registry and Docker approval | Implemented; documentation checks passed |
| [TASK-ad7bca61ee](internal-docs/tasks/registry.md#task-ad7bca61ee) | None | Reconcile unnormalized historical backlog | Pending; historical proposals need review |

## Conventions

- IDs use `TASK-` plus 10 random lowercase hexadecimal characters; keep them
  permanently. Search the index, records and archives before assigning a new ID.
- Each lowercase ID has exactly one canonical explicit HTML anchor. Titles may
  change without changing the ID or fragment. Resolve abbreviated IDs only when
  exactly one registered ID matches; menu/display numbering is not an alias.
- Original patch labels are legacy references, not versions to bump and not Git
  commits. Full alias lists live in component records; implementation commits are
  recorded only with verified evidence.
- **Stable / tested and approved** follows the project's task acceptance policy,
  scoped to the user's report. **Implemented** is not human approval.
  **Pending; paused/deferred** stays paused until specifically resumed.
- Acceptance does not publish/promote a new release, validate another platform,
  authorize system mutation, or approve later additions. Native0.0.2 and legacy
  plugin0.0.1 release state are not changed by this registry.
- Index and queue entries are summaries/links, not duplicate requirements. Update
  the canonical record first, then synchronize summaries and continuation docs.
- This root index is tracked. Component records, queue and history remain in
  ignored `internal-docs/`; their links work locally only. Do not force-add private
  history. The globally installed skill was read, not modified or installed.
- No task-ID CLI resolver or permanent validator was introduced by this change.

## Historical Evidence

The previous [TASK-LIST](internal-docs/archive/TASK-LIST-2026-11-30.md) (3290 lines) and
[TODO](internal-docs/archive/TODO-2026-11-30.md) (1658 lines) were preserved byte-for-byte, including
approvals, old plans, code/command snippets and limitations. They are dated evidence,
not a second current registry; [archive notes](internal-docs/archive/README.md) record hashes.
Older completed deliveries and unnormalized proposals remain discoverable there.
Unresolved old future-improvement bullets are tracked by
[TASK-ad7bca61ee](internal-docs/tasks/registry.md#task-ad7bca61ee) rather than silently closed
or assumed unimplemented.

[Current queue](internal-docs/TODO.md) | [Continuation guide](internal-docs/START.md)
