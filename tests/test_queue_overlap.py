"""Read the whole queue without turning a path overlap into merge permission."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import queue_overlap as scan  # noqa: E402


REPO = "example/project"
A = "1" * 40
B = "2" * 40


def row(n, branch, oid):
    return [n, REPO, branch, oid, "main"]


class Input(unittest.TestCase):
    def test_private_parser_inventory_rejects_stale_unbounded_and_ambiguous_inputs(self):
        from tools.queue_preflight import seed

        self.assertEqual(seed(b"null", "x"), ())
        self.assertEqual(seed(json.dumps(dict(runtime="x", parsed=[A, B])), "x"), [A, B])
        for bad in ([A], dict(runtime="y", parsed=[A]), dict(runtime="x", parsed=[B, A]),
                    dict(runtime="x", parsed=[A, A]), dict(runtime="x", parsed=[True]),
                    dict(runtime="x", parsed=["a"*41]), dict(runtime="x", parsed=[], status="checked")):
            with self.assertRaises(ValueError):
                seed(json.dumps(bad), "x")
        with self.assertRaises(ValueError):
            seed(b"null" + b" " * (256 * 1024), "x")
        with self.assertRaises(ValueError):
            seed(b'{"runtime":"stale","runtime":"x","parsed":[]}', "x")

    def test_worker_must_bind_exact_request_before_coordinator_use(self):
        response = dict(status="blocked", reason="conflict", request="e" * 64, runtime="d" * 64)
        with patch.object(scan.subprocess, "run") as worker, \
                patch.object(scan.prediction, "runtime", return_value=response["runtime"]):
            worker.return_value.stdout = json.dumps(response)
            with self.assertRaisesRegex(ValueError, "wrong preflight request"):
                scan.preflight(Path.cwd(), A, row(3, "feature", B), A)

    def test_private_syntax_response_requires_complete_tree_and_exact_counts(self):
        from tools.queue_preflight import validated_blobs

        checks = dict(python_files=2, decision_numbers=1, diff_check="clean")
        result = dict(status="checked", blobs=[B], checks=checks, source_bytes=50, tree=A,
                      syntax=dict(shared=0, parsed=1))
        # Two files may have the same object. Only that one blob was parsed.
        self.assertEqual(validated_blobs(result.copy(), set()), [B])
        for bad in (dict(status="blocked", reason="git_failed"), dict(result, blobs=[]),
                    dict(result, tree="0"*40), dict(result, source_bytes=True), dict(result, extra=True),
                    dict(result, checks=dict(checks, python_files=True)),
                    dict(result, checks=dict(checks, diff_check="unclean")),
                    dict(result, syntax=dict(shared=False, parsed=True))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validated_blobs(bad, set())

    def test_limit_and_malformed_inputs(self):
        rows = [row(i, f"pr-{i}", f"{i:040x}") for i in range(1, 101)]
        self.assertEqual(len(scan.pins(REPO, A, rows)), 101)
        for bad in (None, {}, [[]], rows + [row(101, "extra", B)], rows[::-1],
                    [row(True, "one", B)], [row(1, "one", "2" * 39)],
                    [row(1, "one", A)], [row(1, "main", B)], [row(1, "../bad", B)],
                    [row(1, "one", B), row(2, "one", "3" * 40)],
                    [[1, "fork/project", "one", B, "main"]], [[1, REPO, "one", B, "other"]]):
            with self.subTest(bad=str(bad)[:70]), self.assertRaises(ValueError):
                scan.pins(REPO, A, bad)

    def test_missing_terminator_or_excessive_paths(self):
        self.assertEqual(scan.paths("a\nb\0c\0"), {"a\nb", "c"})
        with self.assertRaises(ValueError):
            scan.paths("unfinished")
        with patch.object(scan, "MAX_PATHS", 1), self.assertRaises(ValueError):
            scan.paths("a\0b\0")


@unittest.skipUnless(shutil.which("git"), "requires Git for disposable history")
class History(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.git("init", "--quiet", "--template=", "--object-format=sha1")
        self.base = self.commit("main", {"common": "v1", "docs/decisions/0001-base.md": "base"})

    def git(self, *args):
        env = dict(scan.ENV, GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                   GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        return subprocess.check_output(["git", "-C", self.root, "-c", "core.hooksPath=" + os.devnull,
                                        *args], env=env, text=True, timeout=10).strip()

    def commit(self, branch, files, parent=None):
        if parent:
            self.git("checkout", "--detach", "-q", parent)
        for name, value in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value + "\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", branch)
        oid = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/" + branch, oid)
        return oid

    def cli(self, rows, base=None, prepare=False):
        options = ["--prepare"] if prepare else []
        return subprocess.run([sys.executable, "-I", "-B", scan.__file__, *options, REPO, base or self.base],
                              input=json.dumps(rows), cwd=self.root, capture_output=True,
                              text=True, timeout=20)

    def test_blocked_front_does_not_hide_later_decision_collisions(self):
        main = self.commit("main", {"common": "landed"}, self.base)
        first = self.commit("first", {"common": "conflict"}, self.base)
        next_head = self.commit("other", {"docs/decisions/0087-other.md": "test"}, self.base)
        last = self.commit("last", {"docs/decisions/87-last.md": "another", "common": "third",
                                   "unused.py": "raise SystemExit(1)"}, self.base)
        rows = [row(3, "first", first), row(4, "other", next_head), row(8, "last", last)]
        before = self.git("rev-parse", "HEAD")
        result = self.cli(rows, main)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report, scan.scan(self.root, REPO, main, rows))
        self.assertTrue(report["advisory_only"])
        self.assertEqual(report["queue"], rows)
        self.assertEqual(report["candidates"][0]["shared_with_main"], ["common"])
        self.assertEqual(report["candidates"][2]["shared_with_earlier"], [[3, 1]])
        self.assertEqual(report["competing_decisions"], [
            dict(number=87, claims=[[4, "docs/decisions/0087-other.md"],
                                    [8, "docs/decisions/87-last.md"]])])
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_ancestry_in_both_directions_and_already_owned_number(self):
        a = self.commit("one", {"docs/decisions/0001-new.md": "new"}, self.base)
        b = self.commit("two", {"part2": "y"}, a)
        for rows, index, earlier, reversed_order in (
            ([row(10, "one", a), row(12, "two", b)], 1, 10, []),
            ([row(10, "two", b), row(12, "one", a)], 0, 12, [12]),
        ):
            data = scan.scan(self.root, REPO, self.base, rows)
            self.assertEqual(data["candidates"][index]["contains_heads"], [earlier])
            self.assertEqual(data["candidates"][index]["reversed_dependencies"], reversed_order)
            self.assertIn(["main", "docs/decisions/0001-base.md"], data["competing_decisions"][0]["claims"])

    def test_inherited_decision_path_is_one_claim(self):
        a = self.commit("one", {"docs/decisions/0002-new.md": "new"}, self.base)
        b = self.commit("two", {"part2": "y"}, a)
        report = scan.scan(self.root, REPO, self.base, [row(1, "one", a), row(2, "two", b)])
        self.assertEqual(report["competing_decisions"], [])
        self.assertEqual(report["candidates"][1]["contains_heads"], [1])

    def test_missing_pin_stale_base_and_stale_head_emit_no_partial_report(self):
        a = self.commit("one", {"one": "x"}, self.base)
        for result in (self.cli([row(1, "one", B)]), self.cli([], A), self.cli([row(1, "absent", a)])):
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_late_branch_update_invalidates_the_entire_scan(self):
        head = self.commit("one", {"one": "x"}, self.base)
        original = scan.decisions

        def advance(repo, rev):
            result = original(repo, rev)
            if rev == head:
                self.git("update-ref", "refs/remotes/origin/one", self.base)
            return result

        with patch.object(scan, "decisions", side_effect=advance), self.assertRaisesRegex(ValueError, "stale"):
            scan.scan(self.root, REPO, self.base, [row(1, "one", head)])

    def test_git_output_and_aggregate_path_limits(self):
        head = self.commit("one", {"one": "x"}, self.base)
        rows = [row(1, "one", head)]
        with patch.object(scan, "MAX_GIT_BYTES", 1), self.assertRaisesRegex(ValueError, "oversized"):
            scan.scan(self.root, REPO, self.base, rows)
        with patch.object(scan, "MAX_TOTAL_PATHS", 0), self.assertRaisesRegex(ValueError, "too many"):
            scan.scan(self.root, REPO, self.base, rows)

    def test_empty_and_bounded_history(self):
        self.assertEqual(scan.scan(self.root, REPO, self.base, [])["candidates"], [])
        a = self.commit("one", {"one": "x"}, self.base)
        with patch.object(scan, "MAX_COMMITS", 0), self.assertRaisesRegex(ValueError, "too many"):
            scan.scan(self.root, REPO, self.base, [row(1, "one", a)])

    def future(self, count):
        if sys.platform != "linux" or not shutil.which("timeout", path=os.defpath):
            self.skipTest("requires Linux with GNU timeout")
        if b"--write-tree" not in subprocess.run(
                ["git", "merge-tree", "-h"], env=scan.ENV, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=10).stdout:
            self.skipTest("requires Linux Git with merge-tree --write-tree")
        rows = []
        for n in range(1, count + 1):
            name = f"branch-{n}"
            program = f"from pathlib import Path\nPath({str(self.root / 'ran')!r}).touch()"
            rows.append(row(n, name, self.commit(name, {name + ".py": program}, self.base)))
        return rows

    def test_two_parallel_workers_check_disjoint_squashes_in_fifo_order(self):
        rows = self.future(7)
        main = self.commit("main", {"landed.py": "x = 0"}, self.base)
        before = self.git("show-ref"), self.git("count-objects", "-v"), self.git("write-tree")
        pair = threading.Barrier(2, timeout=10)
        compare = scan.preflight

        def simultaneous(*args):
            pair.wait()
            return compare(*args)

        with patch.object(scan, "preflight", side_effect=simultaneous) as calls:
            report = scan.scan(self.root, REPO, main, rows, test_later=True)
        self.assertEqual(calls.call_count, 4)
        cli = self.cli(rows, main, prepare=True)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertEqual(json.loads(cli.stdout), report)
        self.assertTrue(report["advisory_only"])
        self.assertEqual(report["queue"], rows)
        self.assertEqual(before, (self.git("show-ref"), self.git("count-objects", "-v"), self.git("write-tree")))
        self.assertEqual(self.git("status", "--porcelain"), "")
        outcomes = [item["preparation"] for item in report["candidates"]]
        self.assertEqual(outcomes[:2], [dict(status="deferred", reason="fifo_forecast")] * 2)
        self.assertEqual(outcomes[-1], dict(status="deferred", reason="batch_limit"))
        for candidate, result in zip(rows[2:6], outcomes[2:6], strict=True):
            self.assertEqual(result["status"], "checked")
            self.assertEqual(result["tree"], self.git("merge-tree", "--write-tree", main, candidate[3]))
            self.assertEqual(result["checks"], dict(python_files=2, decision_numbers=1, diff_check="clean"))
        self.assertFalse((self.root / "ran").exists())

    def test_syntax_reuse_stays_inside_one_scan_and_exact_blob_identities(self):
        rows = self.future(6)
        main = self.commit("main", {"common.py": "x = 0"}, self.base)
        report = scan.scan(self.root, REPO, main, rows, test_later=True)
        self.assertEqual(report["base_tree"], self.git("rev-parse", main + "^{tree}"))
        self.assertEqual(report["prediction"], scan.prediction.identity(
            {key: value for key, value in report.items() if key != "prediction"}))
        for index, item in enumerate(report["candidates"][2:]):
            result = item["preparation"]
            self.assertNotIn("blobs", result)
            self.assertEqual(result["syntax"], dict(parsed=2, shared=0) if index < 2 else dict(parsed=0, shared=2))
        # A new syntax error in the later wave cannot borrow the previous blob.
        changed = self.commit("branch-5", {"branch-5.py": "if :"}, self.base)
        rows[4][3] = changed
        again = scan.scan(self.root, REPO, main, rows, test_later=True)
        self.assertNotEqual(report["prediction"], again["prediction"])
        self.assertEqual(again["candidates"][2]["preparation"]["syntax"]["shared"], 0)
        self.assertEqual(again["candidates"][4]["preparation"], dict(status="blocked", reason="python_syntax"))

    def test_failed_workers_cannot_contribute_private_syntax_state(self):
        rows = self.future(4)
        for malformed in (dict(status="checked", blobs=[B, B], checks=dict(python_files=2)),
                          dict(status="checked", blobs=[B], checks=dict(python_files=1),
                               syntax=dict(shared=1, parsed=0)),
                          dict(status="blocked", reason="python_syntax", blobs=[B])):
            with patch.object(scan, "preflight", return_value=malformed), self.assertRaises(ValueError):
                scan.scan(self.root, REPO, self.base, rows, test_later=True)
        with patch.object(scan.prediction, "runtime", return_value="b"*64), \
                self.assertRaises(scan.prediction.Blocked):
            scan.scan(self.root, REPO, self.base, rows, test_later=True)

    def test_pressure_limits_work_even_while_rotating(self):
        rows = self.future(7)
        with patch.object(scan, "available", return_value=1):
            report = scan.scan(self.root, REPO, self.base, rows, test_later=True, turn=5, budgeted=True)
        self.assertEqual(report["workers"], 1)
        self.assertEqual([x.get("wave") for x in report["candidates"]], [None, None, 2, None, None, None, 1])

    def test_turn_reaches_late_workers_through_cli(self):
        rows = self.future(8)
        with patch.dict(os.environ, LINURA_QUEUE_TURN="6"):
            result = self.cli(rows, self.base, prepare=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["preparation_turn"], 6)
        self.assertEqual([x.get("wave") for x in report["candidates"]],
                         [None, None, 1, 2, 2, None, None, 1])
        self.assertEqual(report["candidates"][-1]["preparation"]["status"], "checked")
        with patch.dict(os.environ, LINURA_QUEUE_TURN="0"):
            invalid = self.cli(rows, self.base, prepare=True)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertEqual(invalid.stdout, "")

    def test_overlaps_stacks_and_numeric_collisions_defer_before_work(self):
        rows = self.future(2)
        head = self.commit("late", {"second": "x"}, self.base)
        rows.extend([
            row(3, "early", self.commit("early", {"third": "y"}, head)),
            row(4, "late", head),
            row(5, "forward", self.commit("forward", {"fourth": "z"}, rows[0][3])),
            row(6, "overlap", self.commit("overlap", {"branch-2.py": "shared"}, self.base)),
            row(7, "adr", self.commit("adr", {"docs/decisions/02-change.md": "one"}, self.base)),
            row(8, "other", self.commit("other", {"docs/decisions/2-other.md": "two"}, self.base)),
            row(9, "free", self.commit("free", {"available": "free"}, self.base)),
        ])
        with patch.object(scan, "preflight", wraps=scan.preflight) as worker:
            report = scan.scan(self.root, REPO, self.base, rows, test_later=True)
        worker.assert_called_once_with(self.root, self.base, rows[-1], self.base)
        outcomes = [item["preparation"] for item in report["candidates"]]
        self.assertEqual([x["reason"] for x in outcomes[2:-1]],
                         ["stack", "stack", "stack", "shared_path", "decision_collision", "decision_collision"])
        self.assertEqual(outcomes[-1]["status"], "checked")

    def test_bad_candidates_block_locally_without_hiding_disjoint_work(self):
        rows = self.future(2)
        main = self.commit("main", {"common": "landed"}, self.base)
        for n, files in enumerate([{"common": "conflict"}, {"bad.py": "def syntax("},
                                   {"too_big": "x" * (1 << 20)}, {"clean.py": "x = 1"}], 3):
            rows.append(row(n, str(n), self.commit(str(n), files, self.base)))
        cli = self.cli(rows, main, prepare=True)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertNotIn("def syntax(", cli.stdout + cli.stderr)
        results = [item["preparation"] for item in json.loads(cli.stdout)["candidates"][2:]]
        self.assertEqual(results[:3], [dict(status="blocked", reason=reason)
                                       for reason in ("conflict", "python_syntax", "blob_limit")])
        self.assertEqual(results[3]["status"], "checked")

    def test_combined_blob_exceeds_limit_even_when_both_inputs_fit(self):
        rows = self.future(2)
        ancestor = self.commit("shared", {"file": "first\ncenter\nlast"}, self.base)
        half = "x" * (1 << 19)
        main = self.commit("main", {"file": half + "\ncenter\nlast"}, ancestor)
        head = self.commit("other", {"file": "first\ncenter\n" + half}, ancestor)
        rows.append(row(3, "other", head))
        report = scan.scan(self.root, REPO, main, rows, test_later=True)
        self.assertEqual(report["candidates"][2]["preparation"], dict(status="blocked", reason="blob_limit"))

    def test_stale_pin_anywhere_stops_second_pair_and_discards_first(self):
        rows = self.future(7)
        compare = scan.preflight
        for branch in ("main", "branch-1", "branch-3", "branch-7"):
            ref = "refs/remotes/origin/" + branch
            previous = self.git("rev-parse", ref)

            def race(repo, base, item, ancestor):
                answer = compare(repo, base, item, ancestor)
                if item[0] == 3:
                    self.git("update-ref", ref, rows[1][3])
                return answer

            with self.subTest(branch=branch), patch.object(scan, "preflight", side_effect=race) as work:
                with self.assertRaisesRegex(ValueError, "stale queue"):
                    scan.scan(self.root, REPO, self.base, rows, test_later=True)
                self.assertEqual(work.call_count, 2)
            self.git("update-ref", ref, previous)

    def test_worker_timeout_or_failure_never_returns_a_partial_report(self):
        rows = self.future(5)
        for error in (subprocess.TimeoutExpired("worker", 60), subprocess.CalledProcessError(1, "worker")):
            with patch.object(scan, "preflight", side_effect=error) as work:
                with self.assertRaises(type(error)):
                    scan.scan(self.root, REPO, self.base, rows, test_later=True)
                self.assertLessEqual(work.call_count, 2)

    @unittest.skipUnless(all(shutil.which(x) for x in ("bash", "jq", "timeout")), "Linux workflow tools")
    def test_workflow_discards_remote_changes_even_with_unchanged_local_refs(self):
        rows = self.future(3)
        self.git("checkout", "-q", "--detach", self.base)
        # A local repository serves as its own test remote. The stale
        # tracking ref must be reacquired before the first preflight.
        self.git("remote", "add", "origin", str(self.root))
        self.git("update-ref", "refs/heads/main", self.base)
        for item in rows:
            self.git("update-ref", "refs/heads/" + item[2], item[3])
        self.git("update-ref", "refs/remotes/origin/" + rows[-1][2], self.base)
        wrapper = self.root / "git"
        wrapper.write_text(r"""#!/bin/bash
