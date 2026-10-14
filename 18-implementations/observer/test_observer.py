"""Tests that assert the defining properties, not that the code runs.

Observer is six lines and is wrong in four separate ways, so the suite is
four contrast pairs plus the one underneath them all.

`test_a_weakset_of_a_bound_method_is_empty_immediately` is the one worth
reading first. It is not about Observer at all -- it is a Python fact that
silently breaks the obvious fix for the obvious bug. `o.on_event` builds a new
bound-method object on every access, so a weak reference to one is dead before
the next line, the callback never fires, and the test that registered it
passes.

Then: a raising observer must not stop the others, because the subject's
change has already happened and the notification order is an accident of
import order. A reentrant unsubscribe must not skip the next observer, which
a live `list` does *silently* -- no exception, just a handler that was never
called.

And `test_the_dual_write_loses_the_event` with its partner. That pair is the
reason this pattern matters in a systems repository: the in-process version
cannot fail between changing state and telling anyone, and the distributed
version does nothing else.
"""

from __future__ import annotations

import gc
import weakref

import pytest

from observer import (
    BUDGET,
    Broker,
    CostingObserver,
    Database,
    DualWriteService,
    NaiveSubject,
    OutboxService,
    PublishFailed,
    Subject,
    write_path_ms,
)


class View:
    """An observer with a lifetime shorter than the subject's. The usual case."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def on_event(self, event: str) -> None:
        self.seen.append(event)


@pytest.fixture(autouse=True)
def _clean():
    BUDGET.clear()
    gc.collect()
    yield
    BUDGET.clear()


def boom(event: str) -> None:
    raise ValueError("observer failed")


# ── pair 1: the listener leak ──────────────────────────────────────────────


def test_strong_references_keep_dead_observers_alive_forever():
    """The classic event-driven memory leak, in four lines.

    Every observer registered and never unregistered is a permanent object.
    In a long-lived process with per-request observers, that is unbounded
    growth with no error and no obvious cause -- the heap dump shows a
    thousand views and the code shows one.
    """
    subject, view = NaiveSubject(), View()
    subject.subscribe(view.on_event)
    ref = weakref.ref(view)

    del view
    gc.collect()

    assert ref() is not None, "the subject is still holding it"
    assert len(subject.observers) == 1, "and still believes it has an observer"


def test_weak_references_let_the_observer_go():
    """Same registration, and the subject stops claiming an observer it lost."""
    subject, view = Subject(weak=True), View()
    subject.subscribe(view.on_event)
    assert subject.observer_count() == 1
    ref = weakref.ref(view)

    del view
    gc.collect()

    assert ref() is None
    assert subject.observer_count() == 0, "and the dead reference is reaped"


def test_a_weakset_of_a_bound_method_is_empty_immediately():
    """The trap under the fix, and it is a Python fact rather than a design flaw.

    `o.on_event` constructs a **new bound-method object on every access**, so
    a plain weak reference to one points at a temporary nothing else holds.
    It is dead before the next statement -- while the owner is perfectly
    alive. The callback never fires, nothing raises, and the test that
    registered it passes.

    `weakref.WeakMethod` refers to the owner and rebuilds the binding on each
    call, which is what anyone writing `subscribe(self.on_event)` meant.
    """
    view = View()
    assert view.on_event is not view.on_event, "a new object each access"

    naive_ws = weakref.WeakSet()
    naive_ws.add(view.on_event)
    gc.collect()
    assert len(naive_ws) == 0, "dead on arrival, while the owner is alive"

    subject = Subject(weak=True)
    subject.subscribe(view.on_event)
    assert subject.observer_count() == 1, "WeakMethod holds the owner instead"

    subject.notify("ping")
    assert view.seen == ["ping"], "and the callback actually fires"


def test_weak_is_the_wrong_default_for_a_lambda():
    """Stated as a test because the fix has its own silent failure.

    A weakly held lambda has no other reference and vanishes at once. That is
    correct behaviour and a terrible surprise, which is why `weak` is a flag
    rather than baked in: an observer whose lifetime is meant to exceed the
    subject's must be held strongly.
    """
    subject = Subject(weak=True)
    seen: list[str] = []
    subject.subscribe(lambda e: seen.append(e))
    gc.collect()

    subject.notify("x")
    assert seen == [], "the lambda was collected before it could be called"

    strong = Subject(weak=False)
    strong.subscribe(lambda e: seen.append(e))
    strong.notify("x")
    assert seen == ["x"], "held strongly, it fires"


# ── pair 2: one observer must not take down the rest ───────────────────────


def test_a_raising_observer_stops_everyone_after_it():
    """The naive loop, and why notification order became a dependency.

    Observer three throws and observers four through ten never run, for a
    reason that has nothing to do with them. The subject's change has already
    happened, so the system is now in a state where some handlers have seen it
    and some never will -- and which ones depends on registration order, which
    is an accident of import order.
    """
    subject, seen = NaiveSubject(), []
    subject.subscribe(lambda e: seen.append("first"))
    subject.subscribe(boom)
    subject.subscribe(lambda e: seen.append("third"))

    with pytest.raises(ValueError):
        subject.notify("x")

    assert seen == ["first"], "the third observer never ran"


def test_isolating_observers_runs_all_of_them_and_returns_the_failures():
    """Same three observers. All run; the error is reported, not swallowed.

    Returning the errors is the other half. A notification loop that catches
    and discards is how a system ends up with handlers that have silently not
    run for months.
    """
    subject, seen = Subject(), []
    subject.subscribe(lambda e: seen.append("first"))
    subject.subscribe(boom)
    subject.subscribe(lambda e: seen.append("third"))

    errors = subject.notify("x")

    assert seen == ["first", "third"]
    assert len(errors) == 1 and isinstance(errors[0], ValueError)


# ── pair 3: reentrancy ─────────────────────────────────────────────────────


def test_a_reentrant_unsubscribe_silently_skips_the_next_observer():
    """The nastiest of the four, because nothing raises.

    Removing an item from a `list` while iterating it shifts every later
    element down one, and the loop's index has already moved on -- so the
    observer after the one that unsubscribed is stepped over. No exception, no
    log line, just a handler that was never called.
    """
    subject, seen = NaiveSubject(), []

    def unsubscribes(event: str) -> None:
        seen.append("a")
        subject.observers.remove(unsubscribes)

    subject.subscribe(unsubscribes)
    subject.subscribe(lambda e: seen.append("b"))

    subject.notify("x")

    assert seen == ["a"], "b was skipped, and nothing said so"


def test_snapshotting_before_iteration_skips_nobody():
    """One `list(...)` in `_live`, and the whole class of bug is gone."""
    subject, seen = Subject(), []

    def unsubscribes(event: str) -> None:
        seen.append("a")
        subject.unsubscribe(unsubscribes)

    subject.subscribe(unsubscribes)
    subject.subscribe(lambda e: seen.append("b"))

    subject.notify("x")

    assert seen == ["a", "b"]
    assert subject.observer_count() == 1, "and the unsubscribe still took effect"


def test_subscribing_during_notification_does_not_fire_in_the_same_round():
    """The other half of the snapshot, and the behaviour you want.

    An observer added mid-notification firing for the event that caused it to
    be added is how a notification loop becomes infinite.
    """
    subject, seen = Subject(), []

    def adds_another(event: str) -> None:
        seen.append("a")
        subject.subscribe(lambda e: seen.append("late"))

    subject.subscribe(adds_another)
    subject.notify("x")
    assert seen == ["a"], "the new observer did not fire for this event"

    subject.notify("y")
    assert seen == ["a", "a", "late"], "it fires from the next one on"


# ── pair 4: the subject pays for every observer ────────────────────────────


def test_the_subject_is_as_slow_as_all_its_observers_put_together():
    """Synchronous notification puts every observer on the write path.

    A 5ms write with three observers is a 150ms write. One hanging observer is
    a hanging write, and the caller is a user waiting on a request. That is
    the argument for a queue -- and it is the same shape as a scatter-gather
    composite, except summed rather than maxed, because these run in series.
    """
    subject = Subject()
    for ms in (5.0, 20.0, 120.0):
        subject.subscribe(CostingObserver(ms))

    assert write_path_ms(subject, "order-placed") == 145.0


def test_every_observer_really_was_called_once():
    """Or the number above would be measuring something else."""
    subject = Subject()
    observers = [CostingObserver(1.0) for _ in range(5)]
    for o in observers:
        subject.subscribe(o)

    subject.notify("x")

    assert [o.calls for o in observers] == [1] * 5


# ── the one underneath all four: the dual write ────────────────────────────


def test_the_dual_write_loses_the_event():
    """Committed, then failed to publish. The two systems now disagree forever.

    No retry helps: the intent to publish lived in a stack frame, and the
    process may be gone. There is no record anywhere that an event was owed,
    so nothing can reconcile it -- the row says the order was placed and every
    downstream consumer believes it never happened.
    """
    db, broker = Database(), Broker(fail=True)

    with pytest.raises(PublishFailed):
        DualWriteService(db, broker).place_order("o-1")

    assert db.rows == {"o-1": "placed"}, "the state changed"
    assert broker.delivered == [], "and nobody was told"
    assert db.outbox == [], "and nothing recorded that anyone should have been"


def test_the_outbox_holds_the_event_until_the_broker_comes_back():
    """One transaction, so the row and the intent succeed or fail together.

    The window is gone because there is no longer a moment where one has
    happened and the other has not. A separate reader ships it afterwards and
    may retry forever, because the intent is durable rather than in a frame.
    """
    db, broker = Database(), Broker(fail=True)
    service = OutboxService(db, broker)

    service.place_order("o-2")

    assert db.rows == {"o-2": "placed"}
    assert db.outbox == ["placed:o-2"], "the intent survived the failure"
    assert service.drain_outbox() == 0, "the broker is still down"

    broker.fail = False
    assert service.drain_outbox() == 1
    assert broker.delivered == ["placed:o-2"]
    assert db.outbox == [], "and only then is it removed"


def test_the_outbox_moves_the_problem_rather_than_removing_it():
    """Stated plainly, because an unqualified win is usually a missing cost.

    Delivery is now asynchronous and at-least-once: a consumer can see an
    event twice, because a crash between publishing and popping replays it.
    Every consumer therefore needs to be idempotent. The dual write was not
    solved, it was moved somewhere the failure is recoverable.
    """
    db, broker = Database(), Broker()
    service = OutboxService(db, broker)
    service.place_order("o-3")

    broker.publish(db.outbox[0])          # shipped, then the process dies here
    assert service.drain_outbox() == 1    # the replacement ships it again

    assert broker.delivered == ["placed:o-3", "placed:o-3"], "at-least-once, by design"
