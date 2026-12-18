---
topic: Roadmap
category: Meta
difficulty: n/a
---

# Roadmap

```mermaid
flowchart LR
    P0["Phase 0<br/>Spine"] --> P1["Phase 1<br/>Visualizer"] --> P2["Phase 2<br/>Foundations"] --> P3["Phase 3<br/>Components"] --> P4["Phase 4<br/>Patterns and<br/>combinations"] --> P5["Phase 5<br/>Practice:<br/>predict, studio,<br/>decisions, bench"]
    P5 --> N["Open: load shedding,<br/>4 of 8 component implementations,<br/>a blank-page scene editor"]
```

Each phase only started once the previous one was usable, which is the same
rule the repository teaches: **build the thing the current problem forces, not
the thing the final diagram implies.**


> **This is the order this repository was *built* in, not an order to *read* it in.** If you came
> here looking for a study plan, you want [Types of system design](SYSTEM-DESIGN-TYPES.md#part-1--which-order-do-you-actually-want),
> which indexes the four different orders here and says which one answers which question.

What exists, what is next, and in what order. Topics not yet written are **absent from the tree
rather than stubbed**, so an empty checkbox here means "not built", never "built badly".

Difficulty: `[B]` beginner · `[I]` intermediate · `[A]` advanced · `[E]` expert
Dependencies are listed where following the wrong order will genuinely not work.

---

## Phase 0 — Spine ✅

The parts everything else references. Done first on purpose: notation decided late means redrawing
every diagram.

- [x] [Diagram notation contract](19-diagrams/README.md) `[B]`
- [x] [Scene schema](19-diagrams/scenes/SCHEMA.md) — one format, two renderers `[I]`
- [x] `scripts/render_diagrams.py` — scene → animated SVG, with `--check` `[I]`
- [x] `scripts/check_scenes.py` · `scripts/check_links.py` `[I]`
- [x] [System Design Thinking](SYSTEM-DESIGN-THINKING.md) — the chain + 18-step method `[B]`
- [x] [Trade-off Framework](TRADEOFF-FRAMEWORK.md) — decision trees `[I]`
- [x] [Estimation Guide](ESTIMATION-GUIDE.md) — worked examples `[B]`
- [x] [Design Checklist](DESIGN-CHECKLIST.md) `[B]`
- [x] [Glossary](GLOSSARY.md) `[B]`
- [x] [Concept dependency graph](19-diagrams/concept-dependency-graph.mmd) `[I]`
- [x] [Concept template](_templates/concept.md) — the 33-section shape every page follows
- [ ] Combination / problem / ADR templates in `_templates/`

## Phase 1 — Visualizer ✅ (v1)

- [x] React + Vite app, hand-rolled SVG, imports scenes directly
- [x] Request-flow animation with per-flow selection
- [x] V1→V8 evolution scrubber with the trigger for each step
- [x] Component toggles with real failure effects
- [x] Bottleneck highlighting
- [x] CI (lint + build) and Pages deploy workflow
- [x] First scene: [url-shortener](19-diagrams/scenes/url-shortener.json), 8 versions, 12 flows, 5 failure modes
- [x] Light / dark / system theme, remembered per viewer
- [x] Simulated-time animation — the packet dwells inside each component for what
      that component costs, so a database visit visibly takes ~30x a cache lookup
- [x] Request stops at a downed component instead of passing through it
- [x] Running latency readout, speeds from 0.1x, step-by-step and scrub
- [x] Patterns browser, fed from the same data as CATALOGUE.md
- [ ] Keyboard navigation and a reduced-motion still mode
- [x] Prediction mode — commit-then-reveal, 148 questions derived from the scenes, verified in CI
- [ ] Scene picker populated as more systems land

## Phase 2 — Foundations ✅

Everything downstream assumes these. Written in dependency order — see the
[index](00-foundations/) for the reading path.

- [x] [Latency](00-foundations/latency/) `[B]`
- [x] [Throughput](00-foundations/throughput/) `[B]`
- [x] [Scalability](00-foundations/scalability/) `[B]`
- [x] [Availability](00-foundations/availability/) `[B]`
- [x] [Reliability](00-foundations/reliability/) `[B]`
- [x] [Consistency](00-foundations/consistency/) `[I]`
- [x] ★ [CAP theorem + PACELC](00-foundations/cap-theorem/) `[I]`
- [ ] Estimation practice set `[B]` — the guide exists; the exercises do not

Durability is covered inside [reliability](00-foundations/reliability/) rather than as its own page,
because in practice it is never traded alone — always against write latency.

## Phase 3 — Core components

★ = flagship, full 33-section treatment; these are the worked examples of the template.

- [x] ★ [Load balancer](03-load-balancing/fundamentals/) `[B]`
- [x] ★ [Cache](04-caching/fundamentals/) `[B]`
- [x] ★ [Database](05-databases/fundamentals/) `[I]`
- [x] ★ [Queue](06-messaging/queues/) `[I]`
- [x] [Worker](06-messaging/workers/) `[B]`
- [x] [CDN](10-storage/cdn/) `[B]`
- [x] [API gateway](13-design-patterns/api-gateway/) `[I]`

## Phase 4 — Core patterns

- [ ] Batching `[I]`
- [x] [Retries](08-reliability/retries/) `[B]`
- [ ] Exponential backoff + jitter `[I]` — *needs retries*
- [x] [Circuit breaker](08-reliability/circuit-breaker/) `[I]` — *needs retries*
- [x] [Rate limiting](08-reliability/rate-limiting/) `[I]`
- [x] [Backpressure](08-reliability/backpressure/) `[A]`
- [x] [Timeouts](08-reliability/timeouts/) `[B]` — *was never on the plan; the page exists*
- [x] ★ [Sharding](05-databases/sharding/) `[A]`
- [x] [Replication](05-databases/replication/) `[I]`
- [ ] Asynchronous processing `[I]`

## Phase 5 — Combinations & patterns

The part most material skips, and the reason this repository exists.

- [x] [Combination matrix](14-component-combinations/MATRIX.md) — **all 153 pairs** classified, every
      CORE/REAL pair with a real system and a public source `[I]`
- [x] [Pattern catalogue](13-design-patterns/CATALOGUE.md) — **78 patterns**, five families; all 23
      Gang of Four with full entries and distributed counterparts `[I]`
- [x] [GAPS.md](GAPS.md) — what the original plan never included, tracked separately from what is
      merely unbuilt

Four of these `CORE` pairs now have pages; the rest still need them:

- [x] [Load balancer + cache](14-component-combinations/load-balancer-and-cache/) `[I]`
- [x] [Cache + database](14-component-combinations/cache-and-database/) `[I]`
- [x] [Queue + workers](14-component-combinations/queue-and-workers/) `[I]`
- [x] [Queue + database](14-component-combinations/queue-and-database/) `[I]`
- [ ] Load balancer + cache + database `[I]`
- [ ] Batching + queue `[A]`
- [ ] Retry + circuit breaker `[A]`
- [ ] CDN + load balancer + cache `[I]`

## Phase 6 — Real-world problems

Each written V1→V8 with the reason for every change, and each with a scene file so it is scrubbable
in the visualizer.

- [x] [URL shortener](15-real-world-problems/url-shortener/) — full V1→V8 worked design with exercises `[B]`
- [x] [Notification system](15-real-world-problems/notification-system/) `[I]`
- [x] [Chat system](15-real-world-problems/chat-system/) `[A]`
- [x] [Social feed](19-diagrams/scenes/social-feed.json) — scene: fan-out on write vs read, the celebrity problem, hybrid `[A]`
- [ ] File storage `[I]`
- [x] [Payment system](15-real-world-problems/payment-system/) `[E]`
- [ ] Ticket booking `[A]`
- [ ] Video streaming `[A]`

## Phase 7 — Implementations

Python, stdlib-only, with tests and **executed** benchmarks. 13 folders exist: the 4 component
implementations below, and 9 Gang of Four pattern implementations (Singleton, Factory Method,
Abstract Factory, Builder, Prototype, Observer, the four wrappers, Bridge/Composite/Flyweight,
and Strategy/State/Command) listed in [13-design-patterns](13-design-patterns/).

- [x] [Rate limiter](18-implementations/rate-limiter/) — token bucket, sliding window, fixed window `[I]`
- [x] [Consistent hashing](18-implementations/consistent-hashing/) — 19.8% vs 80.2% remap, measured `[A]`
- [x] [Cache](18-implementations/lru-cache/) — LRU + TTL, and the scan vulnerability measured `[I]`
- [x] [Circuit breaker](18-implementations/circuit-breaker/) — 40x faster failure, measured `[I]`
- [ ] Worker pool `[I]`
- [ ] Load balancer — the algorithms `[B]`
- [ ] Message queue `[A]`
- [ ] Distributed lock `[E]`

## Phase 9 — Named gaps ✅ (in progress)

Written in the exercises format from the start rather than retrofitted.

- [x] [Schema migration](05-databases/schema-migration/) — expand-contract, the overlap window `[A]`
- [x] [Data modelling](05-databases/data-modelling/) — query-first, ER, keys `[I]`
- [x] [Networking](01-networking/) — DNS, TCP/UDP, HTTP/1-2-3, WebSockets, TLS `[I]`
- [x] [API design](07-api-design/) — REST/gRPC/GraphQL, versioning, pagination, idempotency `[I]`
- [x] ★ [Monolith vs microservices](02-architecture/monolith-vs-microservices/) `[A]`
- [x] [Observability](11-observability/) `[I]`
- [x] [Security](12-security/) — authn, OAuth, JWT, API security, DDoS `[I]`

## Phase 8 — Judgment

- [x] [ADRs](ADRs/) — template plus 4 worked records, each with a revisit condition `[I-A]`
- [x] [Anti-patterns](anti-patterns/) — premature microservices, cache everything, retry storm,
      distributed monolith, queue without backpressure, no idempotency, no timeout `[B-A]`
- [x] [Comparisons](comparisons/) — monolith vs microservices · SQL vs NoSQL · Kafka vs RabbitMQ ·
      strong vs eventual · polling vs websocket · Redis vs Memcached `[B-A]`
- [x] [Interview guide](20-system-design-interview/) — 46 questions, 98 follow-ups, 9 tracks, basic to advanced `[B-A]`
- [x] [Case studies](17-case-studies/CASE-STUDIES.md) — 10 real systems, every one with a public
      primary source, 40 decisions with their costs, and a `when not to copy this` per case `[I-A]`

---

## Deferred

Directory and template only for now — real content in a later pass. Listed so the absence is a
decision rather than an oversight.

Design exercises (§16)

[Observability](11-observability/) and [case studies](17-case-studies/) are now written.

---

## How to add a topic

1. Copy the relevant template from `_templates/`
2. Write it — including the four-line chain block, which is not optional
3. If it has motion or evolution, add a scene in [19-diagrams/scenes/](19-diagrams/scenes/) and run
   `python scripts/render_diagrams.py`
4. Cross-link it from [GLOSSARY.md](GLOSSARY.md) and from every related concept
5. Run `python scripts/check_links.py` — a dead link is a hole in the knowledge graph
6. Tick the box here
