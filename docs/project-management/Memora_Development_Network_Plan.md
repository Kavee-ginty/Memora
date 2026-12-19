# Memora Development Network Plan

**Status:** CPM baseline with future AI pipeline work<br>
**Prepared:** 22 October 2026  
**Planning unit:** Focused engineering workdays  
**Ownership model:** Developer independent task claiming  
**Scope:** Student-facing Flutter and FastAPI MVP through production pilot

Detailed execution contracts and tracking fields are in `./Memora_Development_Task_Table.md`.

## 1 How this plan works

This is a precedence network, not a fixed staffing plan. A developer claims any task whose dependencies are complete. Several ready tasks may run in parallel. The team moves forward by merging completed tasks, not by assigning permanent feature ownership.

The estimates describe task effort and provide a CPM baseline. The calculated 75-workday duration assumes unlimited parallel capacity, one focused developer per active task, immediate review, and no unavailable external dependency. Actual calendar duration changes when the team is resource constrained. Recalculate the network after estimates or dependencies change.

### T26 phase scheduling

The network shows 42 tasks with two schedule rows for T26. Each phase uses three of the original six workdays. T26A can begin on day 37 when the eight core inputs are complete. Its earliest finish is day 40. T26B waits for both T26A and T42, so its earliest start is day 56. Overlapping core integration with AI work saves three baseline days. T26B represents completion of the whole task for T28 and T29. The task table defines both acceptance gates.

### Operating rule

1. Mark a task **Ready** only when every predecessor is merged and its acceptance inputs exist.
2. A developer claims one Ready task and creates `task/Txx-short-name`.
3. Keep one task and one acceptance boundary per pull request.
4. Merge only after tests, required documentation, generated contracts and CI pass.
5. Mark the task **Done**, then expose its successors whose remaining predecessors are Done.
6. Prefer critical tasks when several tasks are Ready. Next prefer tasks with the lowest float.

## 2 Network legend

| Marking | Meaning |
| --- | --- |
| Red node | Zero-float critical task |
| Blue node | Non-critical implementation task |
| Green node | Release milestone |
| Number in parentheses | Estimated focused workdays |
| Arrow | Finish-to-start dependency |

## 3 Complete development network

![Memora development network with the AI pipeline and both 75-workday critical paths highlighted in red](./Memora_Development_Network_Diagram.png)

The PNG groups tasks by phase. Gray arrows show phase order, and red arrows connect adjacent critical tasks. Each card lists all direct prerequisites and its earliest start and finish days. The Mermaid graph below shows every dependency.

Regenerate the PNG from the repository root with `python tools/docs/build_network_diagram.py`. The generator reads this plan and the master task table. It uses headless Chromium, Chrome or Microsoft Edge. Set `CHROME_BIN` to the browser executable if needed.

