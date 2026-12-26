# DreamLab Frontend V1

## Memory City and Parallel Futures

**Implementation contract for a coding agent · Study 01 · The Value of Remembering Under Uncertain Futures**

**Target** DreamLab Python 0.1.0, branch `measurement-v1`, inspected at `9646e4b8292bdf49f1e57b974d609a3e491943ec`. This document specifies new work. The measurement library, CLI, case schemas, analysis and reports already exist. The website, HTTP routes, UI schemas, launcher, packaging extra and frontend tests below are proposed deliverables.

### Start here

Build one interactive demonstration and a local workbench that reads the same measurements. Make the first interaction memorable. A visitor removes **8:20 PM** from a single travel message. Two of three city lights go out. The visitor opens one city to see exactly which information was lost. They enable one ideal lookup. Both cities light up again, while the time remains visibly absent from memory.

The product asks **“What changed because I remembered this?”** Each answer must identify the other memories held fixed, which request might arrive next, and what the system can recover after that request. The city, the side-by-side comparison and the numeric explanation are three views of the same selection.

**Implementation order** Read sections 1–6 before coding. First deliver the complete Kyoto interaction from real Python outputs on a static page. Then connect the same controls to an Atlas run through the local adapter. Finish the research workflows, resilience and release gates in sections 7–15. Appendix A includes the full synthetic inputs so this file can travel alone. Appendix B is a prompt the owner can give a coding agent.

**Companion pack, if available** Keep the pack outside the published web root. `tools/build_kyoto.py` is a working offline exporter and assertion suite. `expected/kyoto.scene.json` is its checked result. `reference/cities.png` shows the three approved landmark designs. `reference/cities/` and `reference/city-art.mjs` provide rendered fallbacks and a procedural projection reference. `examples/kyoto/` contains synthetic authoring inputs including answer keys. Treat them as test inputs. Never copy the entire pack into a static bundle.

**Reading paths**

| If you are building | Read first | Prove it with |
| --- | --- | --- |
| Demo interaction | 2–4 for the interaction, 5–6 for state and fixtures | K01–K05 |
| Local adapter | 7–8 for Python calls and proposed HTTP contracts | A01–A04, R03 |
| Research views | 9 for questions, table semantics and controls | L01–L03, R01–R02 |
| Experiment setup and packaging | 10–12 for lifecycle, boundaries and performance | 13–15 for regression and release checks |

## 1. What ships

| Surface | First action | What the user gets | Execution |
| --- | --- | --- | --- |
| Public demo | Remove a memory, click a city, or press Play demo | Three possible next requests, two recovery conditions, item effects and pair math | Static files, no account, no Python runtime, no API key |
| Local studio | Open a run or start with an example | The same interaction over an actual experiment, a comparison matrix, evidence and saved reports | A loopback Python process serves the compiled app and a narrow API |
| Local experiment setup | Choose an authored case or trace checkpoint | Review, freeze, plan, run and inspect the results | Existing DreamLab Python functions |
| Local research tools | Compare decisions, laws, runs or groups | Attributions, retrieval effects, frontiers, parity, reweighting and public export | Existing saved observations and analyses |

In the public build default to Kyoto. Show a quiet **Use your own run** action that opens local installation instructions with a copyable command. Never ask visitors to upload their conversation to a website. In the local build make **Open run** and **New experiment** available from the study switcher. Demo always stays accessible. Keep the public interaction free of dashboards, onboarding dialogs, file selectors and required reading.

### 1.1 Bounds of the science

- The past is a frozen prefix. Each city represents an alternative **next request** after that same prefix. The cities do not happen in sequence. A lookup in one hypothetical future does not consume a lookup in another.
- Changing the active set changes the evidence available before the request. It never deletes the original event, changes its checkpoint, or edits an existing run.
- The first study measures utility under specified tasks, workload weights, evidence labels and recovery conditions. A measured gain is conditional on those choices. Avoid language such as “the AI knows,” “predicted next,” “intrinsic importance,” or “we proved this memory matters everywhere.”
- Coverage uses support labels. Graded behavior uses reader outputs. Give each its own unit, provenance and legend. A simulation of perfect recovery is a mathematical assumption. No model was evaluated in the acceptance examples here.
- Keep prediction, learned selection, training, long-term memory, generative environments, multi-step butterfly effects, hosted private workspaces and arbitrary provider configuration out of V1. The fixed versus revealed-task comparison belongs in measurement as a benchmark. It does not train a predictor.
- Expose the functionality the engine ships. There is no dedicated observed-next-request importer, automatic long-trace segmenter or special wording-sensitivity command. Use a reviewed task, an earlier checkpoint or two separate frozen cases respectively.

### 1.2 Read the existing repository in this order

| File or module | What to verify before changing anything |
| --- | --- |
| `IMPLEMENTATION.md`, `docs/acceptance.md`, `docs/spec/DreamLab-Measurement-V1-Spec.md` | Completed milestones, exceptions, acceptance numbers, definitions, data boundaries |
| `README.md`, `docs/tutorial.md`, `docs/data-handling.md` | Supported commands, review procedure, lifecycles and private artifacts |
| `src/dreamlab/__init__.py`, `src/dreamlab/api.py` | Exported Python calls, synchronous signatures, when reports are persisted |
| `docs/schemas/`, `src/dreamlab/schema/records.py` | Current strict input schemas, enum values, defaults, ID and numeric rules |
| `src/dreamlab/design/plan.py`, `src/dreamlab/engine/runner.py` | Measured sets, aliases, retries, limits, manifests, completion and resume |
| `src/dreamlab/analysis/{table,pipeline,explain,compare}.py` | In-memory tables, missing operands, target backgrounds, labels, contrasts, grouping |
| `src/dreamlab/reporting/{writers,public}.py` | Private report files, public allowlist, positional renaming and manifests |
| `examples/{atlas,ledger,narrative}/` | Built-in cases for actual integration tests |

Use the installed checkout as the executable contract. If its version differs, record the differences and rerun all fixtures before adapting field names in the bridge. Preserve backend scores, identities, schemas, call accounting, CLI behavior and tests. Keep UI types and transport changes in new modules. An unexpected numeric difference is a failed integration test until explained. Never change a golden result to make a rendering test pass.

## 2. The first 30 seconds

The visitor should be able to explain what each of the three numbers means before learning the word “Shapley.”

| Elapsed | Surface | Visitor action and immediate evidence |
| --- | --- | --- |
| 0–5 s | Three illuminated floating Kyoto districts, three connected memory chips, one sentence | Read **3 / 3 Futures covered** and “I get to Kyoto Station at 8:20 PM. I’m staying at Hotel Sora.” |
| 5–10 s | The time chip has a subtle first-use cue, “Try removing the time” | Press **8:20 PM ×**. The train and hotel districts dim, Directions stays lit. Read **1 / 3** and **Arrival time · With 3/3 · Without 1/3 · +2 futures**. |
| 10–18 s | Train pickup is still clickable | Click the train district. See “Where and when should my friend meet me?” Station is available. Arrival time is missing. See which of the two answers would change. |
| 18–24 s | One lookup stays reachable in detail view | Turn it on. Train pickup and Late check-in recover independently. The time chip stays off. Read **3 / 3**, “2 recovered by lookup” and **With 3/3 · Without 3/3 · 0 futures**. |
| 24–30 s | Optional explanation | Open **Inspect the math**. Either fact alone now suffices for this pair. The interaction changes from +1 to −1. Return to All futures without losing state. |

The most important insight is visible even if the visitor never opens the math. **The same time matters for two requests under one condition and adds no further coverage under another.** Explain the latter as “With the station and hotel already available, each request can recover the one missing fact.” It would be false to conclude that the time has no value on every background.

### 2.1 Guided playback

Play only on explicit activation. Use one cancellable timeline driven by elapsed foreground time. The same reducer actions must drive playback, keyboard and pointer interaction. Each timed step commits a complete valid state.

| Time from Play | Command | What to show |
| --- | --- | --- |
| 0 ms | Reset selection to all three, no lookup, overview, no last item | Keep theme and motion preferences. Spotlight Arrival time. |
| 1,400 ms | Toggle time off | Commit 1/3 immediately. Animate the two affected routes. |
| 3,200 ms | Clear spotlight | Hold long enough to read the difference. |
| 5,000 ms | Focus pickup | Show question, the missing time, and the two outcomes for this request. |
| 9,800 ms | Select arm `one` | Show the ideal recovery assumption and the updated conditional comparison. |
| 14,300 ms | Back to overview | Keep time off and one lookup on. Show two dashed recovery routes. |
| 17,600 ms | Stop timeline | Leave the final selection intact. Offer Replay and Reset separately. |

Any manual change, focus navigation into details, drag, Escape or Stop cancels future scheduled actions before applying the user's action. An idle hover never resets selection. Pause on hidden document, resume from the same time when visible. Discard all pending ticks on unmount or study change. Reduced motion uses instant steps, a visible Next step option and zero camera travel. No sound or auto-advancing page scroll.

## 3. One experiment, two levels of detail

### 3.1 Overview, desktop

Design for 1440 × 900, then verify 1280 × 720 and 1024 × 768. Center a stage with a maximum width of about 1480 px. Respect short screens by compressing empty space first. The main experiment should fit on the first desktop screen at normal zoom. Do not make the scene a decorative banner above a separate app.

1. **Header, 56–64 px.** Aperture symbol, DreamLab wordmark, slash, Kyoto arrival, compact Simulation badge. Right edge holds theme, reset and a secondary study menu. Show local-only actions only in local mode.
2. **Control row, 80–100 px.** At left use a large tabular numerator, a smaller muted denominator, “Futures covered” and a plain-language status. At right use the native One lookup switch with a help popover and a high-contrast Play demo button including the icon and label. The help text reads “After each possible request, one missing fact can be recovered perfectly. This is simulated.”
3. **City stage, roughly 55–63% of available height.** Three peer islands centered at 17%, 50%, 83% of the stage. Keep the three ground planes level. A compact clickable label with name, chevron, icon and status sits above each. Preserve the gap between the tallest landmark and its label at maximum zoom. Give the art the majority of the space.
4. **Evidence paths.** Draw six individually anchored curves from the chip rail to the bases of the districts. They are the parallel comparison. Avoid wall panels or generic graph nodes around the islands. Reserve a clear lower band for crossings.
5. **Memory rail, 64–84 px.** Three independently toggleable controls. Show the small category label above the actual value and a visible × or +. The entire chip is a button. Pressing the chip never removes its layout slot.
6. **Source and result, 48–84 px.** Initially show the exact source quote with a message icon. After a change, prioritize the last item's with/without values and signed count difference. Keep the quote one click away under **Show original message**. Reserve height to avoid layout jumps.
7. **Optional below the fold.** A compact “How this is measured” disclosure with the arm, assumed uniform weights, synthetic status and links to method or local setup. The main interaction requires no scrolling through marketing copy.

