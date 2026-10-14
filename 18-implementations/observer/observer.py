"""Observer: four ways the naive version fails, and the dual-write beneath it.

The pattern is six lines -- keep a list of callbacks, call them on change --
and the six lines are wrong in four separate ways, each of which ships.

**1. The listener leak.** A subject holding strong references to its
observers keeps them alive forever. Every observer that is registered and
never unregistered is a permanent object, and in a long-lived process that is
the classic event-driven memory leak. Weak references fix it, and bring their
own trap: `o.on_event` creates a **new bound-method object on every access**,
so a `WeakSet` of one is empty before you have finished the line. The callback
never fires, nothing errors, and the test that registered it passes.
`weakref.WeakMethod` exists for exactly this.

**2. Reentrancy.** An observer that subscribes or unsubscribes during
notification mutates the list being iterated. With a `set` that is a
`RuntimeError`; with a `list` it is worse -- the iteration silently skips an
observer, so a handler is quietly never called and nothing anywhere says so.
Snapshot before iterating.

**3. One raising observer kills the rest.** `for o in observers: o(event)`
means observer three throwing prevents four through ten from ever running --
and the subject's own change has already happened. The notification order,
which is an accident of import order, has silently become a dependency.

**4. The subject is as slow as all its observers put together.** Synchronous
notification puts every observer on the write path, so a slow one is a slow
write and a hanging one is a hanging write. That is the argument for a queue,
and it is the same tail-latency shape as a scatter-gather
[composite](../structural/).

And underneath all four, the one that corrupts data rather than merely
breaking: **the dual write.** Commit to the database, then publish. If the
publish fails, the state changed and nobody downstream will ever know, and no
amount of retrying at that point helps because the process may be gone.
`OutboxService` is the fix -- write the event into the same transaction as the
state, and let a separate reader ship it -- which is the Transactional Outbox
pattern, arrived at from the bottom.

Stdlib only.
"""

from __future__ import annotations

import gc
import weakref
from dataclasses import dataclass, field
from typing import Callable

Observer = Callable[[str], None]


# ─────────────────────────────────────────────────────────────────────────────
# The naive version -- six lines, four bugs
# ─────────────────────────────────────────────────────────────────────────────


class NaiveSubject:
    """What everyone writes. Every line of it is a defect.

    Strong references leak. Iterating the live list breaks under reentrancy.
    No isolation means one raising observer stops the rest. And the whole
    thing is synchronous, so the subject inherits every observer's latency.
    """

    def __init__(self) -> None:
        self.observers: list[Observer] = []

    def subscribe(self, fn: Observer) -> None:
        self.observers.append(fn)

    def notify(self, event: str) -> None:
        for fn in self.observers:          # live list, no snapshot, no isolation
            fn(event)


