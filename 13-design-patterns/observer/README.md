---
topic: Observer
category: Patterns
difficulty: Intermediate
concepts: [observer, pub-sub, webhooks, memory-leak, transactional-outbox, dual-write, idempotency]
related: [transactional-outbox, change-data-capture, queues, retries, mediator]
---

# Observer

`[INTERMEDIATE]` · Notify dependents automatically when an object changes state.

Six lines of code, wrong in four separate ways — and underneath all four sits a fifth that
corrupts data rather than merely breaking. This is also the catalogue's **largest gap between the
in-process pattern and its distributed counterpart**: in one process a notification is a method
call that cannot fail and always arrives. Across a network it fails constantly, and all three of
those guarantees go at once.

Every claim is asserted by a test in
**[`18-implementations/observer/`](../../18-implementations/observer/)**.

---

## 1. The pattern, and the six lines

```python
class Subject:
    def __init__(self):           self.observers = []
    def subscribe(self, fn):      self.observers.append(fn)
    def notify(self, event):
        for fn in self.observers:
            fn(event)
```

The publisher no longer needs to know who cares, which is the whole benefit and is real. What the
six lines also do: leak every observer, break under reentrancy, let one observer stop the rest,
and put all of them on the write path.

## 2. The listener leak, and the trap in its fix

The catalogue is blunt about this and it deserves the emphasis: **subscribers that are never
removed are a classic memory leak**, and the top-1% note is that *unsubscription is a lifecycle
obligation* — because the leak is silent and only appears under sustained load.

The obvious fix is weak references. The obvious fix has a trap:

```python
view.on_event is not view.on_event      # True — a NEW object on every access

ws = weakref.WeakSet()
ws.add(view.on_event)
gc.collect()
len(ws)                                  # 0 — dead on arrival, owner still alive
```

> **A bound method is constructed fresh every time you touch it.** A plain weak reference to one
> points at a temporary nothing else holds, so it dies before the next statement. The callback
> never fires, nothing raises, and the test that registered it passes.

`weakref.WeakMethod` refers to the **owner** and rebuilds the binding per call — which is what
anyone writing `subscribe(self.on_event)` meant. Java has the same shape of problem and the same
family of answers; the specific trap is Python's.

**And weak is the wrong default for a lambda**, which has no other reference and vanishes
immediately. Correct behaviour, terrible surprise. Hold strongly anything meant to outlive the
subject; hold weakly anything whose lifetime is shorter — a view, a request-scoped handler.

## 3. One raising observer stops everyone after it

The subject's change has **already happened**. Observer three throwing means four through ten
never run, for a reason that has nothing to do with them — and which observers saw the change now
depends on registration order.

> **Notification order is unspecified, it is an accident of import order, and it has quietly
> become a dependency.**

Isolate each call, and **return** the failures rather than swallowing them. A notification loop
that catches and discards is how a system ends up with handlers that have not run for months.

## 4. Reentrancy — the one that raises nothing

```python
def unsubscribes(event):
    seen.append("a")
    subject.observers.remove(unsubscribes)    # during notification

subject.notify("x")
seen == ["a"]        # "b" was skipped. No exception. No log line.
```

Removing from a `list` while iterating shifts every later element down one while the loop index
has already advanced, so the **next** observer is stepped over.

One `list(...)` snapshot closes it, and gives the other property you want: an observer subscribed
*during* notification does not fire for the event that added it — which is how a notification loop
avoids becoming infinite.

## 5. Every observer is on the write path

```
5ms write + 3 observers at 5, 20 and 120ms  =  150ms write
```

Synchronous notification means a slow observer is a slow write, and a **hanging** observer is a
hanging write, with a user at the other end. Same shape as a scatter-gather
[composite](../structural/), summed rather than maxed because these run in series.

This is the argument for a queue — and the moment you reach for one, you have the next section's
problem.

## 6. The dual write, which is the real one

```mermaid
flowchart TB
    A["write row"] --> B["COMMIT ✅<br/>irreversible"]
    B --> C["publish event"]
    C -->|"broker unreachable"| D["❌"]
    D --> E["the row says it happened<br/>every consumer believes it did not<br/>nothing recorded that an event was owed"]
```

```python
self.db.commit()                            # committed. Irreversible.
self.broker.publish(f"placed:{order_id}")   # and now this fails
```

**No retry helps.** The intent to publish lived in a stack frame, and the process may be gone.
There is no record anywhere that an event was owed, so nothing can reconcile it.

This is why "just fire an event after you save" is not a design, and it is the single most common
way an event-driven system develops a permanent, invisible inconsistency.

### The fix is a transaction boundary, not a better retry