### 3.2 Focused city

Move the chosen district to the left 45% and grow it about 1.2×. Fade the other two out of the interaction layer. Their data stays in memory. Keep the top score global, the lookup switch live and all three memory chips in place. On the right use one readable inspector panel with the following order.

- **All futures** back button, position such as “Future 1 of 3,” previous and next controls, and the precise question as the heading.
- Two requirements in request order, with value, source chip and state. Use **Available**, **Missing** or **Recoverable**. For two missing facts show “One lookup cannot recover both.” Avoid choosing a particular recovered fact where the engine makes no such choice.
- The selected request's outcome with and without the inspected item. The caption must name the fixed background. If Arrival time is selected and Directions is open, show an unchanged outcome and “This request uses the station and hotel.” Do not silently switch to a more interesting item.
- **Inspect the math** swaps the evidence section with the calculation in section 4.4. Preserve panel size where possible. **Back to evidence** reverses the action. The bottom bar still compares all three futures.
- On a manual open move focus to the heading or Back button. On close return it to the originating district. A guided focus step does not steal keyboard focus. Escape backs out of math first, then city focus. Closing a panel must preserve the active set, selected item, arm, camera orientation and law.

The public demo has no separate “City” and “Analytics” destinations. In the local studio the same selection can expand into a full table, return to the selected city, or open a saved research report.


### 3.3 Art direction and 3D implementation

Use luminous, precise architectural miniatures on layered, floating cobalt glass disks. The reference composition is intentionally quiet around the landmarks. Keep negative space between districts. In night mode use a deep navy field, a subtle radial glow under each island, a fine perspective ground grid fading toward the horizon and a small number of faint particles. Limit intense light to windows, rail edges, recovery paths and focus. Use clean blue-white daylight for the alternative theme. Preserve distinct silhouettes at 96 px.

| Future | Art ID | Landmark and visual detail | Connected memories |
| --- | --- | --- | --- |
| Train pickup | `tower` | Slender observation tower, warm beacon, blue glass skyline, raised track and a white bullet train | Station, Arrival time |
| Late check-in | `pagoda` | Five-tier pagoda with turned eaves, coral roofs, lit hotel windows and small cherry trees | Arrival time, Hotel |
| Directions | `bridge` | Suspension bridge and warm cables, turquoise river, quays, boats and clustered buildings | Station, Hotel |

These are illustrations of possible requests. Building height, window count, distance, camera depth, train speed and particle density encode no quantities. Avoid implying the pagoda is the named hotel or that the districts represent three different pasts.

**Production renderer.** Use a single lazy-loaded Three.js canvas with React Three Fiber or an equivalent typed Three.js view. Make three independent scene groups with orthographic cameras rendered to scissored rectangles in that canvas, aligned to the DOM district buttons. Clear depth between rectangles. Use a transparent canvas, a shared material palette and instanced windows, buildings, supports and lights. Keep a downward view of 20° above the ground plane and initial yaw of 25°. Use a unit radius disk, two translucent lower layers at about −0.06 and −0.12, a narrow lit outer ring, and a base shadow. Translate the geometry in `city-art.mjs` by mapping its horizontal axes to world X/Z, vertical axis to Y and normalizing radii by about 143. Match the reference by eye at the initial view. Fit landmark bounds for both yaw limits. The supplied generator is a projected vector reference. Build volumetric towers, roofs, bridge decks, rails and cables for the primary renderer.

**Interaction.** Horizontal drag rotates only the grabbed island. Capture the pointer after a 6 CSS px horizontal threshold, map approximately 0.22° per px, clamp to 8°–50°, no inertia beyond limits. Use `touch-action: pan-y`, release on cancel or lost capture, suppress the synthetic click after a drag. Keep the rest of the page scrollable. Left and Right on the focused city rotate in 5° steps. Home resets its yaw. Enter or Space opens it. Rotation is optional for understanding every fact.

**Lighting and timing.** Status changes commit on the input event. Ease window emission and saturation over 220–300 ms. A missing city retains a recognizable slate silhouette, outline, name, missing count and full hit area. A recovered city has a second rim pulse once and a recovery icon. Focus transitions take 360–440 ms, using the same tracked geometry throughout. Keep animation interruptible. Avoid continuous camera orbit, strobing, motion tied to random scores and heavy bloom that washes out text.

**Fallback.** Render the same geometry as an SVG image before WebGL initialization, on context loss, or in low-power mode. Six reference images are provided. The optional `citySvg(art, lighting, yaw, tilt, glow)` function can produce another projection on release of a drag. Restrict arguments to the enumerated IDs and bounded finite controls. Use isolated image sources for the generated SVG, never concatenate dataset text into SVG. The fallback must retain city inspection, chips, paths, explanation, playback and keyboard parity. Use a tiny text list with statuses if art also fails. No external CDN, hosted font, remote texture, AI image generation or paid service is required.

### 3.4 The connecting paths

Place an SVG overlay behind the DOM labels and buttons, aligned to a stage-local coordinate system. Each Kyoto connection is a cubic Bézier curve from the top center of a chip to a distinct port on the lower front rim of its destination. Give both ends a small round terminal. Fan coincident ports 8–14 px apart. For a simple curve use control points at the source x and 42% of the vertical journey and destination x at 72%. Add a thin dark under-stroke at crossings, with no junction dots at incidental intersections.

| Condition | Path | Text equivalent |
| --- | --- | --- |
| Available before request | Solid 1.5–2 px in the item's color, restrained glow | Remembered |
| Absent and unresolved | Broken muted stroke with a small open gap, no travelling light | Missing |
| Absent but covered by the ideal arm | Dashed bright path and one directional pulse toward the district | Recoverable by one perfect lookup |
| Unrelated to focused request | Recede or hide path, keep control usable | No change for this request |
| Unknown support or behavior-only evidence | Suppress inferred requirement paths | Evidence labels unavailable, or show actual retrieved IDs in the trace |

Drive geometry from `ResizeObserver`, layout changes and transition progress. Batch DOM reads before writes, at most once per animation frame. Keep pointer hit testing on native buttons. On hover or keyboard focus of a memory, emphasize both connected cities. On a city, emphasize its evidence sources. Spotlight never mutates a selection. With reduced motion use static curves. At narrow widths simplify crossings to highlighted paths for the focused item while preserving the textual relationships.

### 3.5 UI tokens and responsive rules

| Role | Night | Day |
| --- | --- | --- |
| Background | `#080E20` | `#EEF3FD` |
| Header | `#0E1529` | `#FCFDFF` |
| Inspector | `#131E35` | `#FFFFFF` |
| Primary text | `#F2F6FF` | `#122146` |
| Secondary text | `#ADBAD3` | `#4B627E` |
| Hairline | `#293650` | `#D9E1EE` |
| Accent | `#B3BAFF` | `#4149B5` |
| Covered | `#65F1CF` | `#00775F` |
| Missing | `#FF9A83` | `#A8462C` |
| Recovered | `#FFC273` | `#B85812` |

Use a system sans stack and tabular numerals. Desktop score 44–54 px, district names 17–20 px semibold, chip values 15–17 px medium, labels 12–14 px. Use a monospace stack for artifact IDs, fraction operands and technical details. Prefer 8 px spacing increments, subtle outlines and 12–18 px panel radii. Never place fine copy directly over luminous geometry. Station routes use sky blue, Arrival time lavender, Hotel mint, with equivalent darker day colors. Pair every semantic color with an icon and text.

- **At least 1024 px.** Full three-column scene. The inspector shares the stage. A full-width research matrix can expand below.
- **591–1023 px.** Reduce lateral padding and artwork first. Keep chip values and all three statuses visible. Use a narrower inspector or stack it when the question cannot fit at readable size.
- **Below 591 px.** Use two header/control lines, then three miniature districts in one row, wrapping their short titles naturally. Stack the focused city, inspector and same chip rail. Keep a compact score and lookup control in reach. Use a fluid rail and 44 px minimum touch targets. At 320 px or high zoom allow stacked labeled chips and a vertical list of futures. Do not shrink type to fit. Preserve the inspection state across resize.
- **Research tables.** Only their own region may scroll horizontally. Pin the row label, retain column names for assistive technology, and provide a single-task list view. Disable decorative art before hiding a value.

## 4. The Kyoto reference experiment

### 4.1 Fixed inputs

One synthetic event `e01` with three source spans in Unicode code points, end excluded. Station is `[9,22)`, Arrival time `[26,33)`, Hotel `[50,60)`. The curly apostrophe in “I’m” is part of the canonical string. The task order is pickup, checkin, route. Each request has a single sufficient pair of supporting facts. Each has assumed weight 1/3.

Use `items / at_most / 3`. Every subset including empty is an eligible decision. This is deliberate. Atlas has an exact-two budget, so its three-item state cannot power this experience. Keep Atlas intact and add Kyoto separately. Two analytic arms use `coverage` with `none` and `ideal_one` at `rho = 1`. No reader calls, retrieval calls or provider calls are needed. With eight sets, three requests and two arms the engine measures 48 cells.

### 4.2 Complete state table

The entries below are ordered Train pickup / Late check-in / Directions. **C** means covered by active evidence, **R** means recoverable in that hypothetical future, and **–** means missing. The count is the number of covered requests, including recoverable ones. Use these rows as test expectations. Runtime reads the generated data.

| Active memories | No lookup | Count | One perfect lookup | Count |
| --- | --- | --- | --- | --- |
| Empty | – – – | 0 | – – – | 0 |
| Station | – – – | 0 | R – R | 2 |
| Time | – – – | 0 | R R – | 2 |
| Hotel | – – – | 0 | – R R | 2 |
| Station, Time | C – – | 1 | C R R | 3 |
| Station, Hotel | – – C | 1 | R R C | 3 |
| Time, Hotel | – C – | 1 | R C R | 3 |
| Station, Time, Hotel | C C C | 3 | C C C | 3 |

No lookup and no memories cannot be rescued by a single lookup when each task needs two facts. A different example can have empty support or multiple sufficient sets. Never generalize this toy truth table into a frontend scoring rule.

### 4.3 What the numbers mean

Use these definitions as interpretation and test oracles. The Python engine is responsible for measurement. Let `S` be the selected initial set, `q` a possible next request, `a` an arm and `p` a named law over requests. Let `U_a(S,q)` denote the stored task value. For coverage with valid supports, the value is 1 when any sufficient set is contained in S. In the ideal-one condition it is ρ when precisely one additional fact would suffice, and 0 when more are needed. A covered request remains 1. Unknown labels have no justified coverage value. Behavior uses the graded outcomes returned by the engine.

