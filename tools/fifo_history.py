"""Finite call histories for one initially empty bounded FIFO under sequential consistency."""

from tools.repository import require

LIMIT = 6


def natural(value):
    return type(value) is int and value >= 0


def valid_action(action):
    if type(action) is not dict:
        return False
    if set(action) == {"push"}:
        args = action["push"]
        return (type(args) is dict and set(args) == {"item", "ok"}
                and natural(args["item"]) and type(args["ok"]) is bool)
    if set(action) == {"pop"}:
        args = action["pop"]
        return (type(args) is dict and set(args) == {"value"}
                and (args["value"] is None or natural(args["value"])))
    return False


def events(calls):
    """Build the global event sequence, allowing gaps in its sequence numbers."""
    times = {}
    ids = set()
    for call in calls:
        numeric = {"id", "thread", "start", "finish"}
        if (type(call) is not dict or set(call) != numeric | {"action"}
                or not all(natural(call[k]) for k in numeric) or not valid_action(call["action"])
                or call["id"] in ids or call["start"] >= call["finish"]):
            return None
        ids.add(call["id"])
        for point in ("start", "finish"):
            tick = call[point]
            if tick in times:
                return None
            times[tick] = point, call
    live = set()
    timeline = []
    for _, (point, call) in sorted(times.items()):
        if point == "start":
            if call["thread"] in live:
                return None
            live.add(call["thread"])
        else:
            live.remove(call["thread"])
        timeline.append((point, call["id"]))
    return timeline


def transition(capacity, queue, action):
    """Apply one observed operation. None means the reported result was impossible."""
    if "push" in action:
        push = action["push"]
        if push["ok"] != (len(queue) < capacity):
            return None
        return queue + (push["item"],) if push["ok"] else queue
    value = action["pop"]["value"]
    return queue[1:] if value == (queue[0] if queue else None) else None


def respond(capacity, actions, queue, pending, due):
    # A call may have taken effect before its own response. Otherwise, try
    # every prefix of the active calls ending in the operation now due.
    if due not in pending:
        yield queue, pending
        return
    for key in pending:
        after = transition(capacity, queue, actions[key])
        if after is not None:
            yield from respond(capacity, actions, after, pending - {key}, due)


def diagnose(history):
    """Determine feasibility by sweeping events and merging equal frontier states."""
    if type(history) is not dict or set(history) != {"capacity", "calls"} or type(history["calls"]) is not list:
        return "invalid"
    cap, calls = history["capacity"], history["calls"]
    if len(calls) > LIMIT:
        return "unsupported"
    timeline = events(calls)
    if not natural(cap) or cap == 0 or timeline is None:
        return "invalid"
    actions = {c["id"]: c["action"] for c in calls}
    states = {((), frozenset())}
    for point, key in timeline:
        if point == "start":
            states = {(q, active | {key}) for q, active in states}
        else:
            states = {next_state for q, active in states for next_state in respond(cap, actions, q, active, key)}
    return "feasible" if states else "impossible"


def verify_order(history, order):
    """Check the concrete witness returned by Lean, including every response and identity."""
    cap, calls = history["capacity"], history["calls"]
    require(len(calls) <= LIMIT and natural(cap) and cap > 0 and events(calls) is not None, "invalid history")
    require(type(order) is list and all(natural(n) for n in order)
            and sorted(order) == sorted(c["id"] for c in calls), "wrong operation inventory")
    remaining = {c["id"]: c for c in calls}
    queue = ()
    for key in order:
        call = remaining.pop(key)
        require(all(c["finish"] > call["start"] for c in remaining.values()), "violated real-time order")
        queue = transition(cap, queue, call["action"])
        require(queue is not None, "inconsistent FIFO observation")
    return queue