```python
self.db.write(order_id, "placed")
self.db.enqueue(f"placed:{order_id}")     # SAME transaction
self.db.commit()                          # both, or neither
```

There is no longer a moment where one has happened and the other has not. A separate reader ships
the outbox and may retry forever, because the intent is now **durable**. That is the
[Transactional Outbox](../CATALOGUE.md#enterprise-integration-patterns), and
[Change Data Capture](../CATALOGUE.md#distributed-systems-patterns) is the variant that reads the
replication log instead of a table.

### And it moves the problem rather than removing it

Delivery becomes **asynchronous and at-least-once** — a crash between publishing and popping
replays the event — so **every consumer now needs to be idempotent**. Said plainly, because an
unqualified win is usually a missing cost.

> One ordering detail worth stating, because it reintroduces the bug two lines later: the drainer
> must **publish, then pop**. Popping first turns a broker failure into a lost event, which is
> precisely what the outbox existed to prevent.

## 7. What distribution took away

This is the catalogue's sharpest bridge, and the reason Observer belongs in a systems repository:

| In one process | Across a network |
|---|---|
| The call **cannot fail** | It fails constantly |
| Delivery is **guaranteed** | Not guaranteed — the observer may be down |
| Order is **the list's order** | Not guaranteed at all |
| The observer **exists** | It may have been deleted, or be a stranger's URL |
| Failure is **synchronous** | It happens after you committed |

Which is why **every webhook needs retry, idempotency and a dead-letter queue** — three things a
method call never needed — and why a pub/sub subscriber that assumes ordering is a bug waiting for
load.

## 8. When NOT to use it

- **When the publisher genuinely needs the result.** Observer is fire-and-forget; wanting an answer
  back means you wanted a call, not a notification.
- **When ordering between observers matters.** Make it a pipeline or a
  [chain](../CATALOGUE.md#behavioural), where the order is written down.
- **When there is exactly one observer and always will be.** That is a method call with extra
  indirection and untraceable control flow.
- **When the handler must not be missed.** In-process notification has no durability. That needs a
  queue and §6's outbox.

## 9. Interview

| Question | What they want |
|---|---|
| *"What's the classic Observer bug?"* | The listener leak — and that unsubscription is a **lifecycle obligation**, because the leak is silent |
| *"Weak references fix it?"* | Yes, and `self.on_event` is a new object every access, so it needs `WeakMethod`. Also: weak is wrong for a lambda |
| *"One observer throws."* | The rest never run, the change already happened, and order was an accident of import order |
| *"An observer unsubscribes while being notified."* | A live list **silently skips** the next one. Snapshot first |
| *"Why is synchronous notification a problem?"* | Every observer is on the write path. A hanging observer is a hanging write |
| *"So you put it on a queue — commit then publish?"* | **No.** That is the dual write. The outbox, in one transaction |
| *"What does the outbox cost?"* | At-least-once delivery, so every consumer must be idempotent |
| *"What changes across a network?"* | Delivery, ordering and the observer's existence all stop being guaranteed. Retry, idempotency, DLQ |

**What marks a senior answer:** going straight to the dual write. Everything above it is a
correctness bug in one process; the dual write is a permanent inconsistency between two systems,
and it is the one that is still wrong tomorrow.

## 10. Implementation

**[`18-implementations/observer/`](../../18-implementations/observer/)** — runnable, stdlib only.

```bash
pytest test_observer.py -q     # 14 tests
python observer.py             # the same assertions, no test runner
```

Pinned there: a strong-ref subject keeping a deleted view alive; a `WeakSet` of a bound method
empty while its owner lives; a lambda collected before it can fire; a raising observer stopping
the rest and then not doing so; a reentrant unsubscribe **silently** skipping its neighbour; a
145ms write path from three observers; the dual write losing the event with nothing recording that
one was owed; and the outbox holding it through an outage and delivering it twice afterwards.

Seven deliberate breaks, all caught — including popping the outbox before the publish succeeds,
which reintroduces the exact bug the outbox exists to prevent.

## 11. Related

- **[Implementation](../../18-implementations/observer/)** — the runnable version of every claim
- [Strategy, State, Command](../behavioural/) — Command's log is the other half of §6
- [Queues](../../06-messaging/queues/) · [Workers](../../06-messaging/workers/) — where §5's
  observers belong
- [Retries](../../08-reliability/retries/) — why at-least-once is the default you get
- [Idempotency](../../07-api-design/idempotency/) — what §6 makes mandatory downstream
- [Pattern catalogue](../CATALOGUE.md#observer) — and
  [Transactional Outbox](../CATALOGUE.md#enterprise-integration-patterns)
- [Backpressure](../../08-reliability/backpressure/) — when the subject outruns its observers