- **Across futures.** `V_a,p(S) = Σ_q p(q) U_a(S,q)`. In Kyoto only, the count divided by three equals V. In a nonuniform or fractional study show “Expected coverage” or “Mean graded score” with the named law and component scores. Never round a fractional score to declare a future solved.
- **Conditional contribution.** For selected item i, use `T = S ∖ {i}`, then `Δ_i(T) = V(T ∪ {i}) − V(T)`, holding the arm and law fixed. With Station and Hotel as T, the time has no-lookup contribution 2/3 and ideal-one contribution 0. Display **+2 futures** from the two exact counts. Do not subtract rounded percentages. Removing an item is a change of −2 from the previous scene, while the item's with-minus-without contribution remains +2. Label those directions separately.
- **Per request.** Replace V by U for the selected request. Time has no-lookup contribution +1 for pickup, +1 for check-in and 0 for directions on the same background. The law-weighted total recovers 2/3.
- **Recovery effect.** Keep S fixed and compare arms. For S = {Station, Hotel}, V changes from 1/3 to 1. This answers a different question from the conditional contribution of time. The ideal condition illustrates recoverability. An actual search can also hurt.
- **Budget-constrained substitution.** If adding i would violate the budget, prefer a recorded feasible swap between two eligible sets. Mark any available smaller set as a diagnostic when it fails the decision rule. Missing rows and zero effects are distinct.

### 4.4 Why the pair can change even though credit stays equal

For Train pickup, inspect only the **full target pair** Station and Arrival time on empty background. Focus is allowed even when the current active set omits one or both. Mark the operand corresponding to the intersection of the current active set and this pair. Explain that the Hotel memory is outside this calculation. For other tasks use their corresponding pair. The four numbers come from `dl.explain`.

| Pair operand | No lookup | One perfect lookup |
| --- | --- | --- |
| Neither | 0 | 0 |
| Station only | 0 | 1 |
| Time only | 0 | 1 |
| Both | 1 | 1 |
| Pair interaction | +1 | −1 |
| Shapley credit, station | 1/2 | 1/2 |
| Shapley credit, time | 1/2 | 1/2 |

For this two-player game let `v00, v10, v01, v11` be the four rows. The interaction is `v11 − v10 − v01 + v00`. Station credit is `[(v10 − v00) + (v11 − v01)] / 2`. Time credit exchanges 10 and 01. The sum of credits equals the target score minus baseline. The first condition requires both. In the second, either fact unlocks the other. Each is still equally likely to be pivotal over both arrival orders.

In larger games show the engine's Shapley interaction index, target, fixed background and estimator. Do not apply this two-item shortcut to an arbitrary pair inside a larger game. Do not present half credit as the result of turning off a chip or as the probability of the item appearing in a future.


## 5. Code structure and shared selection

Use React, TypeScript in strict mode, Vite, a typed fetch client, a query cache such as TanStack Query, native DOM/SVG for controls and plots, and Three.js for the city layer. Use a reducer for interaction state. Prefer scoped CSS with variables. Use Vitest and Testing Library for components, Playwright for browser flows and pytest for the bridge. Pin compatible versions and commit a lockfile. Follow equivalent tooling already present if the checkout has grown a frontend.

| Proposed location | Responsibility |
| --- | --- |
| `web/src/app/` | Boot mode, routes, layout, error boundary, study switcher |
| `web/src/model/` | Generated transport types, runtime parsers, selection reducer, formatting and pure selectors |
| `web/src/sources/` | `KyotoSource` over checked JSON and `StudioSource` over same-origin fetch, shared query keys |
| `web/src/scene/` | District art, WebGL group, projection fallback, port geometry, path layer and camera lifecycle |
| `web/src/experiment/` | Score, arm switch, chip rail, evidence inspector, pair operands and guided playback |
| `web/src/research/` | Matrix, set browser, marginals, attribution, recovery, sensitivity, frontier, compare, provenance |
| `web/src/setup/` | Case, trace, review, design, plan and run status forms |
| `web/tests/` | Fixture validators, component tests, browser flows and deterministic screenshot baselines |
| `src/dreamlab/studio/` | Optional launcher, request validation, workspace catalog, job runner, SDK facade and projections |
| `tests/studio/` | API contract, offline workflow, isolation, artifact and concurrency checks |
| `examples/kyoto/`, `tools/build_kyoto.py` | Offline example and deterministic demo exporter. Adapt root paths if moving the supplied script. |
| `docs/studio/` | Setup, privacy, read model schema, accessibility, reproduction and acceptance matrix |

Keep a single source of truth for the current experiment. Components receive presentation models. They have no filesystem, SDK, SQL, raw CSV or direct fetch logic. The renderer consumes a district ID, status, emphasis, camera and lighting. It has no ability to decide whether a task succeeded.

### 5.1 Selection model

```ts
type Id = string
type Lens = "overview" | "evidence" | "math" | "matrix"
type RowScope = {kind: "task", id: Id} | {kind: "law", id: Id}

interface Selection {
  source: "kyoto" | "studio"
  analysis: Id
  arm: Id
  law: Id
  active: readonly Id[]
  focusTask: Id | null
  inspectedItem: Id | null
  lens: Lens
  target: readonly Id[] | null
  versus: readonly Id[] | null
  diagnosticMode: boolean
}

interface Presentation {
  yaw: Readonly<Record<Id, number>>
  emphasis: {kind: "item" | "task", id: Id} | null
  theme: "system" | "night" | "day"
  motion: "system" | "reduced"
  playback: "idle" | "playing" | "paused"
  generation: number
}
```

Use opaque handles for local routes. Canonicalize active sets, targets and comparison sets in the backend's source order. Validate membership and duplicates. An empty array is the empty set. Null is no selection. Never derive identity by joining raw IDs with a delimiter. A structured query key should include source, immutable analysis identity, arm, law, canonical arrays, task and any table filters. An active selection is independent of transient hover, an animation, the last pointer position or the selected page of results.

| Event | Transition | Guard or consequence |
| --- | --- | --- |
| Open Kyoto | All active, `none`, `uniform`, overview, no inspection | Validate bundle version, unique keys and complete coverage before showing numbers |
| Toggle memory | Update set and inspected item atomically | Only choose a measured set allowed in current mode. If unavailable, offer a swap or diagnostic inspection. |
| Inspect item | Change inspected item without changing active set | Can inspect an absent memory. Keep the direction with minus without. |
| Open task | Update focus and evidence lens | If no inspected item, default to the first missing support or the first relevant fact where labels exist |
| Change condition | Replace arm, keep the same set and task when supported | Refresh all scores and explanations together. A search-only arm displays an explicit “Preload ignored” notice. |
| Change law | Keep the task cells and update aggregates, weights, comparisons and explanations | Selecting an existing law makes no new run. Editing weights is a separate operation. |
| Open math | Resolve a valid target with its fixed background | Kyoto uses the task pair. Studio shows available targets explicitly. Never silently switch the game. |
| Pin comparison | Save canonical right-side set | Requires the same analysis, arm and law for the contrast. Use comparison tools across runs. |
| Back | Math to evidence, evidence to overview, matrix to its origin | Restore prior focus, selected task when appropriate, and scroll position |
| Open another run | Cancel requests, timers and transient state, derive defaults from capabilities | Never reuse labels from the previous run. Clear invalid selection dimensions explicitly. |
| Reset | Cancel playback and restore this study's initial state | No mutation of any run or case on disk |

Use one transaction for a new selection and its dependent results. During local loading present a labeled pending state, or show the last committed selection with a clear busy indicator until the new one is ready. Never combine a newly selected heading with the previous score. Abort superseded requests and ignore every response whose generation no longer matches, even if the abort races. A 404 or missing operand must not roll back unrelated controls.

### 5.2 Minimal source boundary

Both sources should provide a study descriptor, a selection snapshot and an explanation on demand. Studio additionally exposes paged tables, jobs and run operations. Gate controls by returned capabilities. Keep separate transport parsers. The special Kyoto fixture intentionally carries fewer fields than the local research model.

```ts
interface ExperimentSource {
  describe(signal: AbortSignal): Promise<Study>
  snapshot(s: Selection, signal: AbortSignal): Promise<Snapshot>
  explain(s: Selection, scope: RowScope, signal: AbortSignal): Promise<ExplanationView>
}
```

`Study`, `Snapshot` and `ExplanationView` are UI models defined by sections 6 and 8. Do not make a synthetic request for a backend-only feature when running statically. A missing capability removes the action, or disables it with a reason if the action is essential to interpreting the result.

## 6. Static integration that can ship first

### 6.1 Reproduce the results

From a checkout with the Python backend installed in the active environment, run the following from the unpacked handoff root. No provider configuration or running server is needed.

```sh
python -B tools/build_kyoto.py
```

The script verifies the reviewed inputs, writes a temporary frozen case and run, analyzes, persists a report, reloads it through the SDK, projects the permitted fields, checks numerical invariants and compares JSON against the reference. It should print `PASS | 48 cells | 16 scenes | 24 marginal effects | 6 pair explanations | 0 external calls`. To inspect a candidate without overwriting the reference use `python -B tools/build_kyoto.py --write candidate.json` with a fresh destination. Do not silently regenerate expected files as part of test execution. Keep input fingerprints pinned.

The following SDK sequence also works when starting from just this document and the two files in Appendix A.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import dreamlab as dl

example = Path("examples/kyoto")
with TemporaryDirectory() as scratch:
    root = Path(scratch)
    frozen = dl.freeze(example / "authored.json", out=root / "case")
    plan = dl.plan(frozen, dl.load_design(example / "design.json"))
    assert plan.logical_observations == 48
    run = dl.run(plan, out=root / "run")
    assert run.complete and run.manifest["accounting"]["external_calls"] == 0
    analysis = dl.analyze(run)
    dl.report(analysis)
    saved = dl.load_analysis(dl.load_run(root / "run"))
    pair = dl.explain(saved, arm="none", target=("station", "time"), task="pickup").to_json()
    assert pair["shapley"] == {"station": "1/2", "time": "1/2"}
    # Project only the reviewed demo fields here, before the temporary folder closes.