# ─────────────────────────────────────────────────────────────────────────────
# The version that survives production
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class Subject:
    """The same pattern with the four failures closed.

    `weak=True` is the right default for observers whose lifetime is shorter
    than the subject's -- a view, a request-scoped handler, a cached object.
    It is the *wrong* default for a module-level function registered at import
    and expected to live forever, which is why it is a flag rather than a
    decision baked in: a weakly held lambda disappears immediately, and that
    is its own silent bug.
    """

    weak: bool = False
    _strong: list[Observer] = field(default_factory=list)
    _weak: list[weakref.ref] = field(default_factory=list)

    def subscribe(self, fn: Observer) -> None:
        if not self.weak:
            self._strong.append(fn)
            return
        # A bound method is constructed fresh on every attribute access, so a
        # plain weakref to one is dead on arrival -- it refers to a temporary
        # that nothing else holds. WeakMethod refers to the *owner* instead and
        # rebuilds the binding on each call, which is the behaviour anyone
        # writing `subject.subscribe(self.on_event)` actually expects.
        ref = weakref.WeakMethod(fn) if hasattr(fn, "__self__") else weakref.ref(fn)
        self._weak.append(ref)

    def unsubscribe(self, fn: Observer) -> None:
        if fn in self._strong:
            self._strong.remove(fn)
        self._weak = [r for r in self._weak if r() is not None and r() != fn]

    def _live(self) -> list[Observer]:
        """A snapshot, and the only place dead references are reaped.

        The copy is what makes reentrancy safe: an observer may subscribe or
        unsubscribe while being notified, and the iteration in `notify` is
        walking a list nobody else can touch. Without it a `list` silently
        skips an entry -- the removed observer's neighbour is never called,
        and nothing reports it.
        """
        self._weak = [r for r in self._weak if r() is not None]
        return list(self._strong) + [fn for r in self._weak if (fn := r()) is not None]

    def notify(self, event: str) -> list[Exception]:
        """Call every observer, and return what went wrong instead of raising.

        Isolation matters because the subject's change has **already
        happened**. Letting observer three's exception propagate means
        observers four through ten never run, for a reason that has nothing to
        do with them -- so notification order, which is an accident of import
        order, has quietly become a dependency.

        Returning the errors rather than swallowing them is the other half: a
        notification loop that catches and discards is how a system ends up
        with handlers that have not run for months.
        """
        errors: list[Exception] = []
        for fn in self._live():
            try:
                fn(event)
            except Exception as exc:       # noqa: BLE001 -- isolating is the point
                errors.append(exc)
        return errors

    def observer_count(self) -> int:
        return len(self._live())


# ─────────────────────────────────────────────────────────────────────────────
# What synchronous notification costs the subject
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class CostingObserver:
    """An observer with a declared cost, so the write path can be measured.

    A fake cost rather than a real sleep: the point is that the subject pays
    the **sum** of its observers, which is arithmetic, and a benchmark would
    measure the machine instead.
    """

    cost_ms: float
    calls: int = 0

    def __call__(self, event: str) -> None:
        self.calls += 1
        BUDGET.append(self.cost_ms)


BUDGET: list[float] = []
"""Every millisecond an observer claimed to spend, so a test can total it."""


def write_path_ms(subject: Subject, event: str) -> float:
    """What the caller waits for. Synchronous notification is not free."""
    BUDGET.clear()
    subject.notify(event)
    return sum(BUDGET)


# ─────────────────────────────────────────────────────────────────────────────
# The one that corrupts data: the dual write
# ─────────────────────────────────────────────────────────────────────────────


class PublishFailed(Exception):
    """The broker was unreachable. Which happens, and is not rare."""


@dataclass
class Database:
    """A store with a transaction boundary, which is the whole point.

    `commit` is atomic over everything written in one `transaction` block.
    Anything outside that block -- a network publish, for instance -- is not
    covered by it, and that gap is the dual-write problem.
    """

    rows: dict[str, str] = field(default_factory=dict)
    outbox: list[str] = field(default_factory=list)
    _pending: dict[str, str] = field(default_factory=dict)
    _pending_outbox: list[str] = field(default_factory=list)

    def write(self, key: str, value: str) -> None:
        self._pending[key] = value

    def enqueue(self, event: str) -> None:
        self._pending_outbox.append(event)

    def commit(self) -> None:
        self.rows.update(self._pending)
        self.outbox.extend(self._pending_outbox)
        self._pending.clear()
        self._pending_outbox.clear()


@dataclass
class Broker:
    delivered: list[str] = field(default_factory=list)
    fail: bool = False

    def publish(self, event: str) -> None:
        if self.fail:
            raise PublishFailed(event)
        self.delivered.append(event)


@dataclass
class DualWriteService:
    """Commit, then publish. Two systems, no shared transaction.

    This is what "just fire an event after you save" means, and it is wrong in
    a way that no amount of retrying fixes: the window between the two writes
    is real, and the process can die in it. The row exists, the event does
    not, and **nothing anywhere knows they disagree** -- there is no record of
    the intent to publish, because the intent lived in a stack frame.
    """

    db: Database
    broker: Broker

    def place_order(self, order_id: str) -> None:
        self.db.write(order_id, "placed")
        self.db.commit()                   # ← committed. Irreversible.
        self.broker.publish(f"placed:{order_id}")   # ← and now this fails


