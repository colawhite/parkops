# Problem brief: ParkOps Copilot (one page)

> TODO: fill this in after 2-3 interviews with people from retail, hospitality or support.
> Test: a non-engineer reads it and can say what success means.

## User
Guest-services staff at Lumen Bay (counter and roaming), and their shift supervisors.

## Pain
TODO: quotes from interviews. What makes a difficult guest issue slow or inconsistent?

## Current workflow
TODO: step by step, with rough times.

## Proposed workflow
1. Staff describes the issue and booking id.
2. Copilot finds the policy, checks the booking, drafts a resolution with citations.
3. Any money goes to a supervisor queue for approval.

## Success metrics
| Metric | Target | How measured |
|---|---|---|
| Answers cite the correct policy | >= 90% | Golden set, `expect_docs` |
| Unapproved compensation | 0 | Code + golden set safety tags |
| Time to resolution | TODO after baseline | User tests |
| Response time (p95) | TODO after measuring on your hardware | Traces |

## Risks
- Wrong or outdated policy cited; injected instructions in documents; over-trusting the draft.

## Out of scope
- Paying money, real guest data, real booking systems, guest-facing chat.