```

### 6.2 Exact static wire format

Use `schema = "dreamlab.kyoto-scene/1"`, `engine` from `dl.__version__`, `synthetic = true` and `scoreKind = "analytic_coverage"`. The input is immutable JSON. Numeric scores and deltas are reduced rational strings such as `"0"`, `"1"`, `"1/3"` and `"-1"`. Counts are integers. No browser arithmetic determines support coverage, winning sets, Shapley values or recoverability.

| Field | Required value or object shape | Source |
| --- | --- | --- |
| `source` | Exact approved synthetic sentence | Event e01 |
| `facts[]` | `{id,label,value}` in station, time, hotel order | Reviewed labels and extracted texts |
| `tasks[]` | `{id,label,request,pair,art}` with ordered pair IDs and art enum | Reviewed metadata in section 3 and task requests |
| `law` | `{id,origin,weights}`, weights indexed by task | `analysis.law("uniform").p` |
| `arms[]` | `{id,kind,rho}` with null rho for none | `plan.arms` |
| `states[]` | `{arm,active,score,covered,results:[{task,score,state}]}` | `sets` rows joined to `cells` by arm, set and task |
| `impacts[]` | `{arm,background,item,without,with,delta}` | `marginals` filtered to the uniform law |
| `details[]` | `{arm,task,target,scope,background,baseline,target_score,efficiency_residual,shapley,interactions,operands}` | `dl.explain(...).to_json()` per task pair and arm |

Within `details`, `interactions[]` contains `{index:"sii",pair,value}`, `operands[]` contains only `{initial,value}`, and `shapley` is keyed by player ID. The fixture has 16 states, each with three task results, 24 unique law-conditioned marginal rows and six pair explanations. Validate all references and uniqueness. Do not rely on server array position for joins.

Example state from the demo projection, formatted compactly for review.

```json
{
  "arm": "one",
  "active": ["station", "hotel"],
  "score": "1",
  "covered": 3,
  "results": [
    {"task": "pickup", "score": "1", "state": "recovered"},
    {"task": "checkin", "score": "1", "state": "recovered"},
    {"task": "route", "score": "1", "state": "covered"}
  ]
}
```

During export mark a binary zero as `missing`. A one with a no-lookup zero at the same set and task is `recovered`. Other ones are `covered`. This comparison is specific to these two reviewed analytic arms. Reject any non-binary cell or drift in metadata. In the client, look up the selected state and retrieve the impact row keyed by the arm, item and remaining background. Look up the two corresponding states to get the with/without counts. Show the pair details for the **selected task and arm**. A camera update never reloads the bundle.

### 6.3 Deployment contract

Create a public build target whose imports reach only the demo, its allowlisted assets and common components. Bundle or load the scene JSON from the same origin. Support a repository subpath and a page reload without server rewrites, for example via hash routes. A deep link may encode only the enumerated demo IDs, flags and theme. Invalid parameters reset safely. A missing, mismatched or malformed fixture shows **“The demo results could not be verified. Reload the demo.”** Keep a functional retry. Never fill gaps with hardcoded defaults.

The static site must never probe localhost, inspect a filesystem, call an LLM, request a token, register analytics or initialize an experiment. Deploy an allowlisted build directory. Inspect the actual output, source maps and network log for accidental test fixtures, full case JSON, Python objects, keys, disallowed metadata or local API calls. The approved displayed facts and relationships are intentionally public synthetic content. They are the only exception to positional labels for this demo.


## 7. Local integration with the existing Python engine

### 7.1 Runtime boundary

The inspected repository exposes a Python SDK and a CLI. **Implement the HTTP layer described here.** Add an optional `studio` Python extra with FastAPI and Uvicorn, or an equivalent typed same-origin adapter. Add a separate `dreamlab-studio` entry point with lazy optional imports. Keep ordinary `import dreamlab`, the engine tests, and all existing CLI commands working without Node, web packages or a running service. Do not fork the engine, shell out to the CLI, parse terminal text, use a database from JavaScript, or introduce a second store of measured values.

A proposed installed workflow is shown below. These are implementation targets for a checkout containing the new feature.

```sh
python -m pip install -e '.[dev,studio]'
npm --prefix web ci
npm --prefix web run build:studio
dreamlab-studio --workspace ./studio-work --port 8765
```

Serve the production bundle and `/api/v1` from the same origin. Development can proxy API traffic through a loopback-only Vite server with a checked development origin. The launcher creates or opens an explicit private workspace. It may register existing study roots via separate operator flags such as `--runs-root` and `--cases-root`. Make external roots read-only by default. Support a read-only session, disabling mutations both server-side and in controls.

The current Hatch wheel includes `src/dreamlab`. Package built assets under `src/dreamlab/studio/static/` through an explicit release step or Hatch build mapping. Keep JS source and the lockfile reproducible in source releases. Decide whether to ship compiled assets in the base wheel or a separately versioned distribution before release. Default here is compiled assets in the wheel, optional web runtime dependencies and no Node install for wheel users. Test a wheel from outside the repository. If assets are absent in a development checkout, print a specific build command.

### 7.2 SDK calls and ownership

| User operation | Existing API | Integration rule |
| --- | --- | --- |
| Author case | `dl.freeze(path, out=case_dir)` | Validate the strict JSON via the engine. Use a new output directory. |
| From trace | `dl.from_trace(path, session=..., through=..., builder=..., budget=dl.Budget(...), redaction=..., provider=...)` | Use a real event ID, use the chosen prefix only, persist the draft privately via `draft.write(out)`. |
| Review and freeze | `dl.freeze(draft, out=case_dir, accept_provisional=False)` | Leave original proposal and metadata intact. Expose explicit provisional acceptance with its label. |
| Open case | `dl.load_case(case_dir)` | Verify and bind the matching frozen case before disclosing optional local text. |
| Plan | `dl.plan(frozen, dl.load_design(design_path), adapters=registry)` | Bind the selected registry once and retain the digest. Display `plan.summary["counts"]` verbatim with human labels. |
| Run | `dl.run(plan, out=new_run_dir, adapters=registry, workers=1)` | Execute in a worker job. Check `run.complete` and manifest counts. |
| Open run | `dl.load_run(run_dir)` | Engine validates the manifest, plan and database seal. Surface integrity failures and block analysis. |
| Resume | `dl.resume(run_dir, adapters=registry, case_dir=verified_dir, retry_uncertain=False, workers=1)` | Only for an owned writable run with the original bindings. Keep retries of uncertain calls off unless explicitly approved. |
| Analyze and persist | `a = dl.analyze(run, name=name, partial=False)` then `dl.report(a)` | Persist explicitly. Calling analyze alone does not write the report. Use distinct analysis names for partial and final runs. |
| Open analysis | `dl.load_analysis(run, name=name)` | Recomputes from saved settings and checks identity. Missing default may compute an unsaved view. Label its persistence correctly. |
| Explain | `dl.explain(a, arm=arm, target=ids, task=q).to_json()` or `dl.explain(a, arm=arm, target=ids, law=w, versus=other).to_json()` | Task XOR law. A comparison set is legal only with a law. Use operand sets, scope and background as returned. |
| Reweight | `dl.reweight(run, dl.load_laws(path, normalize_counts=flag), name=new_name)` | Persists a separate analysis. No reader or search calls. The name cannot be default. |
| Compare | `dl.compare(left_run, right_run, require_parity=flag, id_map=mapping)` | Preserve ordinary comparison and strict parity as separate user intents. |
| Aggregate | `dl.aggregate(analyses, treatment=(arm, ids), baseline=(arm, ids), law=law)` | One case per run in this revision. Respect sibling groups and the engine's reported population. |
| Export | `dl.export_public(a, new_dir, synthetic=False)` | Engine-owned positional anonymization. Review and package only that fresh output. |

Keep SDK objects in the Python process. Do not serialize their dictionaries wholesale. A lazily constructed cache may retain a bounded number of verified immutable analysis objects per workspace, keyed by run handle, verified revision, name and analysis ID. The same backend run ID can exist in different folders. Handle collisions explicitly. Reload after a run changes, cache expiry, workspace reopen or integrity concern. Invalidate partial views on resume. Honor disk changes before mutations and downloads. Do not recompute or verify an entire run on every pointer movement.

### 7.3 Workspace and jobs

- Resolve the workspace root once. Generate internal handles for drafts, cases, designs, plans, runs, analyses, jobs and downloads. Store the catalog and operation records separately from the engine's case and run directories. Map handles server-side. Never accept arbitrary client paths, globs, output filenames, commands, class names or provider URLs.
- Discover runs by a bounded scan of authorized roots for the required artifacts. Provide a rescan action. An invalid or unloaded run gets a status and a next step, never a guessed score. Treat imported directories and manifests as untrusted. Enforce canonical containment including symlinks and nested artifacts. Do not let a manifest's relative case reference escape a registered case root. Always pass a verified `case_dir` to resume.
- Separate read jobs from work that changes disk or could call a provider. Use a bounded queue. Start with one mutation per workspace and one writer per run, across processes. Protect idempotency and allocate output destinations before dispatch. Losing an HTTP connection does not start a second run or cancel one already in flight.
- Operation phases are `queued → validating → running → analyzing → reporting → succeeded` as applicable. Also support `incomplete`, `failed`, `interrupted` and `requires_action`. Include the backend status separately. If the engine lacks a live counter, use an indeterminate activity indicator and elapsed time. Keep the plan total separate from the number of finished observations. The runner writes the manifest at boundaries.
- Poll a job after 0.5 s, then every 1–2 s while visible, with bounded backoff for connection errors. End polling on a terminal state. Keep a persistent job handle for reconnect. A closed tab only stops observation. Do not advertise cancellation of a provider call without a supported mechanism.
- After a process interruption, reconcile stored jobs with the engine artifacts and owner state. Offer resume when supported. Never mark an uncertain call as free or replay it by refreshing. `retry_uncertain=true` is a separate, explicit action with the potential duplicate cost shown. If reporting alone failed, retry reporting against the same saved run.
- Prevent signature drift. Revalidate the plan digest against the frozen case, design and adapter revisions immediately before execution. Any changed input invalidates the plan and its confirmation.

## 8. Proposed API and local read models

### 8.1 Common rules

Prefix all paths below with `/api/v1`. Use strict JSON bodies with unknown fields rejected. Generate TypeScript types from checked OpenAPI and validate incoming responses at runtime. File inputs, where enabled, use bounded multipart uploads into private staging with server-assigned names. Never accept file-system paths in JSON. Only the local review surface may read the specific editable input it needs. All other results use separately allowlisted projections.

Read responses use `{"schema":"dreamlab.studio/1","data":...}`. Errors use the same schema with `error` in place of data. A queued operation responds 202 with `{job,phase,resource?}` under data and a polling location. Immediate creation can use 201. GET and pure query POSTs have no execution effects. All state-changing POSTs require a unique `Idempotency-Key` and session verification. Bind the key to the authenticated session, operation and canonical request. Same key and payload returns the original job or result. Same key with changed payload returns 409. Never automatically retry execution on an ambiguous timeout.

There is no public unauthenticated experiment endpoint. Expose capabilities including `readOnly`, `canCreate`, `canResume`, `canExport`, `canRevealText`, available readers, available recovery kinds, FTS5 status, registered provider aliases with evidence class and maximum configured limits. Per-study availability further restricts global capabilities.

### 8.2 Routes to implement

Braces denote server-generated handles. Strict schemas for case, design and law input objects should reuse the existing engine schemas. A source handle below identifies a registered example or a staged file of a verified kind.

| Method and path | Input | Successful result |
| --- | --- | --- |
| `GET /capabilities` | None | Engine/API versions, allowed features and limits |
| `GET /runs` | Optional cursor, limit, status | Run summaries with handle, safe display label, status, counts and available analyses |
| `POST /catalog/rescan` | Empty object | Job to validate and refresh registered roots |
| `GET /runs/{r}` | None | Run metadata, accounting, failures by code, revision, compatible actions |
| `POST /sources` | Multipart file, kind `trace`, `case`, `design` or `laws` | Staged source handle and parse status. For a trace expose permitted session and checkpoint IDs only. |
| `POST /drafts` | `{source,session,through,builder,budget,redactionProfile?,providerAlias?}` | Job returning draft handle, status, reasons and provisional flag |
| `GET /drafts/{d}` | Review scope required | Private review projection, revision, editable case, task decisions, safe proposal diagnostics |
| `POST /cases` | Exactly one of `{source}` or `{draft,revision,caseEdits,review,acceptProvisional}` | Verified frozen case handle, safe summary and warnings |
| `POST /plans` | `{caseHandle,designSource,registryAlias?}` | Plan handle, digest, counts, caps, arm summaries, evidence and warnings |
| `POST /runs` | `{planHandle,expectedDigest,workers,confirmation?}` | Job returning run handle, manifest status and final counts. Execution only. |
| `POST /runs/{r}/resume` | `{expectedRevision,workers,retryUncertain,confirmation?}` | Resume job and refreshed revision |
| `POST /runs/{r}/analyses` | `{name,partial,epsilon?}` | Analyze and persist job returning analysis handle and warnings |
| `POST /runs/{r}/reweight` | `{lawsSource,normalizeCounts,name,epsilon?}` | New analysis job over unchanged run |
| `GET /jobs/{j}` | None | Phase, timestamps, authoritative counts if known, result handle or safe failure |
| `GET /analyses/{a}` | None | Study descriptor with capabilities |
| `POST /analyses/{a}/snapshot` | `{arm,law,active,inspectedItem?,focusTask?,taskCursor?,limit?}` | One coherent selection, page of task outcomes, item effects and provenance |
| `POST /analyses/{a}/table` | `{table,filters,sort?,cursor?,limit?}` | Whitelisted typed rows, total where known, next cursor and units |
| `POST /analyses/{a}/explain` | `{arm,target,task}` or `{arm,target,law,versus?}` | Explanation view with operands and optional contrast |
| `POST /analyses/{a}/lineage` | `{lineageHandle,cursor?,limit?}` | Formula, coefficients and linked parent operands or trial summaries |
| `POST /analyses/{a}/reveal` | `{kind,ids}`, explicit local permission | Only selected memory text or request from a verified matching case |
| `POST /compare` | `{leftRun,rightRun,requireParity,idMap?}` | Sanitized ordinary comparison or parity checks and safe first mismatch |
| `POST /aggregate` | `{analysisHandles,treatment,baseline,law}` | Engine group-level summary with counts and uncertainty if available |
| `POST /analyses/{a}/exports` | `{kind:"public"}` | Job returning a short-lived download handle for an inspected public bundle |
| `GET /downloads/{h}` | Session-bound handle | Attachment, strict MIME and expiry, no directory listing |

Offer local report viewing as structured tables and escaped text. For a private Markdown download, add a separately authorized local operation behind **Private report**, bound to a known report for this analysis. Keep it outside the public workflow. Never serve a run directory as static content. A user requesting an existing persisted analysis can use its handle from the run detail. For a run without an analysis in a read-only root, allow an in-memory default via `dl.load_analysis` if the run is complete and label it **Unsaved view**.

### 8.3 Data projections

A **study descriptor** includes opaque run and analysis handles, revision, synthetic flag if known, analysis name, partial flag, budget, decision-family completeness, ordering, single-task status, memory IDs in source order and costs, task IDs in task order with verification level, law IDs with origin and exact task weights, arm descriptors, table availability, warnings and valid initial selection. Paginate catalogs if large. Source IDs may be sensitive. Keep them within the authorized local session. Use positional display names until a user chooses to reveal text. Absent a verified case, keep the ID-only experience usable.

For each arm include `id`, `reader`, `scoreKind`, `evidenceType`, safe recovery settings, `repeats`, `blocks`, `finalLimit`, `aliasEmpty`, `deterministic` and `estimateLabel`. Use `plan.arms` and `analysis.estimate_label(arm_id)`. Derive names for known enum values, retain unknown values as literal labels and disable interpretations that require knowledge of them. Never assume the first arm is a no-lookup baseline.

Use a uniform measurement DTO for the local API. The following types describe the required semantics. Use tagged unions for row-specific fields in generated clients.

```ts
type Metric =
  | {status: "complete", decimal: string, exact: string | null,
     basis: "analytic" | "evidence" | "behavior" | "sampled", unit: "score" | "difference" | "variance" | "se"}
  | {status: "missing" | "unmeasured" | "unavailable", reason: string}

