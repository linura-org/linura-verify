"""Run the trusted workflow boundary with local API responses and a real predictor."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from textwrap import dedent
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import forecast_freshness as freshness  # noqa: E402

MAIN = "c" * 40
MOVED = "d" * 40
FORK = [8, "fork/project", "change", "a" * 40, "main"]
LATER = [9, "repo/project", "next", "b" * 40, "main"]
ROWS = [FORK, LATER]


class CaptureTests(unittest.TestCase):
    def test_paginated_capture_retains_fifo_order_and_distinguishes_empty(self):
        rows = [[n, *LATER[1:]] for n in range(1, 102)]
        result = freshness.canonical([rows[:100][::-1], rows[100:]])
        self.assertEqual(json.loads(result), rows)
        self.assertEqual(freshness.canonical([[]]), b"[]\n")
        for pages in ([], None, [None], [rows], [rows[:2], rows[2:]],
                      [rows[:100], rows[:1]], [[FORK, FORK]]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                freshness.canonical(pages)

    def test_invalid_identity_is_never_an_ordinary_queue_change(self):
        for slot, bad in ((0, True), (0, 0), (1, None), (1, "fork"), (2, ""), (2, "f\ng"),
                          (3, MOVED[:10]), (3, "0" * 40), (3, None), (4, 3)):
            row = FORK.copy()
            row[slot] = bad
            with self.subTest(slot=slot, bad=bad), self.assertRaises(ValueError):
                freshness.canonical([[row]])

    def test_only_a_prepared_forecast_can_run_the_build_and_publish(self):
        workflow = (ROOT / ".github/workflows/forecast.yml").read_text()
        prepare, run = workflow.split("run: bash tools/forecast_snapshot.sh prepare")
        build, publish = run.split("      - name: Publish both forecasts")
        publish = publish.split("  pr-probe:")[0]
        self.assertIn("id: prepare", prepare)
        self.assertIn("steps.prepare.outputs.pin != ''", build)
        self.assertIn("PIN: ${{ steps.prepare.outputs.pin }}", build)
        self.assertIn("if: steps.prepare.outputs.pin != ''", publish)
        self.assertIn("PIN: ${{ steps.prepare.outputs.pin }}", publish)
        self.assertIn("REPORT_PIN: ${{ steps.prepare.outputs.report_pin }}", publish)
        self.assertIn("BUILD_PIN: ${{ steps.combined.outputs.build_pin }}", publish)
        self.assertIn("id: combined", build)
        self.assertIn("run: bash tools/forecast_snapshot.sh publish", publish)
        self.assertIn('> "$RUNNER_TEMP/build"', build)
        for escape in ("GH_TOKEN", "continue-on-error", "always()", "|| true"):
            self.assertNotIn(escape, build)
        self.assertNotIn("continue-on-error", workflow)


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "Linux workflow tools")
class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.output = self.work / "outputs"
        self.env = dict(PATH=f"{self.work}:/usr/bin:/bin", RUNNER_TEMP=temp.name,
                        GITHUB_REPOSITORY="repo/project", GITHUB_OUTPUT=str(self.output), EXPECTED=MAIN)
        self.stub("git", 'echo "$EXPECTED"')
        # Simulate the CLI *after* per-page projection. An API may exit
        # nonzero even after a syntactically complete response was written.
        self.stub("gh", r"""
        phase=before
        if test -f "$RUNNER_TEMP/report"; then phase=after; fi
        if test -f "$RUNNER_TEMP/build"; then phase=final; fi
        case "$2" in
          */commits/main) cat "$RUNNER_TEMP/$phase-base"; kind=base ;;
          */pulls\?*) cat "$RUNNER_TEMP/$phase-rows"; kind=rows ;;
          *) exit 88 ;;
        esac
        if test "$FAIL" = "$phase-$kind"; then exit 75; fi
        """)
        for phase in ("before", "after", "final"):
            self.live(phase)

    def stub(self, name, body):
        script = self.work / name
        script.write_text("#!/bin/bash\nset -e\n" + body + "\n")
        script.chmod(0o700)

    def live(self, phase, rows=ROWS, main=MAIN):
        (self.work / (phase + "-base")).write_text(main + "\n")
        (self.work / (phase + "-rows")).write_text(json.dumps(rows))

    def invoke(self, phase, **env):
        return subprocess.run(["bash", "tools/forecast_snapshot.sh", phase], timeout=10,
                              env={**self.env, **env}, cwd=ROOT, capture_output=True, text=True)

    def build(self):
        self.live("after", ROWS[::-1])
        result = self.invoke("prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        record, digest = self.output.read_text().splitlines()
        self.assertRegex(record, "^pin=[a-f0-9]{64}$")
        self.assertEqual(digest, "report_pin=" + sha256((self.work / "report").read_bytes()).hexdigest())
        self.env["PIN"] = record[4:]
        self.env["REPORT_PIN"] = digest.split("=")[1]
        (self.work / "build").write_text('{"advisory_only":true,"status":"blocked"}\n')
        self.env["BUILD_PIN"] = sha256((self.work / "build").read_bytes()).hexdigest()

    def discarded(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["::notice::FIFO forecast discarded. Main or the open queue changed. No report published."])

    def failed(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_real_empty_projection_prediction_and_build(self):
        self.stub("gh", r"""
        case "$2" in
          */commits/main) jq -r "$4" <<< "{\"sha\":\"$EXPECTED\"}" ;;
          */pulls\?*) jq -c "$5" <<< '[]' ;;
          *) exit 88 ;;
        esac
        """)
        result = self.invoke("prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        workflow = (ROOT / ".github/workflows/forecast.yml").read_text()
        # This is the actual token-free workflow build command on an empty
        # input. No provisioning or repository installation is permitted.
        script = workflow.split("        run: |\n", 1)[1].split("      - name: Publish")[0]
        self.assertEqual((self.work / "before").read_bytes(), b"[]\n")
        self.env["PIN"] = dict(line.split("=") for line in self.output.read_text().splitlines())["pin"]
        bad = subprocess.run(["bash", "-c", dedent(script)], timeout=15, cwd=ROOT,
                             env=dict(self.env, PIN="f" * 64), capture_output=True, text=True)
        self.failed(bad)
        self.assertFalse((self.work / "build").exists())
        result = subprocess.run(["bash", "-c", dedent(script)], timeout=15, cwd=ROOT, env=self.env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        pins = dict(line.split("=") for line in self.output.read_text().splitlines())
        self.assertEqual(set(pins), {"pin", "report_pin", "build_pin"})
        result = self.invoke("publish", **{k.upper(): v for k, v in pins.items()})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()],
                         [dict(advisory_only=True, status=status) for status in ("empty", "no_pair")])

    def test_unchanged_publishes_both_including_real_conflict_warning(self):
        self.build()
        result = self.invoke("publish")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unsupported_queue", result.stdout)
        self.assertIn("::warning::FIFO prediction blocked", result.stdout)
        self.assertEqual(result.stdout, "".join((self.work / item).read_text() for item in ("report", "build")))

    def test_stale_start_or_prediction_withholds_build_pin_and_both_reports(self):
        self.live("before", main=MOVED)
        self.discarded(self.invoke("prepare"))
        self.assertFalse((self.work / "report").exists())
        self.live("before")
        self.live("after", [FORK])
        self.discarded(self.invoke("prepare"))
        self.assertFalse(self.output.exists())

    def test_changed_main_or_any_queue_field_suppresses_both_reports(self):
        self.build()
        changes = [[], [LATER], [*ROWS, [10, *LATER[1:]]]]
        for slot, value in enumerate((12, "other/project", "revised", MOVED, "release")):
            changed = LATER.copy()
            changed[slot] = value
            changes.append([FORK, changed])
        for rows in changes:
            self.live("final", rows)
            self.discarded(self.invoke("publish"))
        self.live("final", main=MOVED)
        self.discarded(self.invoke("publish"))

    def test_valid_but_failed_api_calls_do_not_count_as_drift(self):
        for key in ("before-rows", "before-base", "after-rows", "after-base"):
            (self.work / "report").unlink(missing_ok=True)
            self.failed(self.invoke("prepare", FAIL=key))
            self.assertFalse(self.output.exists())
        (self.work / "report").unlink(missing_ok=True)
        self.build()
        self.live("final", [], MOVED)
        for key in ("final-rows", "final-base"):
            self.failed(self.invoke("publish", FAIL=key))

    def test_broken_read_or_pin_fails_even_if_the_queue_moved(self):
        self.build()
        for data in ("", "{}", "bad json", "[[false]]"):
            self.live("final", main=MOVED)
            (self.work / "final-rows").write_text(data)
            self.failed(self.invoke("publish"))
        self.live("final", [], "not-a-commit")
        self.failed(self.invoke("publish"))
        self.live("final", [], MOVED)
        self.failed(self.invoke("publish", PIN="f" * 64))
        (self.work / "before").write_text("[]\n")
        self.failed(self.invoke("publish"))

    def test_failed_local_ref_lookup_is_not_drift(self):
        self.build()
        self.live("final", [])
        self.stub("git", 'echo "$EXPECTED"; exit 1')
        self.failed(self.invoke("publish"))

    def test_missing_checkout_ref_cannot_be_hidden_by_later_drift(self):
        self.live("before", [LATER])
        self.live("after", [], MOVED)
        self.failed(self.invoke("prepare"))
        self.assertFalse(self.output.exists())

    def test_missing_build_report_cannot_be_hidden_by_staleness(self):
        self.build()
        self.live("final", [], MOVED)
        (self.work / "build").write_bytes(b"")
        self.failed(self.invoke("publish"))

    def test_replaced_reports_fail_before_publish_or_discard(self):
        self.build()
        for name in ("report", "build"):
            path = self.work / name
            original = path.read_bytes()
            path.write_bytes(b'{"advisory_only":true,"status":"empty"}\n')
            for main in (MAIN, MOVED):
                with self.subTest(name=name, main=main):
                    self.live("final", main=main)
                    self.failed(self.invoke("publish"))
            path.write_bytes(original)
