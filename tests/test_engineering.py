"""Opt-in I15 observations over synthetic first-parent, timing and job captures."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_review_guard as fixture  # noqa: E402
from test_pipeline import line, make_capture, observe, oid, runner, when  # noqa: E402
from tools import benchmark, engineering as progress, pipeline, review_guard, throughput  # noqa: E402


def facet(kind, name, *, receipt="b"*64, prior="a"*64, independent=None):
    return dict(kind=kind, id=name, after=receipt, before=prior, independent=independent,
                change="modified" if prior and receipt else None)


def capture():
    data, history = make_capture()
    detail = data["pipeline"]
    detail["timings"][0]["effort"] = [
        "Primary effort W1", "Secondary effort W2,W4", "Active engineering seconds 6"]
    detail["runners"] = [
        runner(data["runs"][2], [(72, 74, 84), (73, 76, 85)]),
        runner(data["runs"][3], [(102, 105, 118)])]
    review = dict(diagnostic_only=True, pr=2, head=oid(1002), base=oid(2), comment=1234, updated_at=when(90))
    proposal = dict(job=31, sha=oid(4000), parents=[oid(2), oid(1002)], tree=oid(5000))
    checkouts = [dict(job=job, sha=oid(commit), tree=oid(5000))
                 for job, commit in ((30, 1002), (31, 4000), (40, 3))]
    verification = dict(pr_run=3, push_run=4, proposal=proposal, review=review, checkouts=checkouts)
    observed = dict(number=2, head=oid(1002), parent=oid(2), landed=oid(3), kind="implementation",
                    findings=2, regressions=0, verification=verification)
    obligation = dict(key="parser.view", scope="1"*64, milestones=["A13", "A14"], contributors=[2],
                      landed=oid(3), completed_at=when(123),
                      requires=[facet("source", "field"), facet("model_proof", "bounded"),
                                facet("reusable", "view"), facet("rust_construct", "split")])
    detail.update(format=pipeline.PROGRESS_CAPTURE, engineering=[observed], obligations=[obligation])
    return data, history


def report(data, history):
    with patch.object(progress, "changes", return_value=(oid(5000), {"rust": dict(
            additions=1, deletions=0, binary=0, files=1)})):
        return observe(data, history)["engineering"]


class ReviewEvents(unittest.TestCase):
    def setUp(self):
        self.data, self.history = capture()
        self.pipeline = self.data["pipeline"]
        self.verify = self.pipeline["engineering"][0]["verification"]
        self.legacy = self.verify["review"]
        self.review = self.verify["review"] = self.receipt()

    def receipt(self, *, request=False, unedited=False, updated=93):
        """Use I16's real two-pass JSON writer with only the synthetic API adapter."""
        head, base = self.legacy["head"], self.legacy["base"]
        url = f"https://api.github.com/{review_guard.ROOT}/issues/2"
        with patch.multiple(fixture, HEAD=head, MAIN=base):
            api = fixture.ReviewGuardTests()
            api.setUp()
            api.pr["number"] = api.node["pullRequest"]["number"] = 2
            api.c["issue_url"] = url
            api.ready["created_at"] = when(62)
            args = ["2", head, base]
            if unedited:
                api.node.update(createdAt=when(92), lastEditedAt=None, updatedAt=when(92), editor=None)
                api.c.update(created_at=when(92), updated_at=when(92))
                api.history([])
            else:
                versions = []
                if request:
                    api.ready["created_at"] = when(43)
                    versions = [(when(45), fixture.body(fixture.running())), (when(50), fixture.body())]
                    comment = api.request(when(62))
                    comment["issue_url"] = api.timeline[-1]["issue_url"] = url
                    args.extend(["--request-id", str(comment["id"])])
                start = fixture.displayed(fixture.running(), when(63), request)
                finish = fixture.displayed(fixture.clean(), when(92)[:-1] + ".123456Z", request)
                api.history(versions + [(when(64), start), (when(92), finish)])
                api.node["updatedAt"] = api.c["updated_at"] = when(updated)

            def read(path, *params):
                # The shared API fixture routes PR 4. The captured history uses PR 2.
                return api.read(path.replace("/pulls/2", "/pulls/4").replace("/issues/2/", "/issues/4/"), *params)

            out = StringIO()
            with patch.object(review_guard, "api", side_effect=read), redirect_stdout(out):
                self.assertEqual(review_guard.main(args), 0)
            return json.loads(out.getvalue())

    def read(self):
        return report(self.data, self.history)

    def cli(self, expected):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in self.data.items():
                (Path(directory) / (name + ".json")).write_text(json.dumps(value))
            out, errors = StringIO(), StringIO()
            with patch.object(throughput, "history", return_value=self.history), \
                    patch.object(progress, "changes", return_value=(oid(5000), {})), \
                    redirect_stdout(out), redirect_stderr(errors):
                self.assertEqual(throughput.main(["--pipeline", oid(5), when(86400), "1", directory]), expected)
            if expected:
                self.assertFalse(out.getvalue())
                self.assertIn("inconsistent", errors.getvalue())
            else:
                self.assertFalse(errors.getvalue())
                result = json.loads(out.getvalue())
                self.assertEqual(result.pop("snapshot_sha256"),
                                 sha256(benchmark.comparable(self.data).encode()).hexdigest())
                return result

    def test_exact_current_and_legacy_receipts_through_pipeline_cli(self):
        self.assertEqual(len(self.review), 14)
        self.assertEqual(self.review["completed_at"], when(92))
        self.assertEqual(self.review["updated_at"], when(93))
        self.assertTrue(self.review["separate_update"])
        reference = self.cli(0)
        self.assertEqual(reference["engineering"]["matched_merges"], 1)
        self.assertEqual(reference["engineering"]["obligations"]["complete"], 1)
        for receipt in (self.legacy, self.receipt(updated=92), self.receipt(updated=95),
                        self.receipt(request=True), self.receipt(unedited=True)):
            with patch.dict(self.verify, review=receipt):
                self.assertEqual(self.cli(0), reference)
        with patch.dict(self.review, updated_at=when(96)):
            self.cli(2)

    def test_reject_partial_formats_mixed_evidence_and_stale_pins(self):
        for key in self.review:
            with self.subTest(key=key), patch.dict(self.review), self.assertRaises(ValueError):
                del self.review[key]
                self.read()
        for change in (dict(pr=3), dict(head=oid(999)), dict(base=oid(600)), dict(comment=True),
                       dict(diagnostic_only=1), dict(extra=0), dict(trigger_id=0), dict(trigger_id=True),
                       dict(trigger="recheck"), dict(trigger="request", trigger_id=self.review["comment"]),
                       dict(created_at=when(39)), dict(created_at=when(62)), dict(created_at=when(92)),
                       dict(triggered_at=when(61)), dict(triggered_at=when(63)), dict(completed_at=when(91)),
                       dict(completed_at=when(93), last_edited_at=when(93), separate_update=False),
                       dict(completed_at=when(91), last_edited_at=when(91)),
                       dict(last_edited_at=None), dict(last_edited_at=when(91)), dict(updated_at=when(91)),
                       dict(updated_at=when(92)), dict(separate_update=False), dict(separate_update=1)):
            with self.subTest(change=change), patch.dict(self.review, change), self.assertRaises(ValueError):
                self.read()
        self.pipeline["timings"] = []
        with self.assertRaises(ValueError):
            self.read()

    def test_display_is_optional_but_cannot_replace_or_contradict_publication(self):
        for clocks in ({}, {"security_review": when(64)}, {"code_review": when(70),
                        "security_review": when(92)[:-1] + ".9Z"}):
            with patch.dict(self.review, displayed_at=clocks):
                self.assertEqual(self.read()["matched_merges"], 1)
        for clocks in ([], {"other": when(80)}, {"code_review": False},
                       {"security_review": when(62)[:-1]+".9Z"}, {"code_review": when(93)},
                       {"code_review": when(80)[:-1]+".1234567Z"}):
            with self.subTest(clocks=clocks), patch.dict(self.review, displayed_at=clocks), \
                    self.assertRaises(ValueError):
                self.read()

    def test_unedited_and_reused_comments_keep_their_own_generation(self):
        fresh = self.receipt(unedited=True)
        for change in (dict(created_at=when(91)), dict(updated_at=when(93), separate_update=True)):
            with patch.dict(self.verify, review=fresh | change), self.assertRaises(ValueError):
                self.read()
        recovery = self.receipt(request=True)
        self.assertLess(recovery["created_at"], recovery["triggered_at"])
        with patch.dict(self.verify, review=recovery):
            self.assertEqual(self.read()["matched_merges"], 1)
            # One second cannot contain a distinct post-request running edit.
            self.pipeline["timings"][0]["events"][7] = line(91, "final_review_start")
            with patch.dict(recovery, triggered_at=when(91), displayed_at={}), self.assertRaises(ValueError):
                self.read()

    def test_request_and_summary_share_a_namespace_but_ready_ids_do_not(self):
        row = dict(number=2, head=oid(1002), parent=oid(2), opened_at=when(40), pr_updated_at=when(90))
        times = dict(final_review_start=throughput.stamp(when(62)),
                     final_review_complete=throughput.stamp(when(92)), merge_start=throughput.stamp(when(95)))
        seen = set()
        progress.review_event(self.review, row, times, seen)
        with self.assertRaises(ValueError):
            progress.review_event(self.review | dict(comment=9), row, times, seen)
        manual = self.receipt(request=True) | dict(comment=13)
        progress.review_event(manual, row, times, seen)
        for receipt in (manual | dict(comment=14), self.legacy | dict(comment=manual["trigger_id"]),
                        manual | dict(comment=15, trigger_id=self.review["comment"])):
            with self.assertRaises(ValueError):
                progress.review_event(receipt, row, times, seen)
        progress.review_event(self.legacy | dict(comment=self.review["trigger_id"]), row, times, seen)


