"""Reproducible, untrusted timing and capacity projections over the #112 history fixtures."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_runner_capacity import API, entry  # noqa: E402
from test_throughput import ORIGIN, fixture, oid, when  # noqa: E402
from tools import pipeline, pipeline_timing as timing, throughput  # noqa: E402

DAY = throughput.DAY


def line(at, event, head=1002, base=2):
    return f"- {when(at)} {event} {oid(head)} {oid(base)}"


def events():
    return [line(32, "implementation_start", 40), line(41, "author_handoff", 40),
            line(42, "review_start", 40), line(55, "review_handoff", 42),
            line(56, "fifo_reserved", 42), line(58, "sync_start", 42), line(61, "sync_complete"),
            line(62, "final_review_start"), line(92, "final_review_complete"), line(95, "merge_start")]


def make_capture():
    data, history = fixture()
    data["pipeline"] = dict(format=pipeline.CAPTURE, main=oid(5), end=when(DAY),
                            timings=[dict(number=2, events=events())], runners=[], forecasts=[], profiles=[])
    return data, history


def observe(data, history):
    return throughput.summarize(data, oid(5), when(DAY), 1, history)


def runner(run, intervals):
    # Reuse the runner-capacity fixtures with this capture's exact clocks and identities.
    at = throughput.stamp(run["created_at"]) - ORIGIN
    with patch("test_runner_capacity.stamp", side_effect=when):
        result = entry(run["id"], at, intervals)
    ident, sha = run["id"], run["head_sha"]
    url = f"{API}/runs/{ident}"
    result["expected"].update(id=ident, sha=sha)
    result["run"].update(**run, url=url, head_commit=dict(id=sha))
    for job in result["jobs"]["jobs"]:
        job.update(head_sha=sha, head_branch=run["head_branch"], run_id=ident, run_url=url)
    return result


class Timing(unittest.TestCase):
    def test_exact_pins_independent_phases_and_absent_history(self):
        data, history = make_capture()
        result = observe(data, history)
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["queue"]["missing"], 2)
        self.assertIsNone(result["queue"]["empty_seconds"])
        self.assertEqual(result["queue"]["observed_seconds_by_depth"], {0: DAY-1, 1: 1})
        expected = dict(start_to_creation=8, implementation=9, author_to_reviewer=1,
                        internal_review=13, reviewer_to_merger=1, eligible_to_reservation=1,
                        synchronization=3, final_review=30, merge=5)
        for key, value in expected.items():
            self.assertEqual(result["seconds"][key], dict(count=1, median=value, p90=None, p95=None))
        self.assertEqual(result["observed_critical_gate"]["final_review"], 1)
        self.assertEqual(result["seconds"]["merge_interval"]["count"], 2)
        self.assertEqual(result["seconds"]["review_run_overlap"]["median"], 20)
        self.assertIsNone(result["seconds"]["review_job_overlap"]["median"])
        self.assertIsNone(result["supply"]["estimated_ready_target"])
        self.assertEqual(result["seconds"]["repair"]["count"], 0)

    def test_repairs_return_to_the_same_position_and_invalidate_previous_review(self):
        data, history = make_capture()
        queue = data["pipeline"]["timings"][0]
        queue["events"] = events()[:8] + [
            line(63, "final_review_complete"), line(64, "repair_requested"), line(65, "repair_start"),
            line(66, "conflict_start"), line(67, "conflict_resolved", 200), line(68, "repair_handoff", 201),
            line(68, "fifo_reserved", 201), line(69, "sync_start", 201), line(70, "sync_complete"),
            line(70, "final_review_start"), *events()[8:]]
        actual = observe(data, history)
        self.assertEqual(actual["seconds"]["final_review"]["count"], 2)
        self.assertEqual(actual["seconds"]["conflict_resolution"]["median"], 1)
        self.assertEqual(actual["seconds"]["repair"]["median"], 3)
        self.assertEqual(actual["observed_critical_gate"]["final_review"], 1)
        del queue["events"][-3:-1]
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_restarts_count_one_prefix_once_and_never_advance_it(self):
        data, history = make_capture()
        data["pipeline"]["timings"] = [dict(number=5, events=events()[:4])]
        data["pulls"].append(dict(number=5, state="open", created_at=when(40), merged_at=None,
                                  head=oid(42), base=oid(2)))
        prior = deepcopy(data)
        first = observe(data, history)
        self.assertEqual(first["queue"]["observed_ready_at_end"], 1)
        self.assertEqual(first, observe(data, history))
        self.assertEqual(data, prior)
        data["pipeline"]["timings"] *= 2
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_duplicate_stale_partial_ambiguous_and_unknown_timing_inputs(self):
        data, history = make_capture()
        record = data["pipeline"]["timings"][0]
        for bad in (events()[:-1], events()[1:], events()[:3]+events()[2:],
                    [*events()[:3], line(55, "review_handoff", 42, 4), *events()[4:]],
                    [*events()[:8], line(98, "final_review_complete"), events()[-1]],
                    [*events()[:8], line(92, "final_review_complete", 44), events()[-1]],
                    [*events()[:-1], line(95, "approve")], ["bad"], [], None):
            record["events"] = bad
            with self.assertRaises(ValueError):
                observe(data, history)
        for field in ("main", "end"):
            data, history = make_capture()
            data["pipeline"][field] = "stale"
            with self.assertRaises(ValueError):
                observe(data, history)

    def test_legacy_observations_require_explicit_partial_coverage(self):
        for index in (2, 3, 4):
            data, history = make_capture()
            record = data["pipeline"]["timings"][0]
            record["events"] = events()[index:]
            with self.assertRaises(ValueError):
                observe(data, history)
            record["left_truncated"] = True
            result = observe(data, history)
            self.assertEqual(result["queue"]["left_truncated"], 1)
            self.assertIsNone(result["queue"]["empty_seconds"])
            self.assertEqual(result["seconds"]["internal_review"]["count"], int(index == 2))
            self.assertEqual(result["seconds"]["implementation"]["count"], 0)

    def test_historical_sections_preserve_superseded_work_and_exact_final_gate(self):
        data, history = make_capture()
        # A newer sync was written into a different section from the rest
        # of the observations. The first cycle has no repair or fresh sync start.
        prior = [line(52, "fifo_reserved", 42, 4), line(52, "sync_start", 42, 4),
                 line(52, "sync_complete", 42, 4), line(53, "final_review_start", 42, 4),
                 line(56, "final_review_complete", 42, 4)]
        record = dict(number=2, left_truncated=True,
                      sections=[[events()[6]], [*prior, *events()[7:]], [prior[-1]]])
        data["pipeline"]["timings"] = [record]
        result = observe(data, history)
        self.assertEqual(result["queue"]["superseded_cycles"], 1)
        self.assertEqual(result["queue"]["duplicate_section_events"], 1)
        self.assertIsNone(result["queue"]["empty_seconds"])
        self.assertEqual(result["seconds"]["final_review"]["count"], 2)
        self.assertEqual(result["seconds"]["synchronization"]["count"], 1)
        self.assertEqual(result["observed_critical_gate"], {"final_review": 1, "missing_review_timing": 2})
        self.assertIsNone(result["seconds"]["eligible_to_reservation"]["median"])
        for sections in ([prior, events()[7:]], [[*prior, prior[-1]], events()[6:]],
                         [list(reversed(prior)), events()[6:]], [prior, [events()[6], events()[-1]]],
                         [[line(58, "sync_complete", 42, 4)], prior, events()[7:]],
                         [prior, events()[6:], ["not an event"]], [], [None]):
            with patch.dict(record, sections=sections), self.assertRaises(ValueError):
                observe(data, history)

    def test_replenishment_and_observed_forecast_pause_have_separate_denominators(self):
        data, history = make_capture()
        record = data["pipeline"]["timings"][0]
        first = observe(data, history)
        self.assertIsNone(first["waiting"]["forecast_wait_s"])
        self.assertEqual(first["waiting"]["replenishment_s"],
                         dict(next_draft_absent=40, next_draft_in_preparation=15))
        record["events"][5:5] = [line(56, "forecast_wait_start", 42), line(58, "forecast_wait_end", 42)]
        report = observe(data, history)
        self.assertEqual(report["waiting"]["forecast_wait_s"], 2)
        self.assertEqual(report["seconds"]["synchronization"]["median"], 3)
        self.assertEqual(report["seconds"]["eligible_to_reservation"]["median"], 1)
        record["events"].pop(6)
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_legacy_reservation_before_predecessor_cannot_claim_eligibility(self):
        data, history = make_capture()
        data["pulls"][1]["created_at"] = when(-5)
        data["pipeline"]["timings"] = [dict(number=2, left_truncated=True,
                                             events=[line(-1, "fifo_reserved", 42), *events()[5:]])]
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_reservation_and_sync_cannot_mix_bases_even_after_matching_the_reported_base(self):
        data, history = make_capture()
        record = data["pipeline"]["timings"][0]
        for index in (4, 5, 6):
            lines = events()
            lines[index] = lines[index][:-40] + oid(5)
            with patch.dict(record, events=lines), self.assertRaises(ValueError):
                observe(data, history)
        record["events"] = [*events()[:4], *(item[:-40] + oid(5) for item in events()[4:])]
        data["pulls"][1]["base"] = oid(5)
        with self.assertRaisesRegex(ValueError, "landed parent"):
            observe(data, history)
        open_pull = dict(data["pulls"][1], state="open", merged_at=None, head=oid(42), base=oid(5))
        with self.assertRaisesRegex(ValueError, "integrated base"):
            timing.replay(open_pull, events()[:5], ORIGIN + DAY)

    def test_draft_pins_follow_actual_work_without_assuming_the_live_base_is_its_parent(self):
        data, history = make_capture()
        extra = data["pipeline"]["timings"]
        revised = [line(32, "implementation_start", 38), *events()[1:4]]
        data["pulls"].append(dict(number=5, state="open", created_at=when(40), merged_at=None,
                                  head=oid(42), base=oid(3)))
        extra.append(dict(number=5, events=revised))
        self.assertEqual(observe(data, history)["queue"]["observed_ready_at_end"], 1)
        revised.extend([line(300, "fifo_reserved", 42, 3), line(301, "sync_start", 42, 3),
                        line(302, "sync_complete", 44, 3)])
        with self.assertRaises(ValueError):
            observe(data, history)
        data["pulls"][-1]["head"] = oid(44)
        self.assertEqual(observe(data, history)["queue"]["observed_ready_at_end"], 0)
        data["pulls"][-1]["base"] = oid(2)
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_no_submitted_work_is_distinct_from_unknown_integration_readiness(self):
        data, history = make_capture()
        result = observe(data, history)
        queue = result["queue"]
        self.assertEqual(queue["no_open_seconds"], DAY - 3 * 60)
        self.assertIsNone(queue["empty_seconds"])
        self.assertEqual(queue["created"], 3)
        self.assertEqual(result["waiting"]["candidate_idle_s"]["after_last_gate"], 3)
        self.assertIsNone(result["waiting"]["external_queue_s"])
        self.assertIsNone(result["concurrent_service"]["percent"])
        data["pulls"].append(dict(number=6, state="closed", created_at=when(1), merged_at=None))
        with self.assertRaises(ValueError):
            observe(data, history)
        data["pulls"][-1]["closed_at"] = when(11)
        self.assertEqual(observe(data, history)["queue"]["no_open_seconds"], DAY - 190)

    def test_full_drain_depth_and_replenishment_estimate_use_observed_rates(self):
        data, history = make_capture()
        data["pipeline"]["timings"] = []
        for number in range(5, 105):
            data["pulls"].append(dict(number=number, state="open", created_at=when(40), merged_at=None,
                                      head=oid(42), base=oid(2)))
            data["pipeline"]["timings"].append(dict(number=number, events=events()[:4]))
        self.assertEqual(observe(data, history)["queue"]["observed_ready_at_end"], 100)
        measured = dict(review_handoff_interval=[500]*11, guarded_interval=[200]*11)
        self.assertEqual(timing.supply(measured)["estimated_ready_target"], 3)
        measured["review_handoff_interval"] = [20200]*11
        self.assertTrue(timing.supply(measured)["exceeds_drain_limit"])
        self.assertEqual(timing.supply(measured)["estimated_ready_target"], 100)
        self.assertEqual(timing.stats(range(20)), dict(count=20, median=9.5, p90=17, p95=18))


class Integration(unittest.TestCase):
    def test_instrumented_jobs_overlap_without_double_counting_the_pair(self):
        data, history = make_capture()
        prior, current = data["runs"][1:3]
        prior["updated_at"] = when(85)
        extra = data["pipeline"]
        extra["runners"] = [runner(prior, [(2, 4, 82)]), runner(current, [(72, 74, 84), (73, 76, 85)])]
        extra["profiles"] = [dict(job=30, objects="restored", fallback=False, comparison="warm", cold_ms=4000,
                                  integration_ms=1000, pressure_waits=1)]
        result = observe(data, history)
        self.assertEqual(result["runner_observation"]["peak_jobs"], 3)
        self.assertEqual(result["seconds"]["job_overlap"]["median"], 8)
        self.assertEqual(result["seconds"]["review_run_overlap"]["median"], 20)
        self.assertEqual(result["seconds"]["review_job_overlap"]["median"], 11)
        self.assertEqual(result["seconds"]["landing_to_job_start"]["median"], 74)
        self.assertEqual(result["seconds"]["head"]["median"], 10)
        self.assertEqual([item["minutes"] for item in result["ci_targets"]], [8, 6, 5])
        self.assertEqual(result["ci_targets"][0]["pr_ci"]["percent"], 100)
        self.assertEqual(result["seconds"]["merge_job"]["median"], 9)
        self.assertEqual(result["workload"]["object_reuse"]["percent"], 100)
        self.assertEqual(result["workload"]["missing"], 2)
        for value in (True, 12345, -1, 9999):
            extra["profiles"][0]["cold_ms"] = value
            with self.assertRaises(ValueError):
                observe(data, history)
        extra["profiles"][0]["cold_ms"] = 4000
        extra["profiles"][0]["fallback"] = True
        with self.assertRaises(ValueError):
            observe(data, history)
        extra["profiles"].clear()
        extra["runners"].append(deepcopy(extra["runners"][0]))
        with self.assertRaises(ValueError):
            observe(data, history)
        extra["runners"].pop()
        prior["updated_at"] = when(84)
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_incremental_reuse_and_comparison_fallback_have_separate_denominators(self):
        data, history = make_capture()
        extra = data["pipeline"]
        extra["runners"] = [runner(data["runs"][2], [(72, 74, 84), (73, 76, 85)])]
        sample = dict(job=30, objects="compiled", fallback=True, comparison="fresh", cold_ms=4000,
                      integration_ms=1000, pressure_waits=1)
        extra["profiles"] = [sample, dict(sample, job=31, fallback=None, comparison="unreviewed")]
        workload = observe(data, history)["workload"]
        self.assertEqual(workload["fallback"], dict(count=1, total=1, percent=100))
        self.assertEqual(workload["comparison_fallback"], dict(count=1, total=2, percent=50))
        self.assertEqual(workload["pressure_waits"]["median"], 1)
        for key, value in (("job", 31), ("comparison", "warm"), ("fallback", 0), ("pressure_waits", True)):
            with patch.dict(sample, {key: value}), self.assertRaises(ValueError):
                observe(data, history)

    def test_cold_schedule_unknown_or_distinct_from_diagnostic_pressure(self):
        data, history = make_capture()
        extra = data["pipeline"]
        extra["runners"] = [runner(data["runs"][2], [(72, 74, 84), (73, 76, 85)])]
        profile = dict(job=30, objects=None, fallback=None, comparison=None, cold_ms=4000,
                       integration_ms=1000, pressure_waits=1)
        extra["profiles"] = [profile]
        self.assertIsNone(observe(data, history)["workload"]["overlap_ns"]["median"])
        schedule = dict(pressure_waits=3, io_backoffs=2, overlap_ns=4_000_000_000)
        profile["cold_schedule"] = schedule
        workload = observe(data, history)["workload"]
        self.assertEqual(workload["pressure_waits"]["median"], 1)
        self.assertEqual(workload["cold_pressure_waits"]["median"], 3)
        self.assertEqual(workload["io_backoffs"]["median"], 2)
        self.assertEqual(workload["overlap_ns"]["median"], 4_000_000_000)
        for key, value in (("pressure_waits", True), ("io_backoffs", 4), ("overlap_ns", -1),
                           ("overlap_ns", 4_002_000_000), ("unknown", 1)):
            with patch.dict(schedule, {key: value}), self.assertRaises(ValueError):
                observe(data, history)

    def test_stale_forecasts_and_failures_stay_distinct(self):
        data, history = make_capture()
        runs = data["pipeline"]["forecasts"]
        row = dict(id=30, attempt=1, base=oid(2), started_at=when(4), updated_at=when(18),
                   conclusion="success", result="published", pair=dict(prediction="a"*64,
                                                                        heads=[[2, oid(1002)], [3, oid(1003)]]))
        runs.extend([row, dict(row, id=31, result="discarded", pair=None),
                     dict(row, id=32, result=None, pair=None, conclusion="failure")])
        result = observe(data, history)
        self.assertEqual(result["forecasts"]["outcomes"], dict(published=1, useful_exact_pair=1,
                                                               discarded=1, failure=1))
        row["pair"]["heads"][1][1] = oid(7)
        self.assertEqual(observe(data, history)["forecasts"]["outcomes"]["different_pair"], 1)
        for mutated in (dict(row), dict(row, id=33, result="discarded"),
                        dict(row, id=33, conclusion="failure"), dict(row, id=33, base=oid(42))):
            runs.append(mutated)
            with self.assertRaises(ValueError):
                observe(data, history)
            runs.pop()

    def test_slow_main_contributes_only_the_interval_after_all_other_observed_gates(self):
        data, history = make_capture()
        data["runs"][1]["updated_at"] = when(94)
        report = observe(data, history)
        self.assertEqual(report["waiting"]["necessary_wait_s"]["preceding_main_only"], 2)
        self.assertEqual(report["waiting"]["candidate_idle_s"]["after_last_gate"], 1)
        data["runs"][1]["updated_at"] = when(96)
        with self.assertRaises(ValueError):
            observe(data, history)

    def test_attempts_and_missing_predecessor_do_not_create_success(self):
        data, history = make_capture()
        runs = data["runs"]
        runs[1]["conclusion"] = "failure"
        runs.extend([dict(runs[2], id=80, created_at=when(41), run_started_at=when(42),
                          updated_at=when(50), conclusion="failure"),
                     dict(runs[2], id=81, run_attempt=2, head_branch="other", head_sha=oid(9)),
                     dict(runs[2], id=82, conclusion="cancelled", head_branch="cancelled")])
        result = observe(data, history)
        self.assertEqual(result["ci_attempts"]["recovered_same_revision"]["count"], 1)
        self.assertEqual(result["ci_attempts"]["known_extra_attempts"], 1)
        self.assertEqual(result["ci_attempts"]["outcomes"]["cancelled"], 1)
        self.assertNotIn("final_review", result["observed_critical_gate"])
        self.assertEqual(result["rolling_guarded"]["latest"], 1)

    def test_rolling_counts_only_when_confirmed_and_expires_at_open_boundary(self):
        rows = [dict(guarded=True, merged_at=when(2), main_updated_at=when(DAY+1)),
                dict(guarded=True, merged_at=when(5), main_updated_at=when(DAY+1)),
                dict(guarded=False, merged_at=when(6), main_updated_at=when(7))]
        report = pipeline.rolling(rows, ORIGIN, ORIGIN+DAY+2)
        self.assertEqual(report["best"], 2)
        self.assertEqual(report["first_best_end"], when(DAY+1))
        self.assertEqual(report["worst"], 0)
        self.assertEqual(report["latest"], 1)
        self.assertEqual(pipeline.rolling(rows, ORIGIN, ORIGIN+DAY)["best"], 0)

    def test_command_reads_exact_export_twice_and_rejects_duplicate_keys(self):
        data, history = make_capture()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for name, value in data.items():
                (path / (name + ".json")).write_text(json.dumps(value))
            args = ["--pipeline", oid(5), when(DAY), "1", temp]
            out = StringIO()
            with patch.object(throughput, "history", return_value=history), redirect_stdout(out):
                self.assertEqual(throughput.main(args), 0)
            self.assertEqual(json.loads(out.getvalue())["format"], pipeline.REPORT)
            with patch.object(throughput, "history", return_value=history), redirect_stderr(StringIO()):
                with patch.object(throughput, "load", side_effect=[data, {}]):
                    self.assertEqual(throughput.main(args), 2)
                (path / "pipeline.json").write_text('{"main":true,"main":"bad"}')
                self.assertEqual(throughput.main(args), 2)


class Effort(unittest.TestCase):
    def test_primary_only_and_same_verified_window(self):
        data, history = make_capture()
        prior = observe(data, history)
        item = data["pipeline"]["timings"][0]
        item["effort"] = ["Primary effort A", "Secondary effort B,D", "Active engineering seconds 6"]
        after = observe(data, history)
        self.assertEqual(prior["rolling_guarded"], after["rolling_guarded"])
        self.assertEqual(prior["queue"], after["queue"])
        self.assertNotEqual(prior["snapshot_sha256"], after["snapshot_sha256"])
        self.assertNotIn("effort", prior)
        empty, _ = make_capture()
        empty["pipeline"]["format"] = pipeline.WORK_CAPTURE
        missing = observe(empty, history)
        self.assertIsNone(missing["effort"]["measured_seconds"])
        self.assertEqual(missing["effort"]["missing_classification"], 1)
        result = after["effort"]
        self.assertEqual((result["measured_seconds"], result["observed_handoffs"]), (6, 1))
        self.assertEqual(result["missing_histories"], 2)
        categories = result["categories"]
        self.assertEqual(categories["A"]["share_of_measured_percent"], 100)
        self.assertEqual(categories["A"]["target_percent"], 30)
        for key in ("B", "D"):
            self.assertEqual(categories[key]["secondary_mentions"], 1)
            self.assertIsNone(categories[key]["measured_seconds"])

    def test_missing_and_unmeasured_are_distinct(self):
        data, history = make_capture()
        data["pipeline"]["timings"][0]["effort"] = [
            "Primary effort A", "Secondary effort none", "Active engineering seconds unknown"]
        result = observe(data, history)["effort"]
        self.assertIsNone(result["measured_seconds"])
        self.assertEqual(result["missing_classification"], 0)
        self.assertEqual(result["unknown_seconds_handoffs"], 1)
        self.assertEqual(result["categories"]["A"]["unknown_duration"], 1)
        self.assertIsNone(result["categories"]["A"]["share_of_measured_percent"])

    def test_weight_by_seconds_in_handoff_window(self):
        def row(at, primary, seconds):
            return dict(times=dict(author_handoff=at), effort=dict(primary=primary, secondary=[], seconds=seconds))
        records = {1: row(10, "A", 50), 2: row(12, "A", 20), 3: row(14, "B", 80),
                   4: row(16, "B", None), 5: row(17, "C", 100), 6: dict(times={})}
        result = timing.allocation(records, dict(A={}, B={}, C={}), 10, 16)
        self.assertEqual((result["measured_seconds"], result["observed_handoffs"]), (100, 3))
        self.assertEqual(result["categories"]["A"]["share_of_measured_percent"], 20)
        self.assertEqual(result["categories"]["B"]["share_of_measured_percent"], 80)
        self.assertEqual(result["unknown_seconds_handoffs"], 1)

    def test_invalid_claims_and_unbound_time(self):
        data, history = make_capture()
        item = data["pipeline"]["timings"][0]
        lines = ["Primary effort A", "Secondary effort none", "Active engineering seconds 5"]
        for malformed in (None, {}, [], lines[1:], [*lines, lines[1]], lines[::-1]):
            item["effort"] = malformed
            with self.assertRaises(ValueError):
                observe(data, history)
        for index, replacement in ((0, "Primary effort Z"), (1, "Secondary effort B,B"),
                                   (1, "Secondary effort A"), (1, "Secondary effort none,D"),
                                   (2, "Active engineering seconds 10"), (2, "Active engineering seconds 0"),
                                   (2, True)):
            item["effort"] = lines.copy()
            item["effort"][index] = replacement
            with self.assertRaises(ValueError):
                observe(data, history)
        with self.assertRaises(ValueError):
            timing.parse_effort(lines, {"author_handoff": 10})
