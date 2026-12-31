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
    if sys.platform.startswith("linux") and hasattr(os, "sched_getaffinity"):
        from tools.suite import workers

        return workers()
    raw = os.environ.get("LINURA_VERIFY_JOBS", "3")
    require(raw in ("1", "2", "3"), "LINURA_VERIFY_JOBS must be 1, 2 or 3")
    return 1


def _cases(suite):
    if isinstance(suite, unittest.TestSuite):
        for child in suite:
            yield from _cases(child)
    else:
        yield suite


@dataclass(frozen=True)
class Case:
    name: str
    module: str
    owner: str

    def covered_by(self, fixture):
        return fixture in (f"setUpModule ({self.module})", f"setUpClass ({self.module}.{self.owner})")


def describe(test):
    return Case(test.id(), type(test).__module__, type(test).__qualname__)


def inventory(groups):
    """Keep classes, module fixtures and custom load_tests suites together."""
    seen, modules, expected = set(), set(), []
    for group in groups:
        cases = tuple(describe(test) for test in _cases(group))
        owners = {case.module for case in cases}
        require(not modules.intersection(owners), "split test module")
        modules.update(owners)
        for case in cases:
            name = case.name
            require(type(name) is str and name and name not in seen, "duplicate or invalid test identifier")
            seen.add(name)
        expected.append(cases)
    require(seen, "No tooling tests discovered")
    return tuple(expected)


class _Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started = []
        self.finished = []
        self.setup_skips = []

    def startTest(self, test):
        self.started.append(describe(test))
        super().startTest(test)

    def stopTest(self, test):
        self.finished.append(describe(test))
        super().stopTest(test)

    def addSkip(self, test, reason):
        # A skipped setup has a zero-case placeholder instead of start/stop
        # events. Individual, subtest and teardown skips cannot fill gaps.
        if test.countTestCases() == 0 and test.id().startswith(("setUpClass (", "setUpModule (")):
            self.setup_skips.append((len(self.started), test.id()))
        super().addSkip(test, reason)


@dataclass(frozen=True)
class Report:
    index: int
    started: tuple
    finished: tuple
    passed: bool
    skipped: int
    log: str
    setup_skips: tuple


def exercise(index, group):
    output = io.StringIO()
    runner = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=_Result)
    result = runner.run(group)
    # Reserve the standard "Ran N tests in ..." line for the aggregate.
    log = re.sub(r"^Ran (\d+) tests? in ", rf"Group {index} ran \1 cases in ",
                 output.getvalue(), flags=re.MULTILINE)
    return Report(index, tuple(result.started), tuple(result.finished), result.wasSuccessful(),
                  len(result.skipped), log, tuple(result.setup_skips))


def expected_run(cases, setup_skips):
    """Only a setup skip at its exact boundary can cover a whole fixture."""
    ran = []
    index = 0
    for position, fixture in setup_skips:
        pending = position - len(ran)
        require(0 <= pending and index + pending < len(cases), "wrong setup skip position")
        ran.extend(cases[index:index + pending])
        index += pending
        require(cases[index].covered_by(fixture) and (index == 0 or not cases[index - 1].covered_by(fixture)),
                "wrong skipped fixture")
        while index < len(cases) and cases[index].covered_by(fixture):
            index += 1
    return tuple(ran) + cases[index:]


def check(expected, reports, stream):
    require(len(reports) == len(expected), "missing or extra test report")
    for report in reports:
        stream.write(report.log)
    skipped = 0
    for index, (cases, report) in enumerate(zip(expected, reports)):
        require(report.index == index, "wrong discovery group")
        require(report.passed is True, "Tooling tests failed")
        require(len(report.setup_skips) <= report.skipped, "missing setup skip report")
        ran = expected_run(cases, report.setup_skips)
        require(report.started == ran and report.finished == ran, "incomplete or reordered tooling tests")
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
    ran = sum(len(report.started) for report in reports)
    print(f"Ran {ran} tests in {time.monotonic() - start:.3f}s", file=stream)
    print(f"OK (workers={workers}, discovered={count}, skipped={skipped})", file=stream, flush=True)