```mermaid
flowchart TD
    T01["T01 Repo baseline (2)"] --> T02["T02 CI and environments (3)"]
    T01 --> T03["T03 Flutter system and shell (5)"]
    T01 --> T04["T04 Database migrations (6)"]
    T01 --> T05["T05 OpenAPI pipeline (4)"]

    T04 --> T08["T08 Curriculum graph seed (5)"]
    T05 --> T08
    T02 --> T06["T06 Identity backend (4)"]
    T04 --> T06
    T05 --> T06
    T03 --> T07["T07 Mobile auth and routes (5)"]
    T05 --> T07
    T06 --> T07

    T05 --> T09["T09 Ingestion backend (7)"]
    T06 --> T09
    T08 --> T09
    T08 --> T11["T11 Memory engine (7)"]
    T08 --> T12["T12 Questions and grading (7)"]
    T05 --> T12
    T06 --> T17["T17 Profile backend (4)"]
    T06 --> T20["T20 Privacy backend (5)"]

    T11 --> T13["T13 Mission backend (7)"]
    T12 --> T13
    T06 --> T13
    T07 --> T10["T10 Ingestion mobile (6)"]
    T09 --> T10
    T07 --> T14["T14 Mission mobile (7)"]
    T13 --> T14
    T13 --> T15["T15 Progress backend (5)"]
    T11 --> T15
    T07 --> T18["T18 Profile mobile (4)"]
    T17 --> T18
    T07 --> T19["T19 Push and deep links (4)"]
    T17 --> T19
    T07 --> T21["T21 Privacy mobile (3)"]
    T20 --> T21

    T04 --> T20
    T07 --> T22["T22 Offline and idempotency (6)"]
    T09 --> T22
    T13 --> T22
    T07 --> T16["T16 Progress mobile (5)"]
    T15 --> T16
    T09 --> T23["T23 Security and observability (5)"]
    T13 --> T23
    T17 --> T23
    T20 --> T23
    T02 --> T23
    T08 --> T24["T24 Physics pilot content (6)"]
    T12 --> T24
    T09 --> T25["T25 API and authorization tests (5)"]
    T13 --> T25
    T15 --> T25
    T17 --> T25
    T20 --> T25

    T09 --> T32["T32 Model gateway (4)"]
    T20 --> T32
    T23 --> T32
    T09 --> T33["T33 LangGraph worker (4)"]
    T20 --> T33
    T32 --> T33
    T09 --> T34["T34 Parsing and OCR (6)"]
    T20 --> T34
    T23 --> T34
    T04 --> T35["T35 Private embeddings (5)"]
    T08 --> T35
    T12 --> T35
    T23 --> T35
    T24 --> T35
    T08 --> T36["T36 Hybrid retrieval (6)"]
    T24 --> T36
    T35 --> T36
    T10 --> T37["T37 Ingestion graph (7)"]
    T11 --> T37
    T33 --> T37
    T34 --> T37
    T36 --> T37
    T12 --> T38["T38 Question generation (8)"]
    T13 --> T38
    T24 --> T38
    T33 --> T38
    T36 --> T38
    T12 --> T39["T39 Semantic grading (5)"]
    T13 --> T39
    T33 --> T39
    T11 --> T40["T40 Explanations (4)"]
    T13 --> T40
    T14 --> T40
    T33 --> T40
    T36 --> T40
    T23 --> T41["T41 AI evaluation (5)"]
    T24 --> T41
    T32 --> T41
    T22 --> T42["T42 AI integration QA (5)"]
    T25 --> T42
    T37 --> T42
    T38 --> T42
    T39 --> T42
    T40 --> T42
    T41 --> T42

    T10 --> T26A["T26A Core integration (3)"]
    T14 --> T26A
    T16 --> T26A
    T18 --> T26A
    T19 --> T26A
    T21 --> T26A
    T22 --> T26A
    T25 --> T26A
    T26A --> T26B["T26B AI regression (3)"]
    T42 --> T26B
    T10 --> T27["T27 Accessibility and visual QA (5)"]
    T14 --> T27
    T16 --> T27
    T18 --> T27
    T19 --> T27
    T21 --> T27
    T23 --> T28["T28 Load security failure tests (5)"]
    T26B --> T28

    T24 --> T29["T29 Staging and UAT (4)"]
    T26B --> T29
    T27 --> T29
    T28 --> T29
    T29 --> T30["T30 Pilot fixes and RC (5)"]
    T30 --> T31["T31 Production pilot (2)"]

    classDef critical fill:#FDECEC,stroke:#B42318,stroke-width:3px,color:#1D2228;
    classDef normal fill:#EAF5FF,stroke:#2878A5,stroke-width:1.5px,color:#1D2228;
    classDef milestone fill:#E9F7EF,stroke:#238636,stroke-width:3px,color:#1D2228;
    class T01,T04,T08,T11,T12,T13,T23,T35,T36,T38,T42,T26B,T28,T29,T30 critical;
    class T31 milestone;
    class T02,T03,T05,T06,T07,T09,T10,T14,T15,T16,T17,T18,T19,T20,T21,T22,T24,T25,T27,T32,T33,T34,T37,T39,T40,T41,T26A normal;
```

## 4 Critical paths

The 11 future AI tasks add 59 person-days of effort. Parallel execution raises the full project baseline from 59 to 75 workdays, a 16-day increase. These are planning estimates from day zero, not remaining time. The AI estimates use single values within the proposed ranges.

Two zero-float paths share the same AI and release sequence.

1. `T01 -> T04 -> T08 -> T11 -> T13 -> T23 -> T35 -> T36 -> T38 -> T42 -> T26B -> T28 -> T29 -> T30 -> T31`
2. `T01 -> T04 -> T08 -> T12 -> T13 -> T23 -> T35 -> T36 -> T38 -> T42 -> T26B -> T28 -> T29 -> T30 -> T31`

T23 supplies the security and observability controls used by the gateway, parser and embedding service. The longest AI branch runs through private embeddings, curriculum retrieval and question generation. Ingestion has one day of float. T42 must pass all four workflows and the T41 quality gates before T26B can start.

## 5 CPM task table

Day zero is the start of `T01`. ES is earliest start, EF earliest finish, LS latest start, LF latest finish, and Float is available delay without moving the pilot launch.

