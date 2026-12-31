"""Fixed work, complete service-side job inventory and conservative timing."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_runner_capacity import CHECKOUT, entry, stamp  # noqa: E402
from tools import runner_trial as trial  # noqa: E402


def sample(parallel=(25, 27), serial=(2, 14)):
    base = entry(3, 0, [(1, 2, 12)])
    run = base["run"]
    run.update(event="workflow_dispatch", name="Standard runner trial", workflow_id=24,
               path=".github/workflows/runner-trial.yml", status="in_progress", conclusion=None)
    jobs = []
    for label, starts in (("Serial", serial), ("Parallel", parallel)):
        for shard, start in zip(("models", "policy"), starts, strict=True):
            job = deepcopy(base["jobs"]["jobs"][0])
            job_id = 100 + len(jobs)
            job.update(id=job_id, runner_id=500 + job_id, workflow_name=run["name"],
                       url=job["url"].rsplit("/", 1)[0] + f"/{job_id}", name=f"{label} ({shard})",
                       created_at=stamp(25 if job_id == 103 else 1), started_at=stamp(start),
                       completed_at=stamp(start + 10))
            names = ("Set up job", "Check main revision", CHECKOUT, f"Run {shard} tests",
                     "Post " + CHECKOUT, "Complete job")
            for step, name in zip(job["steps"], names, strict=True):
                step.update(name=name, started_at=stamp(start if step["number"] < 4 else start + 2),
                            completed_at=stamp(start if step["number"] < 4 else start + 9))
                if step["number"] > 4:
                    step["started_at"] = step["completed_at"]
            jobs.append(job)
    jobs.append(dict(jobs[0], id=105, url=jobs[0]["url"][:-3] + "105", name="Compare rounds",
                     started_at=stamp(50), steps=[], status="in_progress", conclusion=None, completed_at=None))
    return run, dict(total_count=5, jobs=jobs)


def compare(run, page):
    return trial.compare(run, page, 1003, f"{3:040x}")


class RunnerTrial(unittest.TestCase):
    def test_equal_work_and_distinct_wait_service_elapsed_and_overlap(self):
        run, page = sample()
        report = compare(run, page)
        page["jobs"].reverse()
        self.assertEqual(compare(run, page), report)
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["passes"], 2)
        self.assertEqual(sum(sum(row.values()) for row in report["workload"].values()), 86)
        serial, parallel = report["serial"], report["parallel"]
        self.assertEqual((serial["window_s"], serial["peak_jobs"], serial["test_overlap_s"]), (24, 1, 0))
        self.assertEqual((parallel["window_s"], parallel["peak_jobs"], parallel["test_overlap_s"]), (13, 2, 5))
        self.assertEqual((parallel["wait_job_s"], parallel["eligible_wait_job_s"]), (26, 3))
        self.assertEqual((serial["service_job_s"], parallel["service_job_s"]), (20, 20))
        self.assertEqual((report["parallel_minus_serial_s"], report["parallel_minus_serial_job_s"]), (-11, 0))

    def test_no_assumption_of_overlap_or_speedup(self):
        for second, peak in ((34, 2), (39, 1)):
            report = compare(*sample(parallel=(25, second)))
            self.assertEqual(report["parallel"]["peak_jobs"], peak)
            self.assertEqual(report["parallel"]["test_overlap_s"], 0)
        self.assertEqual(report["parallel_minus_serial_s"], 1)
        for data in (sample(serial=(2, 11)), sample(parallel=(23, 28))):
            with self.assertRaises(ValueError):
                compare(*data)

    def test_reject_foreign_or_stale_run_wrong_runner_or_step(self):
        run, page = sample()
        job, _, _, other, report = page["jobs"]
        changes = (
            (run, dict(path=".github/workflows/ci.yml", event="push", head_branch="feature", head_sha="0"*40,
                       run_attempt=2, id=1002, status="completed", conclusion="success", workflow_id=False)),
            (run["repository"], dict(private=True, id=2)),
            (page, dict(total_count=True, jobs=page["jobs"][:-1])),
            (job, dict(name=other["name"], id=True, status="queued", conclusion="cancelled", run_attempt=True,
                       run_id=1004, head_sha="b"*40, labels=["self-hosted"], runner_group_name="custom",
                       steps=job["steps"][:-1], created_at=stamp(-1))),
            (job["steps"][3], dict(conclusion="skipped", name="Run policy tests", completed_at=stamp(4))),
            (other, dict(runner_id=page["jobs"][2]["runner_id"], workflow_name="CI")),
            (report, dict(name="Other", conclusion="success", status="completed", started_at=stamp(30))),
        )
        for row, fields in changes:
            for field, value in fields.items():
                with self.subTest(field=field, value=value), patch.dict(row, {field: value}), self.assertRaises(ValueError):
                    compare(run, page)
        with patch.dict(other, dict(id=job["id"], url=job["url"])), self.assertRaises(ValueError):
            compare(run, page)
        for row, key in ((run, "conclusion"), (report, "completed_at"), (report, "conclusion")):
            with patch.dict(row), self.assertRaises(ValueError):
                del row[key]
                compare(run, page)
        page["jobs"].append(dict(job, name="Unexpected"))
        page["total_count"] += 1
        with self.assertRaises(ValueError):
            compare(run, page)

    def test_actual_report_command_uses_two_bounded_exports(self):
        run, page = sample()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "run.json").write_text(json.dumps(run), encoding="utf-8")
            (directory / "jobs.json").write_text(json.dumps(page), encoding="utf-8")
            args = ["report", str(run["id"]), run["head_sha"], tmp]
            proc = subprocess.run([sys.executable, "-I", "-B", trial.__file__, *args],
                                  cwd=tmp, capture_output=True, timeout=15, check=True)
            self.assertEqual(json.loads(proc.stdout), compare(run, page))
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
                self.assertEqual(trial.main(["report", "1003", "b"*40, tmp]), 2)
                (directory / "jobs.json").write_text('{"jobs":[],"jobs":[]}', encoding="utf-8")
                self.assertEqual(trial.main(args), 2)
                self.assertEqual(trial.main(["work", "../other"]), 2)
                self.assertEqual(out.getvalue(), "")

    def test_shards_disjoint_exact_and_no_partial_success(self):
        modules = set()
        for shard in trial.SHARDS.values():
            for module, count in shard.items():
                self.assertNotIn(module, modules)
                modules.add(module)
                suite = unittest.TestLoader().discover(str(trial.ROOT / "tests"), pattern=module + ".py")
                self.assertEqual(suite.countTestCases(), count)
        with patch.object(unittest.TextTestRunner, "run") as runner:
            result = runner.return_value
            result.wasSuccessful.return_value = True
            result.testsRun, result.skipped, result.expectedFailures = 82, [], []
            trial.work("models")
            for field, value in (("skipped", [1]), ("expectedFailures", [1]), ("testsRun", 41)):
                with patch.object(result, field, value), self.assertRaises(ValueError):
                    trial.work("models")
            result.wasSuccessful.return_value = False
            with self.assertRaises(ValueError):
                trial.work("models")

    def test_manual_read_only_fixed_workflow(self):
        text = (trial.ROOT / trial.PATH).read_text(encoding="utf-8")
        self.assertEqual(text.count("runs-on: ubuntu-24.04"), 3)
        self.assertEqual(text.count("timeout-minutes: 5"), 3)
        self.assertEqual(text.count("shard: [models, policy]"), 2)
        self.assertEqual(text.count('test "$main" = "$GITHUB_SHA"'), 2)
        self.assertEqual(text.count("if: *eligible"), 2)
        for required in ("workflow_dispatch:", "default: false", "inputs.confirm", "toJSON(github.event.repository.private) == 'false'",
                         "github.ref == 'refs/heads/main'", "github.repository_id == '1514908880'",
                         'test "$GITHUB_RUN_ATTEMPT" = 1', 'test "$WORKFLOW_SHA" = "$GITHUB_SHA"',
                         'test "$REVISION" = "$GITHUB_SHA"', "persist-credentials: false", CHECKOUT.removeprefix("Run "),
                         "max-parallel: 1", "max-parallel: 2", "needs: serial", "needs: [serial, parallel]",
                         "steps: *work", "timeout -k 5s 120s env -i", "actions: read", "contents: read"):
            self.assertIn(required, text)
        for forbidden in ("pull_request", "push:", "sudo", ": write", "self-hosted", "make check"):
            self.assertNotIn(forbidden, text)
