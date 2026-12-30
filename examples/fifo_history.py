"""Try overlapping and separated operations on one initially empty FIFO."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.fifo_history import diagnose  # noqa: E402


def call(key, thread, start, finish, action):
    return dict(id=key, thread=thread, start=start, finish=finish, action=action)


def push(item, ok=True):
    return dict(push=dict(item=item, ok=ok))


def pop(value):
    return dict(pop=dict(value=value))


def examples():
    # The pop begins before the push. They overlap, so the push may take effect first.
    write = call(10, 0, 3, 5, push(7))
    read = call(20, 1, 0, 4, pop(7))
    yield "overlap", dict(capacity=1, calls=[read, write])
    yield "too-early", dict(capacity=1, calls=[dict(read, finish=2), write])
    yield "duplicate-removal", dict(capacity=1, calls=[read, write, call(30, 2, 1, 6, pop(7))])
    yield "two-copies", dict(capacity=2, calls=[read, write, call(30, 2, 1, 6, pop(7)),
                                               call(40, 3, 2, 7, push(7))])


if __name__ == "__main__":
    for name, history in examples():
        print(name, diagnose(history))