| ID | Task | Days | Dependencies | ES | EF | LS | LF | Float |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| T01 | Architecture baseline and repository scaffold | 2 | None | 0 | 2 | 0 | 2 | **0** |
| T02 | CI and development environments | 3 | T01 | 2 | 5 | 13 | 16 | 11 |
| T03 | Flutter design system and app shell | 5 | T01 | 2 | 7 | 28 | 33 | 26 |
| T04 | PostgreSQL migrations and seed framework | 6 | T01 | 2 | 8 | 2 | 8 | **0** |
| T05 | OpenAPI models and generated client pipeline | 4 | T01 | 2 | 6 | 4 | 8 | 2 |
| T06 | Identity and session backend | 4 | T02, T04, T05 | 8 | 12 | 16 | 20 | 8 |
| T07 | Auth bootstrap mobile and guarded routes | 5 | T03, T05, T06 | 12 | 17 | 33 | 38 | 21 |
| T08 | Curriculum and knowledge graph seed | 5 | T04, T05 | 8 | 13 | 8 | 13 | **0** |
| T09 | Learning ingestion backend | 7 | T05, T06, T08 | 13 | 20 | 20 | 27 | 7 |
| T10 | Learning ingestion mobile | 6 | T07, T09 | 20 | 26 | 38 | 44 | 18 |
| T11 | Memory engine v1 | 7 | T08 | 13 | 20 | 13 | 20 | **0** |
| T12 | Question bank and grading backend | 7 | T08, T05 | 13 | 20 | 13 | 20 | **0** |
| T13 | Mission assembly and completion backend | 7 | T06, T11, T12 | 20 | 27 | 20 | 27 | **0** |
| T14 | Mission mobile experience | 7 | T07, T13 | 27 | 34 | 40 | 47 | 13 |
| T15 | Progress XP streak and reef backend | 5 | T11, T13 | 27 | 32 | 41 | 46 | 14 |
| T16 | Progress mobile experience | 5 | T07, T15 | 32 | 37 | 48 | 53 | 16 |
| T17 | Profile preferences and notifications backend | 4 | T06 | 12 | 16 | 23 | 27 | 11 |
| T18 | Profile and settings mobile | 4 | T07, T17 | 17 | 21 | 49 | 53 | 32 |
| T19 | Push notifications and deep links | 4 | T07, T17 | 17 | 21 | 49 | 53 | 32 |
| T20 | Privacy export and deletion backend | 5 | T06, T04 | 12 | 17 | 22 | 27 | 10 |
| T21 | Privacy mobile experience | 3 | T07, T20 | 17 | 20 | 50 | 53 | 33 |
| T22 | Offline sync and idempotency hardening | 6 | T09, T13, T07 | 27 | 33 | 45 | 51 | 18 |
| T23 | Observability and security hardening | 5 | T02, T09, T13, T17, T20 | 27 | 32 | 27 | 32 | **0** |
| T24 | Verified Physics pilot content | 6 | T08, T12 | 20 | 26 | 26 | 32 | 6 |
| T25 | API contract and authorization tests | 5 | T09, T13, T15, T17, T20 | 32 | 37 | 46 | 51 | 14 |
| T26A | Core integration | 3 | T10, T14, T16, T18, T19, T21, T22, T25 | 37 | 40 | 53 | 56 | 16 |
| T26B | AI regression | 3 | T26A, T42 | 56 | 59 | 56 | 59 | **0** |
| T27 | Accessibility and visual QA | 5 | T10, T14, T16, T18, T19, T21 | 37 | 42 | 59 | 64 | 22 |
| T28 | Load security and failure testing | 5 | T23, T26B | 59 | 64 | 59 | 64 | **0** |
| T29 | Staging release and UAT | 4 | T24, T26B, T27, T28 | 64 | 68 | 64 | 68 | **0** |
| T30 | Pilot fixes and release candidate | 5 | T29 | 68 | 73 | 68 | 73 | **0** |
| T31 | Production pilot launch | 2 | T30 | 73 | 75 | 73 | 75 | **0** |
| T32 | OpenRouter gateway and structured outputs | 4 | T09, T20, T23 | 32 | 36 | 35 | 39 | 3 |
| T33 | LangGraph worker and checkpoints | 4 | T09, T20, T32 | 36 | 40 | 39 | 43 | 3 |
| T34 | Secure document parsing and OCR | 6 | T09, T20, T23 | 32 | 38 | 38 | 44 | 6 |
| T35 | Private embeddings and vector indexing | 5 | T04, T08, T12, T23, T24 | 32 | 37 | 32 | 37 | **0** |
| T36 | Hybrid retrieval and curriculum resolution | 6 | T08, T24, T35 | 37 | 43 | 37 | 43 | **0** |
| T37 | Ingestion and verification graph | 7 | T10, T11, T33, T34, T36 | 43 | 50 | 44 | 51 | 1 |
| T38 | Grounded fallback question generation | 8 | T12, T13, T24, T33, T36 | 43 | 51 | 43 | 51 | **0** |
| T39 | Semantic short-answer evaluation | 5 | T12, T13, T33 | 40 | 45 | 46 | 51 | 6 |
| T40 | Grounded feedback and explanations | 4 | T11, T13, T14, T33, T36 | 43 | 47 | 47 | 51 | 4 |
| T41 | LangSmith tracing and AI evaluation | 5 | T23, T24, T32 | 36 | 41 | 46 | 51 | 10 |
| T42 | AI pipeline integration and failure testing | 5 | T22, T25, T37, T38, T39, T40, T41 | 51 | 56 | 51 | 56 | **0** |

