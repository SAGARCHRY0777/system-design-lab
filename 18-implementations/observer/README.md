---
topic: Observer
category: Implementation
difficulty: Intermediate
concepts: [observer, pub-sub, memory-leak, weakref, transactional-outbox, dual-write]
---

# Observer — implementation

The pattern is six lines. The six lines are wrong in four separate ways, and underneath all four
sits the one that corrupts data rather than merely breaking.

```python
def notify(self, event):
    for fn in self.observers:      # leaks · breaks on reentrancy · no isolation · synchronous
        fn(event)
```

```bash
pytest test_observer.py -q     # 14 tests
python observer.py             # the same assertions, no test runner
```

## 1. The listener leak — and the trap in its fix

A subject holding strong references keeps its observers alive forever. Every observer registered
and never unregistered is a permanent object, and in a long-lived process with per-request
observers that is unbounded growth with no error: the heap dump shows a thousand views and the
code shows one.

Weak references fix it. And then:

```python
view = View()
assert view.on_event is not view.on_event      # a NEW object on every access

ws = weakref.WeakSet()
ws.add(view.on_event)
gc.collect()
assert len(ws) == 0                            # dead on arrival, owner still alive
```

> **`o.on_event` constructs a fresh bound-method object every time you touch it**, so a plain weak
> reference points at a temporary nothing else holds. It is dead before the next statement. The
> callback never fires, nothing raises, and the test that registered it passes.

`weakref.WeakMethod` refers to the **owner** and rebuilds the binding on each call — which is what
anyone writing `subscribe(self.on_event)` actually meant.

### And weak is the wrong default for a lambda

```python
Subject(weak=True).subscribe(lambda e: seen.append(e))
gc.collect()
subject.notify("x")
assert seen == []        # collected before it could be called
```

Correct behaviour, terrible surprise. Which is why `weak` is a flag rather than baked in: an
observer meant to outlive the subject must be held strongly.

## 2. One raising observer stops everyone after it

```python
subject.subscribe(first); subject.subscribe(boom); subject.subscribe(third)
subject.notify("x")      # ValueError — and `third` never ran
```

The subject's change has **already happened**. Some handlers have seen it and some never will, and
which ones depends on registration order — **an accident of import order that has quietly become a
dependency.**

Isolate, and *return* the failures. A notification loop that catches and discards is how a system
ends up with handlers that have silently not run for months.

## 3. Reentrancy — the nastiest, because nothing raises

```python
def unsubscribes(event):
    seen.append("a")
    subject.observers.remove(unsubscribes)   # during notification

subject.notify("x")
assert seen == ["a"]       # "b" was skipped, and nothing said so
```

Removing from a `list` while iterating shifts every later element down one while the loop index
has already moved on, so the **next** observer is stepped over. No exception, no log line, just a
handler that was never called.

One `list(...)` snapshot closes it — and gives the other property you want: an observer subscribed
*during* notification does not fire for the event that added it, which is how a notification loop
avoids becoming infinite.

## 4. The subject pays for every observer

```python
for ms in (5.0, 20.0, 120.0):
    subject.subscribe(CostingObserver(ms))

assert write_path_ms(subject, "order-placed") == 145.0
```

Synchronous notification puts **every observer on the write path**. A 5ms write with three
observers is a 150ms write; one hanging observer is a hanging write, and the caller is a user
waiting on a request.

That is the argument for a queue. Same shape as a scatter-gather [composite](../structural/),
except summed rather than maxed, because these run in series.

## 5. The one underneath: the dual write

```python
self.db.write(order_id, "placed")
self.db.commit()                              # ← committed. Irreversible.
self.broker.publish(f"placed:{order_id}")     # ← and now this fails
```

```python
assert db.rows == {"o-1": "placed"}   # the state changed
assert broker.delivered == []         # nobody was told
assert db.outbox == []                # and nothing recorded that anyone should have been
```

**No retry helps.** The intent to publish lived in a stack frame and the process may be gone. There
is no record anywhere that an event was owed, so nothing can reconcile it — the row says the order
was placed and every downstream consumer believes it never happened.

### The outbox

```python
self.db.write(order_id, "placed")
self.db.enqueue(f"placed:{order_id}")     # same transaction
self.db.commit()                          # ← both, or neither
```

The window is gone, because there is no longer a moment where one has happened and the other has
not. A separate reader ships the outbox afterwards and may retry forever, because the intent is
now **durable** rather than living in a frame.

That is the [Transactional Outbox](../../13-design-patterns/CATALOGUE.md#enterprise-integration-patterns),
arrived at from the bottom.

### And it moves the problem rather than removing it

```python
assert broker.delivered == ["placed:o-3", "placed:o-3"]      # at-least-once, by design
```

Delivery is now **asynchronous and at-least-once** — a crash between publishing and popping replays
the event — so every consumer needs to be idempotent. Stated plainly because an unqualified win is
usually a missing cost.

> Note the ordering in `drain_outbox`: publish **then** pop. Popping first turns a broker failure
> into a lost event, which is the bug the outbox existed to prevent, reintroduced two lines later.
> Verified by swapping them.

## Verified by breaking it

Seven deliberate breaks, all caught:

| Break | Caught by |
|---|---|
| `WeakMethod` downgraded to a plain `weakref` | the bound-method test, plus the lifecycle one |
| Weak mode secretly holds strong refs | two tests |
| Observer isolation removed | `test_isolating_observers_runs_all_of_them…` |
| Errors swallowed instead of returned | the same test — returning them is half the claim |
| Snapshot removed | **four** tests, including both reentrancy ones |
| Outbox write moved outside the transaction | both outbox tests |
| `drain_outbox` pops before publishing | `test_the_outbox_holds_the_event…` |

## What this deliberately does NOT implement

- **Async or threaded notification.** The fix for §4, and it needs a queue, a worker and a
  delivery guarantee — which is [messaging](../../06-messaging/queues/), not this pattern.
- **Topics, filtering or wildcards.** Routing is an [EIP](../../13-design-patterns/CATALOGUE.md#enterprise-integration-patterns)
  concern and would bury the four failures in plumbing.
- **A real outbox poller.** Polling interval, batch size, ordering guarantees and the CDC
  alternative are a design in their own right; the lesson here is the transaction boundary.
- **Backpressure.** A subject that notifies faster than observers consume needs a bounded buffer
  and a drop policy, which is [backpressure](../../08-reliability/backpressure/).

## Related

- **[Observer — the pattern page](../../13-design-patterns/observer/)**
- [Queues](../../06-messaging/queues/) — where §4's observers should actually live
- [Retries](../../08-reliability/retries/) — why at-least-once is what you get
- [Behavioural](../behavioural/) — Command, whose log is the other half of the outbox story
- [Pattern catalogue](../../13-design-patterns/CATALOGUE.md#observer)