set -e
if [[ "$1" == rev-parse ]]; then exec /usr/bin/git "$@"; fi
test "$GIT_ALLOW_PROTOCOL" = https
test ! -v GH_TOKEN
GIT_ALLOW_PROTOCOL=file exec /usr/bin/git "$@"
""")
        wrapper.chmod(0o700)
        tools = Path(scan.__file__).resolve().parent
        (self.root / "tools").symlink_to(tools, target_is_directory=True)
        workflow = (tools.parent / ".github/workflows/queue-overlap.yml").read_text(encoding="utf-8")
        script = workflow.split("run: |\n", 1)[1]
        api = r"""
        gh() {
          case "$2" in
            */commits/main)
              if test -f "$RUNNER_TEMP/report"; then
                echo "$AFTER_BASE"
                if [[ $FAIL == main ]]; then return 75; fi
              else git rev-parse HEAD; fi ;;
            */pulls\?*)
              if test -f "$RUNNER_TEMP/report"; then
                cat remote-after
                if [[ $FAIL == rows ]]; then return 75; fi
              else cat remote-before; fi ;;
            *) return 1 ;;
          esac
        }
        """

        def snapshot(name, items):
            (self.root / name).write_text(json.dumps(items))

        def invoke(base, fail=""):
            with tempfile.TemporaryDirectory() as temp:
                result = subprocess.run(["bash", "-c", api + script], cwd=self.root, timeout=30,
                                        env=dict(scan.ENV, RUNNER_TEMP=temp, GITHUB_REPOSITORY=REPO,
                                                 AFTER_BASE=base, FAIL=fail, PATH=f"{self.root}:/usr/bin:/bin",
                                                 GH_TOKEN=""), capture_output=True, text=True)
                self.assertTrue((Path(temp) / "report").exists())
                return result

        snapshot("remote-before", rows)
        for base, after in ((self.base, rows), (self.base, rows[1:]), (rows[1][3], rows)):
            snapshot("remote-after", after)
            result = invoke(base)
            if base == self.base and rows == after:
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout.splitlines()[1])
                self.assertEqual(report["candidates"][2]["preparation"]["status"], "checked")
                self.assertEqual(self.git("rev-parse", "origin/" + rows[-1][2]), rows[-1][3])
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [
                    "::notice::FIFO forecast discarded. Main or the open queue changed. No report published."])
        for payload, fail in (("", ""), ("[]\n[]", ""), ("[[null]]", ""), ("[]", "rows"), ("[]", "main")):
            (self.root / "remote-after").write_text(payload)
            result = invoke(rows[1][3], fail)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")


class Scheduling(unittest.TestCase):
    def plan(self, changes, turn=1):
        changed = dict(enumerate(({"front"}, {"next"}, *changes), start=1))
        rows = [row(n, f"pr-{n}", f"{n:040x}") for n in changed]
        answers = [dict(number=n, contains_heads=[], reversed_dependencies=[],
                        shared_with_earlier=[[i, len(files & changed[i])] for i in range(1, n)
                                             if files & changed[i]]) for n, files in changed.items()]
        scan.annotate_dependencies(answers, changed)
        batches = scan.schedule(rows, answers, [], turn)
        return [[item["number"] for _, item in batch] for batch in batches], answers

    def test_related_implementations_tests_and_generated_outputs_are_not_independent(self):
        for first, later, reason in (
                ("tools/benchmark.py", "tools/budget.py", "semantic_dependency"),
                ("tools/replay.py", "tests/test_trust.py", "semantic_dependency"),
                ("lean/HelperLifetime.lean", "tools/helper_lifetime.py", "semantic_dependency"),
                ("tools/new_profile.py", "tests/test_new_profile.py", "semantic_dependency"),
                ("tools/predict_build.py", ".github/workflows/forecast.yml", "semantic_dependency"),
                ("tools/forecast_freshness.py", "tools/forecast_build.py", "semantic_dependency"),
                ("tools/forecast_snapshot.sh", "tools/forecast_queue.py", "semantic_dependency"),
                ("contracts/claims.json", "docs/badges/stage.svg", "generated_output"),
                ("docs/qualification.md", "STATUS.md", "generated_output"),
                ("crates/arithmetic-fixtures/Cargo.toml", "Cargo.lock", "generated_output"),
                ("lean/SliceBounds.lean", "tools/incremental_build.py", "generated_output")):
            with self.subTest(first=first):
                batches, answers = self.plan([{first}, {later}, {"free"}])
                self.assertEqual(batches, [[3, 5]])
                self.assertEqual(answers[3]["preparation"], dict(status="deferred", reason=reason))
                self.assertEqual(answers[2]["chain_length"], 2)

    def test_duration_only_reorders_competitors_in_the_same_fifo_window(self):
        changes = [{"old.py"}, {"two.py", "more.py"}, {"one.py"}, {"tiny"}, {"small"}]
        batches, answers = self.plan(changes)
        self.assertEqual(batches, [[3, 6], [5, 4]])
        self.assertGreater(answers[3]["estimated_ms"], answers[4]["estimated_ms"])
        # Despite its high cost, a prerequisite outranks short unconnected tasks.
        self.assertEqual(self.plan(changes + [{"two.py"}])[0], [[3, 4], [6, 5]])
        for bad in (True, 0, 3):
            with self.assertRaises(ValueError):
                scan.schedule([], [], [], 1, workers=bad)

    def test_capacity_limits_leave_room_for_other_work(self):
        from tools import suite

        for slots, pressure, expected in ((8, True, 1), (2, False, 1), (8, False, 2)):
            with patch.object(suite, "capacity", return_value=slots), \
                    patch.object(suite, "memory_busy", return_value=pressure):
                self.assertEqual(scan.available(), expected)
        with patch.object(scan.os, "sysconf", side_effect=OSError):
            self.assertEqual(scan.available(), 1)

    def test_critical_chain_ranks_before_independent_work_without_reordering_queue(self):
        changes = [{"old"}, {"single"}, {"extra"}, {"parent"}, {"parent", "child"}, {"child"}]
        batches, answers = self.plan(changes)
        self.assertEqual(batches, [[3, 6], [4, 5]])
        self.assertEqual([x["number"] for x in answers], list(range(1, 9)))
        self.assertEqual([x["chain_length"] for x in answers[5:]], [3, 2, 1])
        self.assertEqual(answers[5]["wave"], 1)
        self.assertEqual(answers[6]["preparation"]["reason"], "shared_path")

    def test_exclusive_resources_cannot_share_a_wave_or_starve(self):
        changes = [{f"lean/X{i}.lean"} for i in range(96)] + [{"profiles/z/mod.rs"}, {"crates/y/a.rs"}]
        seen = set()
        for turn in range(1, 99):
            batches, answers = self.plan(changes, turn)
            self.assertEqual(batches[0][0], turn + 2)
            self.assertEqual(len(batches), 2)
            for batch in batches:
                self.assertEqual(len(batch), 2)
                self.assertEqual({tuple(answers[n-1]["resources"]) for n in batch}, {("rust",), ("lean",)})
                seen.update(batch)
        self.assertEqual(seen, set(range(3, 101)))
        jobs, items = self.plan(changes[:3])
        self.assertEqual(jobs, [[3], [4]])
        self.assertEqual(items[4]["preparation"]["reason"], "resource_limit")
        for bad in (False, 0, -1, 2**53):
            with self.assertRaises(ValueError):
                self.plan(changes[:1], bad)

    def test_stacked_dependency_counts_only_in_the_permitted_direction(self):
        _, answers = self.plan([{"a"}, {"b"}, {"c"}])
        answers[2]["contains_heads"] = [5]
        answers[2]["reversed_dependencies"] = [5]
        answers[3]["contains_heads"] = [3]
        scan.annotate_dependencies(answers, {row["number"]: set() for row in answers})
        self.assertEqual([x["chain_length"] for x in answers[2:]], [2, 1, 1])
