# Context And Resume Protocol

Use for Full mode or an independently context-risky Standard tranche. Context files are
derived working views; they never become a second owner of goals, task status, decisions,
evidence, permissions, or completion.

## Trigger

Apply this protocol when any condition materially threatens reliable execution:

- compaction, handoff, a long wait, or cold resume is expected;
- several long or heterogeneous sources cannot stay usefully active together;
- tool, test, browser, or build output is too large to carry forward;
- independent workstreams need a shared source-linked merge view;
- proof is split across several artifacts or systems;
- a prior attempt lost state, repeated work, or trusted stale context.

Skip it when the work is one reversible local slice, source inputs are short, one proof
surface is sufficient, and no resume or handoff is expected. Record that safely-small
decision only when the selected mode or a reviewer could reasonably question it.

## Ownership

Before building a context view, name the canonical owner for:

- owner outcome and boundaries;
- active task and status;
- decisions and amendments;
- source/evidence/claim truth;
- verification and completion.

The context ledger and resume packet contain pointers and current working selections.
They must not independently redefine those fields. Deleting and rebuilding context views
must lose no canonical project truth.

## Gate

Before a context-risky tranche starts, record:

1. tranche objective and proof surface;
2. required active context;
3. durable output artifacts and canonical owners;
4. context-ledger path;
5. active-context budget;
6. tool-output retention policy;
7. expected tranche receipt;
8. compression/resume point and packet path.

If any item is missing, block only that context-risky tranche or use a declared
safely-small route.

## Active-Context Budget

| Bucket | Keep | Examples |
| --- | --- | --- |
| Always | Until the tranche ends | owner outcome, active task, stop boundaries, oracle |
| Current slice | Until the next proof boundary | selected files, current failure, current evidence slice |
| Pointer only | Reload on demand | raw logs, long reports, screenshots, source corpus |
| Drop/reload | Reproducible or superseded | old passing output, stale failures, redundant searches |

## Context Ledger

Use `notes/context-ledger.md`:

```markdown
| ID | Kind | Exact locator | Canonical owner | Active role | Current use | Reload source | Stale after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CTX-001 | file/source/log/proof | <path, URL, or stable ID> | <owner> | always/current/pointer/drop | <why selected> | <command or source> | <event> |
```

Bind critical proof to exact locators or fingerprints. A digest proves revision identity,
not semantic completeness.

## Tool Output

Keep actively:

- command or query;
- status or exit code;
- key evidence or error signature;
- full-output artifact path;
- next action.

Store full output only when it is non-reproducible, exact failure evidence, or required
for audit. Drop repeated passing logs and superseded failures after durable proof is
recorded.

## Tranche Receipt

```markdown
## Tranche Receipt

- tranche and objective:
- inputs and exact locators:
- decisions or amendments:
- artifacts changed:
- verification:
- unresolved risk:
- next required context:
- context safe to drop:
- ledger and resume packet refreshed:
```

## Resume Packet

Use `notes/resume-packet.md`:

```markdown
## Resume Packet

- owner outcome and protected boundaries:
- active task and current state:
- canonical artifact pointers:
- latest accepted decisions/amendments:
- latest verification and freshness:
- open risks or blockers:
- next exact action:
- stale after:
```

Refresh after a material decision, accepted amendment, artifact change, failed proof,
completed tranche, or before compaction, handoff, long wait, merge, and final audit.

On resume, reopen the canonical goal and state. If the active Standard or Full task has
non-empty `required_skills`, re-resolve and reload them and emit a fresh activation
receipt before executing. Never treat a pre-compaction, pre-handoff, or pre-wait receipt
as current activation. Direct work does not need an empty receipt.

## Optional Context Skill

Use an installed context-lifecycle skill only when its independent trigger passes and it
can consume exact canonical locators without taking ownership of project truth. Validate
its current output before use. If unavailable or stale, reload canonical sources and use
this protocol; do not persist degraded context as goal truth.