@dataclass
class OutboxService:
    """Write the event into the same transaction as the state.

    One commit, so the row and the intent to publish succeed or fail together
    -- which is the only arrangement that has no window. A separate reader
    ships the outbox afterwards and may retry forever, because the intent is
    now durable rather than living in a stack frame.

    The cost is honest and worth stating: delivery becomes **asynchronous and
    at-least-once**, so every consumer now needs to be idempotent. The
    dual-write problem was not solved, it was *moved* to a place where the
    failure is recoverable.
    """

    db: Database
    broker: Broker

    def place_order(self, order_id: str) -> None:
        self.db.write(order_id, "placed")
        self.db.enqueue(f"placed:{order_id}")       # same transaction
        self.db.commit()                            # ← both, or neither

    def drain_outbox(self) -> int:
        """The separate reader. Retries are safe because nothing is lost."""
        shipped = 0
        while self.db.outbox:
            try:
                self.broker.publish(self.db.outbox[0])
            except PublishFailed:
                break                               # leave it; try again later
            self.db.outbox.pop(0)
            shipped += 1
        return shipped


def demo() -> None:
    """Assert the findings with no test runner. `python observer.py`."""
    class View:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def on_event(self, event: str) -> None:
            self.seen.append(event)

    # 1. Strong references leak; weak ones do not.
    naive, v = NaiveSubject(), View()
    naive.subscribe(v.on_event)
    ref = weakref.ref(v)
    del v
    gc.collect()
    assert ref() is not None, "the subject is keeping a dead view alive"

    weak_subject, v2 = Subject(weak=True), View()
    weak_subject.subscribe(v2.on_event)
    assert weak_subject.observer_count() == 1, "WeakMethod holds the owner, not the binding"
    ref2 = weakref.ref(v2)
    del v2
    gc.collect()
    assert ref2() is None and weak_subject.observer_count() == 0

    # 2. One raising observer must not stop the rest.
    s, order = Subject(), []
    s.subscribe(lambda e: order.append("first"))
    s.subscribe(lambda e: (_ for _ in ()).throw(ValueError("boom")))
    s.subscribe(lambda e: order.append("third"))
    errors = s.notify("x")
    assert order == ["first", "third"], "the third observer still ran"
    assert len(errors) == 1 and isinstance(errors[0], ValueError)

    # 3. Reentrant unsubscribe must not skip anyone.
    s2, seen = Subject(), []

    def unsubscribes(event: str) -> None:
        seen.append("a")
        s2.unsubscribe(unsubscribes)

    s2.subscribe(unsubscribes)
    s2.subscribe(lambda e: seen.append("b"))
    s2.notify("x")
    assert seen == ["a", "b"], "b was not skipped by a's removal"

    # 4. The subject pays the sum of its observers.
    s3 = Subject()
    for ms in (5.0, 20.0, 120.0):
        s3.subscribe(CostingObserver(ms))
    assert write_path_ms(s3, "x") == 145.0, "every observer is on the write path"

    # 5. The dual write loses the event; the outbox does not.
    db, broker = Database(), Broker(fail=True)
    try:
        DualWriteService(db, broker).place_order("o-1")
        raise AssertionError("expected the publish to fail")
    except PublishFailed:
        pass
    assert db.rows == {"o-1": "placed"} and broker.delivered == [], "state changed, nobody knows"

    db2, broker2 = Database(), Broker(fail=True)
    svc = OutboxService(db2, broker2)
    svc.place_order("o-2")
    assert svc.drain_outbox() == 0 and db2.outbox == ["placed:o-2"], "held, not lost"
    broker2.fail = False
    assert svc.drain_outbox() == 1 and broker2.delivered == ["placed:o-2"]

    print("strong refs leak, WeakMethod does not · a raising observer does not stop the rest · "
          "reentrant unsubscribe skips nobody · the subject pays 145ms · "
          "dual write loses the event, the outbox holds it")


if __name__ == "__main__":
    demo()