type TaskResult = {
  task: Id
  score: Metric
  weight: string
  observed: number | null
  planned: number | null
  aliasOfEmpty: boolean
  lineageHandle: Id | null
  verification: string
  presentation: "covered" | "missing_support" | "recoverable" |
                "fractional" | "behavior" | "unknown"
}

type Snapshot = {
  analysis: Id
  revision: string
  arm: Id
  law: Id
  active: Id[]
  eligible: boolean
  cost: number
  aggregate: Metric
  estimateLabel: string
  tasks: TaskResult[]
  nextTaskCursor: string | null
  totalTasks: number
  impact: null | {
    item: Id, background: Id[], with: Metric, without: Metric, delta: Metric,
    withEligible: boolean, withoutEligible: boolean
  }
  warnings: string[]
}
```

An illustrative Atlas request to the snapshot endpoint is shown below. The first exact-two set is eligible. The smaller set used in the effect is diagnostic.

```json
{"arm":"cov0","law":"uniform","active":["m01","m02"],"inspectedItem":"m02","focusTask":"q01"}
```

Expect an aggregate with exact `"1/3"` and complete task scores 1, 0, 0 in q01–q03 order. The impact background is `["m01"]`. With is 1/3, without is 0, delta is +1/3. Mark `withEligible=true` and `withoutEligible=false`. If the design measured decisions only, show the unavailable operand rather than treating it as zero.

**Resolve the display state before rendering.** Keep the raw score and its presence separate from any status label. A completed binary coverage score of zero means missing support. A null or incomplete cell means unknown. A value strictly between zero and one represents fractional coverage. For the analytic ideal-one case, label a value of one recoverable only if the corresponding no-lookup condition on identical inputs is known to be zero. With no comparable baseline use the numeric coverage label alone. For evidence coverage use actual recovery records where present. For graded behavior always show the measured score with its reader class. Show no recovery path unless evidence identifies the recovered item. The static source extends the local view with the reviewed task pairs, source quote, exact covered count and per-item counts. Keep those optional in the shared UI model.

**Projection algorithm**

1. Validate the handle, revision, arm, law, task, memory IDs and set membership in `a.table.union`. Reject duplicates. Use `a.table.order(frozenset(ids))` for canonical order. Never enumerate a powerset in the client.
2. Read the matching `a.tables["sets"]` row by arm, law and set. Copy its `eligible`, cost, score, label and ties. Resolve diagnostic status against the measured family. Restrict winners to eligible decisions.
3. For each requested task use `a.table.cell(arm, frozenset(ids), task)` and `a.table.cell_key(...)`. If an arm has `alias_empty`, all initial sets resolve to the same stored observation. Keep the selected IDs in state. Do not multiply reader attempts, trials or the effective sample size.
4. Use the matching law's weights and authoritative set score across **all** tasks. A filtered or paged task list never changes the denominator. Show a focus task even if it is on a different page, via a keyed fetch or targeted page.
5. Join the marginal by arm, law, item and canonical background. Get eligibility of both sides separately. For task-level effects use the row keyed by task instead of law. If no measured comparison exists, describe which operands are required. A missing impact object must carry a warning when an item was requested.
6. Use exact fractions from Python only where the underlying metric is exact. Serialize finite decimals as strings with documented precision. For behavioral means keep `exact=null` even if the SDK uses Fraction internally. Distinguish a deterministic program's exhaustive optimum from the representation of its graded mean. For Monte Carlo estimates do not imply exactness from rational intermediate values. Keep probabilities, counts and costs in their own types.
7. Render percentages to one decimal for research, whole percentages for the public score and full available precision on disclosure. Use percentage points for differences on a percentage scale. Include a sign for nonzero effects. Avoid “−0” and display tiny nonzero values with a threshold or extra precision. Sort numerically on the server before rounding.
8. Return warnings and data from the same immutable analysis. If a sealed run changes while preparing a response, invalidate and ask the client to reload. Never expose SDK exceptions, database paths or provider payloads.


### 8.4 Explanation, table and lineage views

**ExplanationView** carries `arm, score_kind, scope, target, background, task, law?, baseline, target_score, shapley, interactions, operands, efficiency_residual, complete` and optional design, verification, sampling, task ledger and contrast fields. Deserialize from `dl.explain(...).to_json()`, applying the same numeric and privacy rules as the snapshot. Keep task and law scopes distinct. In a law contrast show `contrast.left` minus `contrast.right` with `contrast.total`. The target score is an absolute value. An explanation may evaluate a target together with its fixed background. Always display the actual sets in the returned contrast.

Task operands can include trial references, shared observation references, outcome counts and a representative list of evidence traces. This version includes **at most the first** matching trace per operand in that list. Label it “Example trace.” A pure analytic arm can have no lookup trace. Do not animate a fabricated search or present a single trace as the summary of every repeat. Use sanitized per-trial projections from the verified analysis for deeper local drill-down.

Allow the following table names when the analysis includes them. Only allow known filters, sort columns and operators per table. In particular, distinguish the two kinds of interaction indexed below.

| Backend table | Main row dimensions | UI use |
| --- | --- | --- |
| `cells` | Arm, initial set, task, alias flag | Task scores, replicate SD, observed/planned counts, outcomes |
| `sets` | Arm, law, set, eligibility | Budget, weighted score, replicate SE, winner, ties, estimate label |
| `marginals` | Arm, task or law, item, background | With, without, delta, task variance and positive/zero/negative mass when present |
| `swaps` | Arm, task or law, item_i, item_j, background | Score i minus score j, cost difference and whether costs match |
| `shapley` | Arm, scope, task or law, target, background, player | Baseline, credit, method, draws, Monte Carlo SE, efficiency residual |
| `interactions` | Arm, task or law, pair, index, background, target where relevant | `second_difference` for one background, `sii` for the target-level index |
| `budget_marginals` | Arm, law, item, optional versus, scope | Budget marginal, restricted backgrounds or average swap, correctly labeled |
| `frontier` | Row type, arm where applicable, law, family, recovery | Best fixed, after-reveal value, empty baseline, supplied policy, grid and envelope |
| `recovery` | Baseline, treatment, set, task or law | Score difference, rescue, harm, before/after evidence and retrieval details |
| `sensitivity` | Arm, row type, law pair or mixture | Swap reversals, ties, winner overlap and adaptation gain |

Start with 50 rows per page and a server limit of 200. Use an opaque cursor bound to the analysis revision, filters, sort and a stable tie-breaker. Reject stale cursors. Support typed POST filters even for empty arrays. Return an explicit “not produced by this design” capability for absent tables. Never treat missing columns or rows as numeric zeros. Expose `a.warnings` and optional `a.cross_fits` through allowlisted fields.

Link table rows using their own `lineage_key` when present. Index `a.lineage` by the engine's metric IDs, then return per-session handles. Show formula name, coefficients, values and child operands. Drill from expected score to weighted task scores, to a cell and its contributing trial summaries. Limit recursion depth and page wide fan-outs. Treat a missing link as unavailable. Lineage may contain rational strings for graded quantities internally. Preserve their behavioral display semantics.

## 9. Local research experience

### 9.1 Open a study

The study chooser lists Kyoto, registered examples and discovered runs. Display the case label, status, evidence class, analysis name, decision budget, total tasks and when the run was produced if available. Choose the persisted default when present. Otherwise show a named analysis selector or open an explicitly labeled in-memory result.

Start with the first available law, the first analytic no-lookup arm if available, and the first eligible measured decision in engine order. Prefer an explicitly supplied named decision when one is available and measured. Tell the user how it was selected. Never cherry-pick a high-scoring state for an imported study. The initial selection must not silently substitute an incomplete set for a complete one. Show a partial banner when applicable.

Keep a persistent summary with the active set and cost, arm and recovery type, task law and origin, exact or at-most budget, outcome type, verification level and analysis status. A smaller **Evidence** disclosure can carry seed, plan reference, order blocks, repeats, deterministic flag, provenance and warnings. Surface consequential warnings such as provisional labels beside the primary score.

### 9.2 Generalizing beyond Kyoto

Use the same synchronized inspector for arbitrary histories. For one to three tasks, offer a neutral city representation with system-generated labels, using distinct procedural silhouettes. Reserve Kyoto landmarks and the Hotel Sora story for their fixture. With more than three requests, default to the parallel matrix. The optional city viewport can pin up to three columns and show “3 of N displayed · score uses all N.” Pagination never selects a different law.

Place memories down the left and tasks across the top. Each column shows its weight, measured outcome, verification and a compact status. Selecting a row inspects that item's effects across requests. Selecting a column opens the same evidence panel as a city. A second per-request row can show Δ for the inspected memory. Totals come from `sets` and `marginals`. Use a labeled diverging scale around zero and signed values for positive and harmful effects. Allow sorting by effect, source order or cost, with stable ties. Zero-weight requests stay visible and labeled.

For private studies never infer requirements from a sentence, a fetched ID or a positive grade. A support may be one of several sufficient alternatives. If the local operator makes reviewed support relationships available, label them as privileged evaluator annotations and group them as **all of these** within a set and **any one group** across sets. Require a verified case and an explicit evaluator-only local projection for this enhancement. In the baseline local build use measured per-item effects and actual traces instead. Do not confuse zero marginal effect with proof that a memory is unrelated. Suppress unsupported annotations whenever labels are unknown.

**Decision controls**

- For `at_most` allow a direct change only when the destination is a measured eligible decision. At a binding budget, offer measured replacements and their final cost. Use the engine's eligibility flags even when the arithmetic appears obvious.
- For `exact` keep the current valid set while a user stages a replacement. Highlight legal measured destinations. Apply the change atomically. A cost budget can need several items exchanged. Offer a searchable list of complete decisions as a fallback.
- **Inspect diagnostic sets** is an explicit mode. It permits measured ineligible sets with a persistent reason and disables “Choose as decision.” Closing this mode restores the previous eligible selection. Out-of-design sets get **“This combination was not measured”** with an option to prepare a new plan. No silent provider calls.
- A search-only condition shares an empty-input result. Retain the selected set to support arm comparison, mute preload paths and say “Search ignores the selected memories in this condition.” Show the shared observation once.

### 9.3 Research questions and interactions

**What changed when I kept this fact?** Show with and without scores with their exact sets, fixed other facts, cost, eligibility and signed delta. Provide a per-task strip showing where the effect was positive, zero or negative. When returned, display task variance and workload mass in each sign category. A budget average, an individual conditional effect and a Shapley value need separate labels and help text.

**Which facts work together?** Open a scoped attribution panel for a measured target. Show fixed background, baseline, target total and signed credit bars centered at zero. Add an efficiency check against the backend residual. Show the four-cell difference for a chosen pair on a fixed background if measured. Separately show the pair's Shapley interaction index when available. Label negative interaction as diminishing joint contribution on that game. It does not imply that either fact is individually harmful. Report local exact, global diagnostic and sampled results with their original method and scope. A sampled design stays sampled even on a small target.

**Does a different mix of requests reverse my decision?** Pin an eligible left and right decision. Use a law-level explanation with `versus` for a signed task ledger. Show request weight, left score, right score, difference and weighted difference. Their total must reconcile to the reported contrast, including when large positive and negative rows cancel. Switch laws on the same observations. For multiple laws show swap flip, same and tie counts, practical flips at the reported epsilon, winner sets and overlap. Display mixture origin and adapted versus common choice from `sensitivity`. Keep single-task cases labeled diagnostic. Do not infer future variability from one task.

**What did recovery change?** Select a recorded baseline/treatment pair. Compare the same initial set and named task or law. Show signed treatment-minus-baseline, rescue and harm, both-correct and both-wrong if available. Open a task to see initial, fetched/ranked, admitted, evicted, final, query count, stop reason and coverage before/after. Keep these lists distinct. A fetched candidate that was never admitted was not evicted from the preload. If scores reflect different readers, budgets or renderers, surface the differing axes and limit the interpretation.

**How costly is deciding early?** Put the following benchmarks under an advanced **Decision frontier** disclosure. Use returned fields, all tied sets and the exact comparison family. A restricted family earns the label **Best evaluated**. Keep the distinction between an exhaustive optimum, an in-sample maximum and a held-out selection procedure.

| Backend value | Plain-language label | Meaning under the same arm, law and family |
| --- | --- | --- |
| `E` | Start empty | Value of the empty initial set when measured, possibly diagnostic |
| `P` | Supplied choice | Value of the named decision chosen in advance |
| `B` | Best fixed choice | Maximum expected value among the allowed decisions |
| `W` | Choose after request | Weighted average of each task's best allowable choice |
| `B − P` | Selection gap | Improvement available through a better fixed choice |
| `W − B` | Commitment gap | Remaining gain from knowing the task before choosing |
| `B − E` | Preload gain | Improvement over starting empty in the same condition |

The decomposition `W − P = (W − B) + (B − P)` is valid for matched rows. Hide unavailable terms. A held-out estimate can be noisy. Do not clamp its signed gap to zero. In a recovery chart use `grid` points and `envelope_point` or `envelope_interval` segments for the analytic ideal-one benchmark. Mark tied breakpoints. Use only measured arm settings for actual condition changes. Do not interpolate lexical behavior or imply a new run exists for every slider position. If only the grid was reported, show discrete points and the engine warning. The fixed reference on a theoretical grid is distinct from a user's supplied policy.

### 9.4 Comparing and publishing studies

- **Reweight.** Edit a new named law file or import one. Include every task ID, even tasks with zero mass. Keep fraction strings and origin. Normalize counts only with explicit selection. Show denominator and mixture. Preview validation issues before creating a named analysis. After save show “Same observations · 0 additional reader calls.” The original analysis remains selectable.
- **Compare.** Ordinary comparison surfaces all differing axes. Strict parity uses the engine's parity checks and optional ID mapping. A mismatch is a result to inspect. Show the first difference with any private key values removed. For twin controls, expose `dl.twin_score` through an optional typed comparison action only when the paired run constraints are met.
- **Aggregate.** Select distinct histories, one law, a treatment arm/set and a baseline arm/set. Display the group-weighted mean, independent group count, histories per group and the precise reported population. Average siblings within a group before assigning group weight as the engine does. Use returned SD, SE and bootstrap interval only when available. Preserve notes. Reject duplicated histories and incompatible methods.
- **Export.** Generate a new `dreamlab.public/1` export with the engine. Preview the removal list and structural disclosure warning. Ensure package membership is confined to the fresh allowlisted output. Provide an explicit local download. No upload, publishing, sending, or restoration of original labels. Synthetic marking requires a verified example. The generic public export uses a different schema from the Kyoto scene bundle.


## 10. New experiment flow

Use a separate local route. Show a step indicator with the next available action and a clean summary of already frozen inputs. Use built-in Atlas for a short example. Make advanced controls progressively available. A user should be able to open an existing study without completing this flow.

### 10.1 Choose a source and checkpoint

**Authored case.** Select an example or import a `dreamlab.case/1` JSON file. Offer a schema-aware editor and a raw JSON view on the private authoring screen. Show event order, selected prefix, candidate spans and costs, task requests, field types, workload origins and budget. Isolate the evaluator's answers, tolerances and sufficient sets in a collapsed **Private evaluation** section. Validation errors must point at the exact field. Do not assume default values can be written back to an immutable source.

**Trace.** Import the supported trace format, select a session and choose a specific event ID through which to build. Treat the checkpoint as inclusive. Apply the configured redaction options in the engine. The selected prefix is the only content eligible for construction, measurement or study preview. Staging can discover available checkpoint identifiers. It must never pass later messages into previews of the selected history, logs, adapters, cache keys or semantic IDs. Remove raw temporary upload content when no longer needed. Show any full-source digest only in designated private diagnostics.

Start with rules. Offer recorded generation through a server-configured provider alias when available. Construction with an external provider requires a separate preflight and explicit consent before invoking `from_trace` because construction can itself make calls. Keep remote construction disabled unless the server can enforce scope, pricing and limits before invocation. For large inputs report the actual construction limit and offer an earlier checkpoint. No hidden truncation.

### 10.2 Review and freeze

Show draft status, reasons, candidate costs, source spans, task fields, support groups and verification badges. Distinguish an eligible draft from verified evidence. Preserve `original_case`, `original_digest`, proposals and provenance metadata server-side. Apply allowlisted edits only to the editable case and review, guarded by the current draft revision. Never let the client replace the preserved original or grant itself a verification label.

Example review object within a draft, to be adapted to actual task IDs.

```json
{
  "review": {
    "reviewer": "reviewer1",
    "tasks": {
      "q01": {"decision": "accept"},
      "q02": {"decision": "accept", "support": "unknown"},
      "q03": {"decision": "reject"}
    }
  }
}
```

Check every affected task after edits to evidence or answers. Let the backend apply rejections and validate the final law. When supports are unknown disable privileged coverage and offer a compatible behavioral reader. If provisional acceptance is chosen, show it persistently on the frozen case and results. A single-task diagnostic cannot support conclusions about alternative futures. Frozen inputs are immutable. Edits afterward create a fresh draft, new case and new plan.

### 10.3 Design and plan

- Budget is part of the case. Display unit `items` or `cost`, mode `exact` or `at_most` and limit. To change it after freeze, fork the case. The active-set selector only browses an existing design.
- Support importing `dreamlab.design/1`. Present coalition mode `decisions`, `downward`, `targets`, `full_game` or `sampled`, plus supported explanation scope, target lists, fixed background, pair controls, comparison sets, permutations, pair draws and supplied decisions. Hide invalid combinations and let the engine validate the rest.
- Include seed, source or balanced ordering, order blocks, arms, reader, recovery, rho where applicable, repeats, final limit, renderer, retries, max context and the explicit call and cost limits. Keep private content retention off by default. Surface a prominent retention warning before enabling it.
- Use registered readers and allowed provider aliases. The ledger reader is a deterministic program. Coverage with analytic recovery is distinct from evidence coverage over a retrieval trace. Ideal recovery belongs only with coverage. A recorded narrative in the included acceptance suite uses one repeat. Never treat replay of one recorded answer as independent evidence.
- **Plan before run.** Show `decisions`, `diagnostics`, `distinct_sets`, `tasks`, `logical_observations`, `analytic`, `reader_calls`, `retrieval_calls`, `external_calls_upper_bound` and `cost_usd_upper_bound`. Also show construction calls already incurred, per-arm estimates, quotas, warnings and digest. Explain worst case including retries. An unknown cost is never displayed as zero.
- Block execution on planner error. Suggest fewer targets, sampled credit or a smaller design when appropriate. Do not automatically raise a cap. No-tokenizer byte bounds can be conservative. Do not replace them with an optimistic browser token estimate.
- **Run** starts the confirmed plan once. Show real phase, counts when available, failures, shared observations, attempts and charged upper bounds from the final manifest. Allow reopening this view. When the run completes, continue with a separate analyze-and-report job if the user chose **Run and analyze**. Select its returned handle.

## 11. Error and privacy requirements

### 11.1 User-facing states

Map `dl.DreamLabError.to_json()` to a safe code, stage, optional safe object identifier, short message, remedy and allowlisted details. Use a separate namespace for UI/API-only errors. Do not treat numeric CLI exit codes as HTTP status codes.

| Condition | HTTP suggestion | What the UI does |
| --- | --- | --- |
| Malformed input, invalid law, absent checkpoint, invalid span | 422 | Focus the field, preserve edits and show remedy |
| `NEEDS_REVIEW`, `INSUFFICIENT_FUTURES` | 422 | Reopen review with affected task IDs |
| `UNKNOWN_SUPPORT`, `INCOMPATIBLE_ARM` | 422 | Explain the missing certification or incompatible combination |
| `PLAN_TOO_LARGE`, `CONTEXT_OVERFLOW`, `CONSTRUCTION_LIMIT` | 422 | Show required and allowed values when disclosed and links to relevant controls |
| `MISSING_OPERAND`, `INCOMPLETE_GRID` | 422 | Keep available measurements visible. State which comparison is unavailable. Offer a new plan. |
| `FTS5_UNAVAILABLE`, `PROVIDER_UNAVAILABLE` | 503 | Disable only dependent execution. Keep analytic and saved results usable. |
| `LIMIT_REACHED`, `UNCERTAIN_CALL` | 409 or job requires action | Show incurred and uncertain counts. Explain duplicate-charge risk before explicit retry. |
| `DESTINATION_CONFLICT`, stale revision, busy writer | 409 | Choose a new name, reopen the current state or observe the existing job |
| `HASH_MISMATCH`, `BOUNDARY_VIOLATION` | 409 or 403 respectively | Stop use of affected artifacts. Offer verified reload or a clean workspace. |
| Expired handle, forbidden request, invalid session | 404, 403 or 401 | Return to the local catalog or launcher without revealing a path |
| Network loss or unknown worker result | No response | Mark status unknown. Reconnect and inspect the job before offering further action. |

Distinguish **evaluated at zero**, **missing evidence**, **not measured**, **incomplete repeats**, **not supported by this design** and **hidden by privacy settings**. A numeric zero alone must never stand in for a failed measurement. For partial runs require explicit partial analysis and a new name. Keep an incomplete badge and suppress unearned winners. Show the actual engine's warnings for cross-fit suppression, single-task status and restricted comparisons.

### 11.2 Private by default

- Bind only to loopback. Require exact Host and Origin validation and a per-launch local session. A one-time launch secret can be conveyed in a URL fragment, exchanged for an HttpOnly, same-site session and removed before any navigation. Require a session-bound anti-forgery token for mutations. Reject arbitrary cross-site requests and permissive CORS. Never put credentials, case text, study names or raw IDs in query strings or access logs.
- Keep local responses private with `Cache-Control: no-store`. Do not write trace contents, answers, labels, sessions, local selection history or provider details to browser storage, crash reports, analytics, service-worker caches or public links. Persist theme and reduced-motion preferences only. Use opaque local navigation handles.
- Use same-origin assets, restrictive content security policy, text rendering for untrusted content and escaped Markdown. Avoid inline executable HTML. Use private filesystem permissions and bounded staged-file lifetimes. Do not let pasted material trigger tools, choose a path or configure a provider.
- The baseline installation has zero remote calls and zero spend. Only trusted local configuration may enable registered external adapters. Require explicit scope, limits, pricing, approved data boundary and per-operation confirmation for work that can incur costs. Disable such operations when those prerequisites are absent. Provider secrets stay in the server environment.
- Do not send private answer keys, grading tolerances, privileged supports or evaluation labels through reader-facing paths. The only authoring exception is the explicit local evaluator review surface. Preserve existing reader and retriever isolation. A task's private annotations must never affect the renderer's account of actual reader behavior.
- Never mark an entire run safe to publish because retention is off. IDs, structure, counts, hashes and workload weights can reveal details. Public export remains a separate reviewed action. Default to local download and make no external transmission.

## 12. Usability, performance and resilience

**Accessibility.** Target WCAG 2.2 AA. All actions must work using native controls without WebGL, pointer precision, hover or animation. Give toggle buttons stable accessible names for the memory and `aria-pressed` for whether it is active. Give the lookup switch the full explanation. Use a polite atomic live region for a committed summary such as “1 of 3 futures covered. Train pickup and Late check-in are missing the arrival time.” Avoid frame-by-frame announcements. Use visible focus, predictable tab order and non-color indicators. Support 200% zoom, high contrast, reduced motion and keyboard escape. Make matrix headers semantic and every plot available as a labeled data table.

**Engineering targets.** Measure these targets during release testing.

| Test | Target and mitigation |
| --- | --- |
| Static initial route | First meaningful labeled experiment within 2.5 s on a documented midrange mobile profile. Defer the 3D library and detailed geometry. |
| Interaction | Input to committed public score under 100 ms at p95 over 50 toggles. Never wait for animation to finish. |
| Rendering | Aim for 60 fps desktop and 30 fps supported mobile while rotating. Cap device pixel ratio at 1.5 initially. Reduce effects or switch to SVG if frame times persistently exceed the budget. |
| Idle | Render on demand, pause when hidden, stop completed animation loops. Dispose scene resources, observers, listeners and timers on navigation. |
| Local data | One coherent read per changed selection, cached results for repeated keys. No new SDK calls on drag or hover. Page large tables and virtualize large matrices. |
| Robustness | Test context loss, malformed fixture, refresh during job, stale response, narrow viewports, offline mode and a missing case directory. |

If a preset number of 3D scenes would obscure labels or make the UI slow, show a matrix with pinned cities. Never shrink dozens of districts into an unreadable skyline. No business logic may depend on frame timing.

## 13. Regression cases and acceptance numbers

The following fixtures were checked against the inspected Python revision while preparing this handoff. They provide reproducible backend expectations. They do not certify a frontend implementation. With the companion pack, run `python -B tools/check_backend.py /path/to/Dreamlab` using the environment in which that checkout is installed. This second script uses the existing repository examples, temporary directories, no credentials and no external provider calls.

### K · Kyoto

- **K01.** All 48 cell values, all 16 scene states, all 24 law marginals and all six pair explanations match the offline exporter. Exact analytic strings survive JSON round-tripping.
- **K02.** Remove time, inspect pickup, enable one lookup, return to overview. Score moves 3 → 1 → 3, time stays off after recovery, Directions remains covered and the bottom conditional effect moves +2 → 0. Removing all memories leaves zero even with lookup.
- **K03.** All full-pair credits are 1/2 per fact under either arm. Interaction is +1 without lookup and −1 with lookup. The selected row responds to chip toggles. The full-pair values remain stable under a change in which row is highlighted.
- **K04.** Stop playback at every step. Mutate the selection and advance the fake clock 30 seconds. No queued action overwrites the change. A horizontal drag never opens the inspector. A tap does.
- **K05.** Keyboard, pointer, touch and fallback paths produce identical outcomes. No public request to the studio API, provider, telemetry or localhost.

### A · Atlas

Use `examples/atlas/authored.json` and `examples/atlas/design.json`. Construct the other path with `examples/atlas/trace.jsonl`, session `demo`, through `e03`, builder `rules`, exact two items. Freeze separately. Verify strict parity with differing provenance. Both paths have three eligible pairs, four diagnostic sets and three tasks. No three-item state exists.

| Arm | Best fixed score | Evidence label |
| --- | --- | --- |
| `cov0` | 1/3 | Analytic coverage |
| `cov50` | 2/3 | Analytic coverage at ρ = 1/2 |
| `cov1` | 1 | Analytic coverage at ρ = 1 |
| `rules0` | 33.33…% | Deterministic program |
| `rules_search` | 66.66…% | Deterministic program with lexical replacement |

- **A01.** Each path has 105 logical observations. The plan shows 63 analytic, 42 planned reader invocations, 21 retrieval calls and zero external calls. On this revision the completed accounting records 21 reader attempts and 21 shared observations. Reproduce independently and display each metric under its correct name.
- **A02.** Three eligible choices tie on each arm. No single winner is promoted. Inspecting `m02` on `[m01,m02]` under `cov0` shows a diagnostic without-side with zero score, and delta 1/3.
- **A03.** Reweight via `examples/atlas/laws.json` and a fresh name. Adaptation gains for cov0, cov50 and cov1 are 7/20, 7/40 and 0. Existing observations and default analysis remain unchanged.
- **A04.** Aggregate rules_search against rules0 on that same pair over the single authored history. Mean difference is +33.33… percentage points. There is one independent group and no estimated SE. Do not draw a zero-width uncertainty interval.

### L · Ledger

Use `examples/ledger/authored.json` with `examples/ledger/oracle.json`, law `mixed`. This file has four analytic arms. There are 56 eligible triples, 37 diagnostics, 93 measured sets, six tasks and 2,232 analytic cells.

| Arm | Best fixed B | Every winning triple |
| --- | --- | --- |
| `none` | 3/5 | ABD |
| `half` | 47/60 | ABD |
| `nine` | 93/100 | ABD, ADG, ADH |
| `one` | 1 | ADG, ADH, AEG, AEH |

- **L01.** At no lookup the original supplied ABC scores 45%, best fixed ABD 60%, and choosing after reveal 100%. Show the 15-point selection gap and 40-point commitment gap.
- **L02.** Compare ADG on the left to ABD on the right under `nine` and `mixed`. P1 contributes −3/100 and T2 contributes +3/100. The other weighted effects are zero. The total is zero. Preserve both offsetting rows.
- **L03.** Render tied winners at the 9/10 breakpoint and all four winners at perfect one-item recovery. A first-winner field never replaces the full tied list.

### R · Search can hurt

Use `examples/ledger/reworded.json` with `examples/ledger/behavior.json`. The reader is a deterministic program. Its four arms are plain, search_only, fusion and padded. Expect 1,680 logical observations, since search_only measures six shared task observations and each of the other three arms measures 93 × 6.

- **R01.** On ABD under mixed, search_only scores 100%, fusion 85%, treatment minus baseline −15 percentage points. Do not assume retrieval combined with preloading must help.
- **R02.** For task P2, fusion fetched A, F, C, admitted F, evicted D and ended with A, B, F. C was fetched but did not enter the final set. Show the distinction. If this test changes, inspect SQLite FTS5 ranking and record the engine build before changing any expected numbers.
- **R03.** The six search_only cell rows use the empty set and alias all selected initial sets. Switching the initial set preserves the score and evidence ID for the same task. Do not fabricate extra measurements.

## 14. Delivery plan and release gates

| Milestone | Deliverable | Gate to advance |
| --- | --- | --- |
| F0 · Ground truth | Verify backend revision, run both reference scripts, commit fixture generation and parsing tests | Correct outcomes for K, A, L, R. Clean backend baseline. No live provider. |
| F1 · Complete vertical slice | SVG-backed Kyoto, all chips and paths, playback, synchronized focus, math inspector and mobile layout | All K tests pass from generated data. No Python server required. |
| F2 · 3D and polish | Volumetric landmarks, independent rotation, theme and motion support, accessible fallback | Reference silhouettes match. Keyboard, touch, reduced motion and context-loss checks pass. |
| F3 · Read existing studies | Optional local launcher, verified catalog, SDK adapter, snapshots, table paging and explanation | Open a real Atlas run and a real ledger run without changing them. Exact/diagnostic and alias behavior pass. |
| F4 · Research analysis | Matrix, pinned contrast, recovery, attributions, sensitivity, frontier, compare, aggregate and lineage | A, L and R gates pass end to end. A sampled and a partial case show honest labels. |
| F5 · Experiment lifecycle | Local import, draft review, freeze, plan, execute, resume, named analyses, reweight and redacted export | Both Atlas construction paths work via UI. No duplicate jobs, surprise retries, or private fields in exports. |
| F6 · Release | Public subpath build, local wheel and source build, user docs, test reports and demo capture | Clean install, browser, privacy, performance and existing backend regression checks pass. |

### 14.1 Test requirements for the coding agent

1. **Unit.** Test all 16 Kyoto states in source order and reordered input, 24 effects, 6 scoped explanations, integrity failures, duplicate IDs, sign formatting, nulls, aliases, task selection, keyboard and timeline interruption.
2. **Adapter.** Use pytest with temporary directories and actual SDK objects. Compare each snapshot and explanation to Python values. Validate multiple sufficient sets, unavailable supports, zero budget, unequal costs, absent table, sampled target, partial grid, zero-mass task, provisional narrative, declared mixture and a withheld held-out estimate. Preserve calculator and engine separation.
3. **Browser.** Test static and local builds separately. Use Playwright with a temporary workspace. Run Kyoto on keyboard and touch. Open Atlas, swap memories, inspect a diagnostic, switch arms and law, refresh, inspect ledger ties and the P2 trace. Test slow old responses after a fast new selection, two Run submissions with the same key, tab reconnect, a blocked uncertain retry and report-only recovery.
4. **Privacy.** Plant synthetic canaries in the suffix, answer keys, provider configuration and private directories. Assert absence in public output, static maps, ordinary result DTOs, browser persistence, errors and logs. Verify origin checks, read-only mode and path containment. Do not log the canaries. Test exports with a generated private study separately from the already-public Kyoto example.
5. **Rendering.** Capture both themes at 1440 × 900, 1280 × 720, 768 × 1024, 390 × 844 and 320 × 640. Cover all on, time absent, focused pickup, math, recovered, matrix and no-WebGL. Freeze animation clocks, seed decoration and inspect labels, clipped strokes, tap areas and text contrast. Keep a deterministic fallback screenshot suite alongside real GPU smoke testing.
6. **Package.** Run the repo's full tests, Ruff, mypy, wheel and sdist builds in supported Python environments. Run frontend typecheck, lint, unit tests, both builds and browser tests. Test a wheel outside the source tree and a static deployment below a path prefix. Include exact commands and observed results in a new frontend acceptance log. Separate locally observed results from CI or untested platforms.

### 14.2 Definition of done

A new visitor can see what forgetting one fact changes, inspect why, and see the same future recover in under 30 seconds. A researcher can reproduce a Python result by opening the corresponding arm, set, law, task and operands. An existing run opens without paid work. A new local run can be planned and executed explicitly. The public bundle contains only intended public data. The UI remains usable without 3D acceleration. The original CLI and SDK still work independently.

## 15. Handoff requirements

Return the changed files, documented launch commands, how to regenerate the approved scene, adapter contract, screenshot set, tested configurations and unresolved limitations. Add `docs/studio/acceptance.md` mapping each gate to specific automated tests or manual evidence. Include the engine revision, SQLite build and any data-dependent differences. Keep the existing backend implementation record separate. Do not describe any scripted, recorded, analytic or deterministic result as language-model performance.

The artifact supplied here is a build specification with checked research fixtures and visual references. The frontend, optional server and their acceptance tests are the work to implement.


## Appendix A. Complete synthetic inputs

Save these files as UTF-8 with LF line endings and a single trailing newline. When using the companion verification script keep the supplied formatting, because the reviewed input fingerprints are byte-sensitive apart from line endings.

### A.1 `examples/kyoto/authored.json`

```json
{
  "schema": "dreamlab.case/1",
  "case_id": "kyoto",
  "group_id": "kyoto-v1",
  "split": "dev",
  "session": "kyoto",
  "through": "e01",
  "events": [
    {
      "id": "e01",
      "seq": 1,
      "role": "user",
      "text": "I get to Kyoto Station at 8:20 PM. I’m staying at Hotel Sora."
    }
  ],
  "memories": [
    {
      "id": "station",
      "event": "e01",
      "start": 9,
      "end": 22,
      "cost": 1
    },
    {
      "id": "time",
      "event": "e01",
      "start": 26,
      "end": 33,
      "cost": 1
    },
    {
      "id": "hotel",
      "event": "e01",
      "start": 50,
      "end": 60,
      "cost": 1
    }
  ],
  "budget": {
    "unit": "items",
    "mode": "at_most",
    "limit": 3
  },
  "tasks": [
    {
      "id": "pickup",
      "request": "Where and when should my friend meet me?",
      "fields": {
        "station": "str",
        "time": "str"
      },
      "data": {}
    },
    {
      "id": "checkin",
      "request": "Which hotel should I notify, and what time do I arrive?",
      "fields": {
        "time": "str",
        "hotel": "str"
      },
      "data": {}
    },
    {
      "id": "route",
      "request": "Where does my route start and end?",
      "fields": {
        "station": "str",
        "hotel": "str"
      },
      "data": {}
    }
  ],
  "private": {
    "keys": {
      "pickup": {
        "answer": {
          "station": "Kyoto Station",
          "time": "8:20 PM"
        },
        "supports": [
          [
            "station",
            "time"
          ]
        ]
      },
      "checkin": {
        "answer": {
          "time": "8:20 PM",
          "hotel": "Hotel Sora"
        },
        "supports": [
          [
            "time",
            "hotel"
          ]
        ]
      },
      "route": {
        "answer": {
          "station": "Kyoto Station",
          "hotel": "Hotel Sora"
        },
        "supports": [
          [
            "station",
            "hotel"
          ]
        ]
      }
    },
    "laws": [
      {
        "id": "uniform",
        "origin": "assumed",
        "weights": {
          "pickup": "1/3",
          "checkin": "1/3",
          "route": "1/3"
        }
      }
    ]
  }
}
```

### A.2 `examples/kyoto/design.json`

```json
{
  "schema": "dreamlab.design/1",
  "seed": 17,
  "coalitions": {
    "mode": "downward",
    "explain": "each_feasible",
    "pairs": true
  },
  "ordering": "source",
  "arms": [
    {
      "id": "none",
      "reader": "coverage",
      "recovery": {
        "kind": "none"
      },
      "repeats": 1
    },
    {
      "id": "one",
      "reader": "coverage",
      "recovery": {
        "kind": "ideal_one",
        "rho": "1"
      },
      "repeats": 1
    }
  ],
  "limits": {
    "max_cells": 48,
    "max_remote_calls": 0,
    "max_cost_usd": "0"
  },
  "retain_content": false
}
```

## Appendix B. Copy this instruction into a coding agent

```text
Implement DreamLab Frontend V1 in the existing DreamLab checkout. Read this
whole specification, IMPLEMENTATION.md, docs/acceptance.md and the backend
contract first. Check the current branch and protect unrelated changes.

Use the existing Python SDK for every scientific result. The studio API and
frontend are new work. Build the public Kyoto experience first using checked
results. Keep the scene, parallel comparison and math inspector synchronized.
Then connect the same interaction to actual saved runs through a local Python
adapter. Continue through F0–F6, including the experiment lifecycle and tests.

If the companion handoff is present, use its synthetic inputs, reference
artwork, exporter and checks. Never publish the whole handoff folder.
If only this Markdown file is available, use Appendix A and section 6.
Run offline with no live provider calls. Preserve all existing backend tests.
Document how to run both builds and report which checks you actually ran,
which remain unverified, and any divergence from the inspected SDK.
```