class Engineering(unittest.TestCase):
    def setUp(self):
        self.data, self.history = capture()
        self.capture = self.data["pipeline"]
        self.row = self.capture["engineering"][0]
        self.goal = self.capture["obligations"][0]

    def read(self):
        return report(self.data, self.history)

    def test_exact_merge_and_completion_have_separate_denominators(self):
        info = self.read()
        self.assertEqual(info["sizes"]["files"]["median"], 1)
        self.assertEqual(info["unclassified"], 2)
        self.assertEqual(info["findings"]["unknown"], 2)
        self.assertEqual(info["regressions"]["count"], 0)
        self.assertEqual(info["observed_rolling_24h"]["latest"], 1)
        self.assertEqual(info["serialized_integration_s"]["median"], 65)
        outcomes = info["obligations"]
        self.assertEqual(outcomes["complete"], 1)
        self.assertEqual(outcomes["engineering_seconds_per_obligation"]["median"], 6)
        self.assertEqual(outcomes["runner_seconds_per_obligation"]["median"], 32)
        self.assertEqual(outcomes["facets"]["source"]["confirmed"], 1)

    def test_missing_correspondence_and_open_work_do_not_close_a_goal(self):
        self.goal["requires"][0].update(after=None, change=None)
        info = self.read()["obligations"]
        self.assertEqual(info["complete"], 0)
        self.assertEqual(info["outcomes"][0]["missing"], ["source/field"])
        self.assertEqual(info["facets"]["model_proof"]["confirmed"], 1)
        self.goal["requires"][0]["after"] = "b"*64
        self.goal["completed_at"] = None
        self.assertEqual(self.read()["obligations"]["complete"], 0)

    def test_size_is_advisory_for_corrections_and_infrastructure(self):
        for kind in ("correction", "infrastructure", "documentation", "experiment", "qualification"):
            self.row["kind"] = kind
            self.assertEqual(self.read()["obligations"]["completed_by_kind"], {kind: 1})

    def test_reject_duplicate_work_and_do_not_spend_shared_seconds_twice(self):
        other = deepcopy(self.goal)
        self.capture["obligations"].append(other)
        with self.assertRaises(ValueError):
            self.read()
        other["key"] = "parser.transport"
        with self.assertRaises(ValueError):
            self.read()
        other["requires"] = [facet("reusable", "view"), facet("end_to_end", "caller")]
        summary = self.read()["obligations"]
        self.assertEqual(summary["complete"], 2)
        self.assertEqual(summary["facets"]["reusable"]["observed_changes"], 1)
        self.assertEqual(summary["multi_outcome_contributors"], 1)
        self.assertIsNone(summary["engineering_seconds_per_obligation"]["median"])

    def test_unmatched_and_partial_evidence_stays_unknown(self):
        self.row["verification"] = None
        self.row["regressions"] = None
        info = self.read()
        self.assertEqual(info["obligations"]["complete"], 0)
        self.assertIsNone(info["regressions"]["percent_affected"])
        self.assertIsNone(info["observed_rolling_24h"])
        self.assertIsNone(info["matched_runner_seconds"])

    def test_missing_independent_evidence_and_unobserved_deltas(self):
        self.goal["requires"] = [facet("case", "Q05"), facet("gate", "V3"),
                                 facet("reproduction", "replay"), facet("native", "leaf", prior=None)]
        self.assertEqual(self.read()["obligations"]["complete"], 0)
        for item in self.goal["requires"][:3]:
            item["independent"] = "c"*64
        result = self.read()["obligations"]
        self.assertEqual(result["complete"], 1)
        self.assertEqual(result["facets"]["native"]["observed_changes"], 0)
        self.goal["requires"][0]["id"] = "Q22"
        with self.assertRaises(ValueError):
            self.read()

    def test_shared_proof_plus_diagnostic_counts_one_verification(self):
        second = dict(self.goal, key="parser.inspect",
                      requires=[facet("model_proof", "bounded"), facet("implementation", "renderer")])
        self.capture["obligations"].append(second)
        result = self.read()["obligations"]
        self.assertEqual(result["verifications"], 1)
        self.assertEqual(result["facets"]["model_proof"]["confirmed"], 1)
        self.row["kind"] = "documentation"
        self.assertEqual(self.read()["obligations"]["verifications"], 0)

    def test_earlier_diagnostic_cannot_inflate_the_same_integrated_proof(self):
        diagnostic = dict(self.goal, key="parser.inspect",
                          requires=[facet("model_proof", "bounded"), facet("implementation", "renderer")])
        self.capture["obligations"].append(diagnostic)
        for t in (122, 123, 124):
            diagnostic["completed_at"] = when(t)
            self.capture["obligations"].reverse()
            result = self.read()["obligations"]
            self.assertEqual(result["complete"], 2)
            self.assertEqual(result["verifications"], 1)
            self.assertEqual([o["key"] for o in result["outcomes"] if o["verification"]], ["parser.view"])
        # An unfinished superset cannot suppress an independently completed proof.
        self.goal["completed_at"] = None
        self.assertEqual(self.read()["obligations"]["verifications"], 1)
        self.goal["completed_at"] = when(123)
        diagnostic["requires"].append(facet("end_to_end", "caller"))
        self.assertEqual(self.read()["obligations"]["verifications"], 2)
        self.row["kind"] = "experiment"
        self.assertEqual(self.read()["obligations"]["verifications"], 0)

    def test_changed_does_not_mean_new(self):
        item = self.goal["requires"][-1]
        metric = "distinct_introduced_ids"
        self.assertEqual(self.read()["obligations"]["facets"]["rust_construct"][metric], 0)
        item["change"] = "introduced"
        self.assertEqual(self.read()["obligations"]["facets"]["rust_construct"][metric], 1)
        item["before"] = None
        with self.assertRaises(ValueError):
            self.read()

    def test_scoped_assumption_reduction_needs_prior_evidence(self):
        item = facet("assumption_narrowed", "field.extraction", prior=None)
        self.goal["requires"].append(item)
        self.assertEqual(self.read()["obligations"]["complete"], 0)
        item.update(before="d"*64, change="modified")
        self.assertEqual(self.read()["obligations"]["complete"], 1)
        item["before"] = item["after"]
        with self.assertRaises(ValueError):
            self.read()

    def test_stale_pair_job_comment_or_tree_never_counts(self):
        receipts = self.row["verification"]
        for target, key, wrong in (
            (self.row, "head", oid(999)), (self.row, "parent", oid(999)), (self.row, "landed", oid(999)),
            (receipts["checkouts"][0], "sha", oid(40)), (receipts["checkouts"][1], "tree", oid(6)),
            (receipts["checkouts"][2], "job", 30), (receipts, "checkouts", []),
            (receipts, "pr_run", 2), (receipts, "push_run", 5),
            (receipts["proposal"], "parents", [oid(1002), oid(2)]),
            (receipts["proposal"], "tree", oid(999)), (receipts["proposal"], "job", 30),
            (receipts["review"], "pr", 3), (receipts["review"], "head", oid(40)),
            (receipts["review"], "base", oid(4)), (receipts["review"], "updated_at", when(61)),
            (receipts["review"], "updated_at", when(94)), (receipts["review"], "comment", True),
            (self.goal, "completed_at", when(110)), (self.goal, "completed_at", when(86401)),
            (self.goal, "contributors", [2, 2]), (self.goal, "landed", oid(4)),
            (self.goal, "milestones", ["A13", "A13"]), (self.goal, "milestones", ["A99"]),
            (self.row, "findings", False), (self.row, "regressions", -1)
        ):
            with self.subTest(key=key), patch.dict(target, {key: wrong}), self.assertRaises(ValueError):
                self.read()

    def test_failed_checks_and_missing_roles_refuse_exact_claim(self):
        for run in (self.data["runs"][2], self.data["runs"][3]):
            with patch.dict(run, conclusion="failure"), self.assertRaises(ValueError):
                self.read()
        self.capture["runners"].pop()
        with self.assertRaises(ValueError):
            self.read()

    def test_distributed_work_requires_every_contributor(self):
        first = self.row
        later = dict(first, number=3, parent=oid(3), landed=oid(4), head=oid(1003), verification=None)
        self.capture["engineering"].append(later)
        self.goal.update(contributors=[2, 3], landed=oid(4), completed_at=when(230))
        self.assertEqual(self.read()["obligations"]["complete"], 0)
        data = self.data
        self.capture["runners"].extend([
            runner(data["runs"][4], [(172, 174, 184), (173, 176, 185)]),
            runner(data["runs"][5], [(202, 205, 218)])])
        self.capture["timings"].append(dict(number=3, events=[
            f"- {when(100 + time)} {stage} {oid(1003)} {oid(3)}" for time, stage in (
                (32, "implementation_start"), (41, "author_handoff"), (42, "review_start"),
                (55, "review_handoff"), (56, "fifo_reserved"), (62, "final_review_start"),
                (92, "final_review_complete"), (95, "merge_start"))]))
        old = first["verification"]
        later["verification"] = dict(pr_run=5, push_run=6,
            checkouts=[dict(job=job, sha=oid(commit), tree=oid(5000))
                       for job, commit in ((50, 1003), (51, 4001), (60, 4))],
            proposal=dict(old["proposal"], job=51, sha=oid(4001), parents=[oid(3), oid(1003)]),
            review=dict(old["review"], pr=3, head=oid(1003), base=oid(3), comment=1235, updated_at=when(190)))
        result = self.read()["obligations"]
        self.assertEqual(result["complete"], 1)
        self.assertEqual(result["runner_seconds_per_obligation"]["median"], 64)
        self.assertIsNone(result["engineering_seconds_per_obligation"]["median"])
        # Two different parent pairs cannot describe the same Git commit.
        check = later["verification"]
        with patch.dict(check["proposal"], sha=oid(4000)), patch.dict(check["checkouts"][1], sha=oid(4000)):
            with self.assertRaisesRegex(ValueError, "stale proposed tree"):
                self.read()
        later["verification"]["review"]["comment"] = 1234
        with self.assertRaises(ValueError):
            self.read()

    def test_empty_observations_and_legacy_inputs_preserve_missingness(self):
        self.capture.update(engineering=[], obligations=[])
        info = self.read()
        self.assertIsNone(info["obligations"]["complete"])
        self.assertIsNone(info["obligations"]["daily"][0]["observed_verifications"])
        self.assertEqual(info["unclassified"], 3)
        self.capture["format"] = pipeline.WORK_CAPTURE
        with self.assertRaises(ValueError):
            self.read()
        for field in ("engineering", "obligations"):
            del self.capture[field]
        with patch.object(progress, "changes", side_effect=AssertionError("unexpected diff")):
            result = observe(self.data, self.history)
        self.assertNotIn("engineering", result)
        self.assertEqual(result["format"], pipeline.WORK_REPORT)

    def test_partial_history_cannot_invent_repairs_or_work(self):
        timing = self.capture["timings"][0]
        timing.update(events=timing["events"][4:], left_truncated=True)
        del timing["effort"]
        result = self.read()
        self.assertEqual(result["matched_merges"], 1)
        self.assertEqual(result["repairs"]["observed"], 0)
        self.assertIsNone(result["obligations"]["engineering_seconds_per_obligation"]["median"])
        self.capture["timings"].append(deepcopy(timing))
        with self.assertRaises(ValueError):
            self.read()

    def test_explicit_run_base_conflict_beats_the_checkout_projection(self):
        self.data["runs"][2]["pull_requests"] = [dict(number=2, head=oid(1002), base=oid(88))]
        with self.assertRaises(ValueError):
            self.read()

    def test_evidence_and_reviews_cannot_move_across_targets(self):
        next_target = dict(self.goal, scope="8"*64, key="parser.another")
        self.capture["obligations"].append(next_target)
        with self.assertRaises(ValueError):
            self.read()
        self.capture["obligations"].pop()
        self.goal["requires"] = [facet("case", "Q01", independent="a"*64)]
        with self.assertRaises(ValueError):
            self.read()

    def test_repaired_impl_and_repeated_sections_count_each_transition_once(self):
        timing = self.capture["timings"][0]
        base = timing.pop("events")
        # A diagnostic history may include a fresh integrated sync after repair.
        from test_pipeline import line
        repairs = [line(57, "repair_requested", 42), line(57, "repair_start", 42),
                   line(58, "repair_handoff", 43), line(59, "sync_start", 43)]
        timing.update(sections=[base[:5] + repairs, [repairs[-1], *base[6:]]])
        self.assertEqual(self.read()["repairs"]["count"], 1)

    def test_cli_efficiency_reuses_the_paired_workload_reader(self):
        from tools import benchmark, real_workload
        from test_paired_graph import PairedGraph

        PairedGraph.setUpClass()
        phases = {name: dict(details=benchmark.comparable(row), cpu_ns=10, wall_ns=25)
                  for name, row in PairedGraph.rows.items()}
        sample = dict(phases=phases, run=1, benchmark_workload="f" * 64)
        record = dict(measurements=[dict(phase="suite", cpu_ns=600, wall_ns=450)], max_process_rss_kib=512)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.json"
            path.write_text(json.dumps(record))
            output = StringIO()
            with patch.object(real_workload, "summarize", return_value=sample) as validated, redirect_stdout(output):
                self.assertEqual(throughput.main(["--efficiency", str(path)]), 0)
            validated.assert_called_once_with(record, progress.native.ROOT)
            result = json.loads(output.getvalue())
        self.assertEqual(result["suite"]["cpu_ns"], 600)
        self.assertEqual(set(result["pairs"]), {"private", "shared", "remove", "detached"})
        self.assertEqual(result["pairs"]["detached"]["a4_callbacks"]["selective"]["workers"], 0)

    def test_nonverification_outcome_and_conflicting_reuse(self):
        self.row["kind"] = "infrastructure"
        self.goal["requires"] = [facet("implementation", "runner")]
        summary = self.read()["obligations"]
        self.assertEqual((summary["complete"], summary["verifications"]), (1, 0))
        other = deepcopy(self.goal)
        other.update(key="infrastructure.second", requires=[facet("implementation", "runner", receipt="c"*64),
                                                           facet("source", "rust")])
        self.capture["obligations"].append(other)
        with self.assertRaises(ValueError):
            self.read()

    def test_git_diff_categories_and_binary_unknowns(self):
        packet = oid(7).encode() + b"\0\n1\t2\tx.rs\000-\t-\tassets/file\0003\t4\ttests/tab\tfile\0"
        with patch.object(progress.native, "run_tool", return_value=packet):
            tree, result = progress.changes(oid(2))
        self.assertEqual(tree, oid(7))
        self.assertEqual(result["other"]["binary"], 1)
        self.assertEqual(result["tests"]["additions"], 3)
        self.assertEqual(result["rust"]["deletions"], 2)
        for malformed in (packet[:-1], packet.replace(b"1\t2", b"1\t-"), packet[1:]):
            with patch.object(progress.native, "run_tool", return_value=malformed), self.assertRaises(ValueError):
                progress.changes(oid(2))

    def test_cli_round_trip_and_efficiency_requires_a_validated_workload(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in self.data.items():
                (Path(directory) / (name + ".json")).write_text(json.dumps(value))
            args = ["--pipeline", oid(5), when(86400), "1", directory]
            out = StringIO()
            with patch.object(throughput, "history", return_value=self.history), redirect_stdout(out), \
                    patch.object(progress, "changes", return_value=(oid(5000), {})):
                self.assertEqual(throughput.main(args), 0)
            self.assertEqual(json.loads(out.getvalue())["engineering"]["matched_merges"], 1)
            with redirect_stderr(StringIO()):
                self.assertEqual(throughput.main(["--efficiency", str(Path(directory) / "pipeline.json")]), 2)

    def test_efficiency_does_not_add_nested_clocks_or_hide_negative_deltas(self):
        from tools import paired_graph

        full = dict(submitted=3, packet_bytes=200, cpu_ns=100, wall_ns=200)
        paired = dict(pairs={"private": dict(a4_callbacks=dict(full=full, selective=dict(full, wall_ns=250)))})
        record = dict(measurements=[dict(phase="suite", cpu_ns=700, wall_ns=600)], max_process_rss_kib=512)
        with patch.object(paired_graph, "report", return_value=paired) as checked:
            result = progress.efficiency(record)
            checked.assert_called_once_with(record)
        self.assertEqual(result["suite"]["cpu_ns"], 700)
        self.assertEqual(result["pairs"]["private"]["observed_difference"]["wall_ns"], -50)


if __name__ == "__main__":
    unittest.main()
