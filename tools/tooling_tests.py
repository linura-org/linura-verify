"""Run independent discovery groups with a complete, ordered unittest inventory."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import io
import multiprocessing
import os
import re
import sys
import time
import unittest

from tools.repository import require


def capacity():
    raw = os.environ.get("LINURA_VERIFY_JOBS", "3")
    require(raw in ("1", "2", "3"), "LINURA_VERIFY_JOBS must be 1, 2 or 3")
    if not sys.platform.startswith("linux") or not hasattr(os, "sched_getaffinity"):
        return 1
    return min(int(raw), len(os.sched_getaffinity(0)))


def _cases(suite):
    if isinstance(suite, unittest.TestSuite):
        for child in suite:
            yield from _cases(child)
    else:
        yield suite


def inventory(groups):
    """Keep classes, module fixtures and custom load_tests suites together."""
    seen, modules, expected = set(), set(), []
    for group in groups:
        cases = tuple(_cases(group))
        names = tuple(test.id() for test in cases)
        owners = {type(test).__module__ for test in cases}
        require(not modules.intersection(owners), "split test module")
        modules.update(owners)
        for name in names:
            require(type(name) is str and name and name not in seen, "duplicate or invalid test identifier")
            seen.add(name)
        expected.append(names)
    require(seen, "No tooling tests discovered")
    return tuple(expected)


class _Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started = []
        self.finished = []

    def startTest(self, test):
        self.started.append(test.id())
        super().startTest(test)

    def stopTest(self, test):
        self.finished.append(test.id())
        super().stopTest(test)


@dataclass(frozen=True)
class Report:
    index: int
    started: tuple
    finished: tuple
    passed: bool
    skipped: int
    log: str


def exercise(index, group):
    output = io.StringIO()
    runner = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=_Result)
    result = runner.run(group)
    # Reserve the standard "Ran N tests in ..." line for the aggregate.
    log = re.sub(r"^Ran (\d+) tests? in ", rf"Group {index} ran \1 cases in ",
                 output.getvalue(), flags=re.MULTILINE)
    return Report(index, tuple(result.started), tuple(result.finished), result.wasSuccessful(),
                  len(result.skipped), log)


def check(expected, reports, stream):
    require(len(reports) == len(expected), "missing or extra test report")
    for report in reports:
        stream.write(report.log)
    skipped = 0
    for index, (names, report) in enumerate(zip(expected, reports)):
        require(report.index == index, "wrong discovery group")
        require(report.passed is True, "Tooling tests failed")
        require(report.started == names and report.finished == names, "incomplete or reordered tooling tests")
        skipped += report.skipped
    return skipped


def _initialize(groups):
    # The Linux coordinator forks before creating any native workers. A single
    # discovery snapshot preserves load_tests and avoids pickling test cases.
    global _groups
    _groups = groups


def _worker(index):
    return exercise(index, _groups[index])


def run(suite, stream):
    start = time.monotonic()
    groups = tuple(suite)
    expected = inventory(groups)
    count = sum(map(len, expected))
    require(count == suite.countTestCases(), "discovery count mismatch")
    workers = min(capacity(), len(groups))
    if workers == 1:
        reports = [exercise(i, group) for i, group in enumerate(groups)]
    else:
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork"),
                                 initializer=_initialize, initargs=(groups,)) as pool:
            # Start larger groups early, but print and check in discovery order.
            order = sorted(range(len(groups)), key=lambda i: -len(expected[i]))
            futures = {i: pool.submit(_worker, i) for i in order}
            reports = [futures[i].result() for i in range(len(groups))]
    skipped = check(expected, reports, stream)
    print(f"Ran {count} tests in {time.monotonic() - start:.3f}s", file=stream)
    print(f"OK (workers={workers}, skipped={skipped})", file=stream, flush=True)
