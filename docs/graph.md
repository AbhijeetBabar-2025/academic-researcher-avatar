# The harness as a graph (Phase 8)

The operator's avatar choice is a routing rule; each avatar is a node with private context
and its own loop; avatars share state only through files. Cross-avatar work is an explicit
edge that passes through a human approval node.

```mermaid
flowchart LR
  Op([Operator]) -->|/avatar switch| Route{Active avatar}
  Route -->|work| Work[Work node<br/>maker-checker loop]
  Route -->|research| Research[Research node<br/>research loop]
  Route -->|new avatar| Other[Your avatar node]
  Work --> WV{verify-feature<br/>passes?}
  WV -->|no| Work
  WV -->|yes| WDone[(feature_list: passing)]
  Research --> TV{verify.sh<br/>passes?}
  TV -->|no| Research
  TV -->|yes| TDone[(report saved)]
  Research -->|handoff brief| H[(.harness/handoffs<br/>status: pending)]
  Work -->|handoff brief| H
  H --> Approve{Human approves?}
  Approve -->|approve| Target[Target avatar acts]
  Approve -->|reject| Stop([Nothing happens])
```

## Nodes
| Node | Type | Private | Writes to shared state |
| --- | --- | --- | --- |
| Work | agent with maker-checker loop | its context, its guardrails | `avatars/work/*`, code in the target |
| Research | agent with research loop | its context, its guardrails | `avatars/research/*` |
| verify-feature | deterministic code | none | feature state + evidence |
| Approve | human | none | handoff `status` |

## Shared state
- `avatars/<name>/feature_list.json`, `progress.md`: one writer each (that avatar).
- `.harness/handoffs/*.md`: written by the sending avatar, status changed only by the human.
- `.harness/logs/<avatar>.jsonl`: appended by the audit hook.

## Routing rules
| From | Condition | To |
| --- | --- | --- |
| operator | `/avatar switch <name>` | that avatar |
| avatar | its feature check fails | same avatar (retry) |
| avatar | needs another domain | handoff file, status pending |
| handoff | human runs `! bash scripts/avatar.sh approve <file>` | target avatar sees "Approved handoff to act on" |
| handoff | human runs `reject` | stop |

## Why a human node (anchor)
Two avatars chasing their own checks can drift (Goodhart, conflicting loops). The approval
node pins cross-domain work to a human judgement. The guard denies the agent running
`approve`/`reject`; a `!` command typed by the human bypasses the agent entirely.