## 6 Parallel work windows

| Window | Critical work | Parallel work that can also proceed |
| --- | --- | --- |
| After T01 | T04 | T02, T03 and T05 |
| After T04 and T05 | T08 | T06 after its other inputs |
| After T08 | T11 and T12 in parallel | T09 when T06 is ready |
| After T13 | T23 once T02, T09, T17 and T20 are complete | T14, T15 and T22 as inputs allow. T24 can proceed from T08 and T12. |
| After T23 | T35 once T24 is complete | T32 and T34. T16, T25 and T27 follow their own dependencies. |
| After T35 | T36 | T33 and T41 can run in parallel once T32 and their other inputs are complete. |
| Graph development | T38 after T33, T36 and content inputs | T37 also needs T34. T39 can start from T33 and grading inputs. T40 uses T33 and T36 with existing learning services. |
| Core inputs complete | Start T26A | T27 and the AI pipeline can run independently. |
| After T26A and T42 | T26B | Repeat the full student journey with integrated AI. |
| After T26 | T28 | Complete any remaining T27 checks before T29. |
| Release | T29 then T30 then T31 | No parallel task may bypass a release gate |

## 7 Task completion contracts

| Task group | Required output before Done |
| --- | --- |
| Foundation T01-T08 | Repository conventions, CI, migrations, generated contracts, auth and reviewed seed structure |
| Learning T09-T12 | Secure ingestion, verified candidates, memory policy and graded question paths with tests |
| Mission T13-T16 | Idempotent mission lifecycle and matching mobile states, including progress projections |
| Account T17-T21 | Preferences, push/deep links, privacy workflows and mobile recovery states |
| Hardening T22-T25 | Offline reconciliation, observability, security, pilot content and authorization contracts |
| AI infrastructure T32-T36 | Policy-controlled gateway, resumable worker, safe parsing, private vector indexing and authorized canonical mapping |
| AI workflows T37-T40 | Verified ingestion, independently checked question fallback, rubric evidence and grounded feedback |
| AI quality T41-T42 | Redacted evaluation suite and passing integrated evidence for all four graphs before T26B |
| Integration T26-T28 | Required end-to-end scenario, accessibility checks and failure/load/security evidence |
| Release T29-T31 | Staging approval, resolved pilot blockers, signed release artifacts and monitored launch |

A task is Done only when its acceptance tests pass, relevant specification links are preserved, migrations or generated files are included, no sensitive data enters logs, and the pull request is merged. Partial work remains In Progress and does not unblock successors.

## 8 Merge and conflict rules

- Shared contracts change through their own task or a coordinated prerequisite pull request.
- Backend work begins from the reviewed OpenAPI and schema contract; mobile work consumes generated DTOs rather than hand-written duplicates.
- Feature branches do not edit unrelated shared tokens, global navigation or migrations.
- Migrations are forward-only, uniquely ordered and tested from an empty database and the previous merged state.
- A developer who needs an unfinished predecessor uses a mock or feature flag only inside the current task; the task cannot be Done until integrated with the real predecessor.
- Rebase or update from the integration branch before final review, rerun tests, then squash or merge according to repository policy.
- A failed integration test reopens the earliest task whose output violates its completion contract.

## 9 Ready queue protocol

Use these board states: **Blocked**, **Ready**, **In Progress**, **Review**, **Done**.

The initial Ready queue contains only `T01`. After it is Done, `T02`, `T03`, `T04` and `T05` become Ready together. The project coordinator or automation recalculates successors after every merge.

When several tasks are Ready, select in this order:

1. Zero float.
2. Lowest positive float.
3. Task that unblocks the most successors.
4. Best fit for the currently available developer.

Do not start a blocked critical task by silently assuming its predecessor contract. Resolve or split the dependency explicitly and recalculate the network.

## 10 Change control and recalculation

Recalculate CPM when a task estimate changes, a dependency is added or removed, scope moves into or out of the MVP, or resource limits prevent planned parallelism. Preserve task IDs after work begins. New tasks receive new IDs; removed tasks are marked Cancelled rather than renumbering the network.

The baseline is accepted when the team reviews estimates, confirms the pilot release gates, and records any external dependencies such as identity-provider approval, cloud accounts, legal review and verified Physics content availability.

