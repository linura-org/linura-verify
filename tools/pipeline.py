"""Optional measurements over the same validated throughput snapshot. No integration authority."""

from collections import Counter, defaultdict
from hashlib import sha256
import re

from tools import benchmark, repository, runner_capacity, throughput
from tools.identifiers import HISTORICAL_EFFORT
from tools.pipeline_timing import allocation, measure, stats, supply
from tools.repository import require
from tools.throughput import DAY, TARGETS, oid, positive, stamp, utc

CAPTURE = "linura-verify.pipeline-capture/v1"
REPORT = "linura-verify.pipeline/v1"
WORK_CAPTURE = "linura-verify.pipeline-capture/v2"
WORK_REPORT = "linura-verify.pipeline/v2"
PROGRESS_CAPTURE = "linura-verify.pipeline-capture/v3"
PROGRESS_REPORT = "linura-verify.pipeline/v3"
FIELDS = ("timings", "runners", "profiles", "forecasts")
ACTIVE = ("implementation", "internal_review", "repair", "conflict_resolution", "synchronization",
          "head", "merge_job", "revision", "final_review", "merge")
WAITS = ("author_to_reviewer", "reviewer_to_merger", "fifo_before_eligible", "eligible_to_reservation",
         "repair_wait", "dispatch", "runner_queue", "preceding_main_only", "after_last_gate", "forecast_wait",
         "next_draft_absent", "next_draft_in_preparation")
CYCLE = ("start_to_creation", "open_to_merge", "open_to_main", "merge_interval", "guarded_interval",
         "landing_to_next_ci", "landing_to_job_start", "post_merge", "pr_ci", "run_overlap",
         "job_overlap", "review_run_overlap", "review_job_overlap", "forecast",
         "author_handoff_interval", "review_handoff_interval")


def ratio(count, total):
    return dict(count=count, total=total, percent=round(100 * count / total, 2) if total else None)


def rolling(rows, start, end):
    """Count complete (t - day, t] windows at every integer second, without future credit."""
    changes = Counter({start + DAY: 0, end: 0})
    for row in rows:
        if not row["guarded"]:
            continue
        begin = max(start + DAY, stamp(row["main_updated_at"]))
        expire = stamp(row["merged_at"]) + DAY
        if begin <= end and begin < expire:
            changes[begin] += 1
            if expire <= end:
                changes[expire] -= 1
    count, best, worst, at = 0, -1, len(rows), None
    for moment, delta in sorted(changes.items()):
        count += delta
        if count > best:
            best, at = count, moment
        worst = min(worst, count)
    return dict(first_end=utc(start + DAY), latest_end=utc(end), latest=count, best=best,
                first_best_end=utc(at), worst=worst, observed_full_days=(end - start) // DAY)


def attempts(runs, start, end):
    groups, outcomes = defaultdict(list), Counter()
    retries, extra = 0, 0
    for run in runs:
        if not start < stamp(run["created_at"]) <= end:
            continue
        if stamp(run["updated_at"]) > end or run["conclusion"] is None:
            outcomes["unfinished"] += 1
            continue
        groups[run["event"], run["head_branch"], run["head_sha"]].append(run)
        outcomes[run["conclusion"]] += 1
        retries += run["run_attempt"] > 1
        extra += run["run_attempt"] - 1
    # A later green attempt on a different commit cannot recover this run.
    # A rerun overwrites its previous outcome, so don't invent its failures.
    failed = recovered = 0
    for group in groups.values():
        successes = [stamp(r["created_at"]) for r in group if r["conclusion"] == "success"]
        last = max(successes, default=-1)
        for run in group:
            if run["conclusion"] in ("failure", "timed_out", "startup_failure"):
                failed += 1
                recovered += last > stamp(run["updated_at"])
    total = sum(outcomes.values())
    return dict(outcomes=dict(outcomes), failed=ratio(failed, total), retried=ratio(retries, total),
                known_extra_attempts=extra, recovered_same_revision=ratio(recovered, failed))


def runners(entries, index, samples, start, end):
    """Reuse the standard-runner validator, then join each observation to the CI inventory."""
    selected, jobs, numbers = {}, {}, set()
    for entry in entries:
        item = runner_capacity.check_run(entry)
        run = entry["run"]
        prior = index.get(item["id"])
        require(prior and item["id"] not in selected and item["number"] not in numbers
                and all(run[key] == prior.get(key) for key in ("run_attempt", "event", "head_sha", "head_branch",
                                                               "created_at", "updated_at", "run_started_at",
                                                               "status", "conclusion"))
                and start < stamp(run["updated_at"]) <= end, "different CI observation")
        selected[item["id"]] = item
        numbers.add(item["number"])
        for job in item["jobs"]:
            require(job["id"] not in jobs, "duplicate job")
            jobs[job["id"]] = job
            samples["dispatch"].append(job["dispatch_s"])
            samples["runner_queue"].append(job["wait_s"])
            key = "merge_job" if job["role"] == "merge" else job["role"]
            samples[key].append(job["service_s"])
    observed = None
    if jobs:
        first = min(item["origin"] for item in selected.values())
        observed = runner_capacity.occupancy(first, list(jobs.values()))
        observed["busy_percent"] = ratio(observed["busy_s"], observed["window_s"])["percent"]
    return selected, jobs, observed


def profiles(entries, jobs):
    seen, counts, measurements = set(), Counter(), defaultdict(list)
    counters = ("cold_ms", "integration_ms", "pressure_waits")
    cold = ("cold_pressure_waits", "io_backoffs", "overlap_ns")
    for row in entries:
        require(set(row) - {"cold_schedule"} == {"job", "objects", "fallback", "comparison", *counters}
                and positive(row["job"]) and row["job"] in jobs and row["job"] not in seen,
                "unknown or duplicate workload profile")
        require(row["objects"] in ("compiled", "restored", None) and
                (row["fallback"] is None or type(row["fallback"]) is bool)
                and (row["fallback"] is not True or row["objects"] == "compiled"), "invalid object counters")
        comparison = row["comparison"]
        require(comparison is None or
                (comparison == "warm" and row["objects"] == "restored") or
                (comparison in ("fresh", "unreviewed") and row["objects"] == "compiled"),
                "comparison conflicts with preparation")
        if comparison is not None:
            counts[comparison] += 1
        seen.add(row["job"])
        counts[row["objects"]] += 1
        if row["fallback"] is not None:
            counts["known"] += 1
            counts["fallback"] += row["fallback"]
        for key in counters:
            value = row[key]
            if value is not None:
                require(type(value) is int and 0 <= value < 2**53, "invalid profile duration")
                if key.endswith("_ms"):
                    require(0 < value <= jobs[row["job"]]["service_s"] * 1000, "phase exceeds job")
                measurements[key].append(value)
        require((row["cold_ms"] or 0) + (row["integration_ms"] or 0) <= jobs[row["job"]]["service_s"] * 1000,
                "sequential phase totals exceed job")
        if "cold_schedule" in row:
            schedule = row["cold_schedule"]
            require(type(schedule) is dict and set(schedule) == {"pressure_waits", "io_backoffs", "overlap_ns"}
                    and all(type(value) is int and 0 <= value < 2**53 for value in schedule.values())
                    and schedule["io_backoffs"] <= schedule["pressure_waits"]
                    and row["cold_ms"] and schedule["overlap_ns"] <= (row["cold_ms"] + 1) * 1_000_000,
                    "invalid cold schedule")
            for key, value in schedule.items():
                measurements["cold_pressure_waits" if key == "pressure_waits" else key].append(value)
    return dict(profiled_jobs=len(entries), missing=len(jobs) - len(entries),
                object_reuse=ratio(counts["restored"], counts["compiled"] + counts["restored"]),
                fallback=ratio(counts["fallback"], counts["known"]),
                comparisons={key: counts[key] for key in ("fresh", "warm", "unreviewed")},
                comparison_fallback=ratio(counts["unreviewed"], counts["unreviewed"] + counts["fresh"]),
                **{key: stats(measurements[key]) for key in counters + cold})


def forecasts(entries, landings, samples, start, end):
    bases = {row["sha"]: i for i, row in enumerate(landings)}
    seen, counts = set(), Counter()
    for row in entries:
        require(set(row) == {"id", "attempt", "base", "started_at", "updated_at", "conclusion", "result", "pair"}
                and oid(row["base"]) and positive(row["id"]) and positive(row["attempt"]) and row["base"] in bases
                and row["id"] not in seen, "invalid forecast run")
        seen.add(row["id"])
        launched, finished = stamp(row["started_at"]), stamp(row["updated_at"])
        outcome, result, pair = row["conclusion"], row["result"], row["pair"]
        require(start < launched <= finished <= end and landings[bases[row["base"]]]["merged"] <= launched
                and outcome in throughput.CONCLUSIONS
                and (result in ("published", "discarded", "blocked", "no_pair", "unknown")
                     if outcome == "success" else result is None), "invalid forecast outcome")
        samples["forecast"].append(finished - launched)
        counts[result or outcome] += 1
        if result != "published":
            require(pair is None, "unpublished forecast payload")
            continue
        require(type(pair) is dict and set(pair) == {"prediction", "heads"} and
                type(pair["prediction"]) is str and re.fullmatch("[0-9a-f]{64}", pair["prediction"])
                and type(pair["heads"]) is list and len(pair["heads"]) == 2, "invalid published pair")
        heads = pair["heads"]
        require(all(type(item) is list and len(item) == 2 and positive(item[0]) and oid(item[1]) for item in heads)
                and heads[0][0] < heads[1][0] and heads[0][1] != heads[1][1], "unordered forecast pins")
        first = bases[row["base"]] + 1
        later = landings[first:first+2]
        if later and finished >= later[0]["merged"]:
            counts["too_late"] += 1
        elif heads[:len(later)] != [[item["pr"], item["head"]] for item in later]:
            counts["different_pair"] += 1
        elif len(later) < 2:
            counts["unresolved"] += 1
        else:
            counts["useful_exact_pair"] += 1
    return dict(runs=len(seen), outcomes=dict(counts))


def job_overlap(left, right, after):
    """Actual concurrent service, counting simultaneous head/merge processing only once."""
    total = 0
    for job in sorted(after["jobs"], key=lambda item: item["started_at"]):
        start, end = max(left, stamp(job["started_at"])), min(right, stamp(job["completed_at"]))
        if end > start:
            total += end - start
            left = end
    return total


def cycles(rows, previous, runs, selected, timed, samples):
    critical, last = Counter(), None
    for row in rows:
        number, landed = row["number"], stamp(row["merged_at"])
        prior = previous[number]
        samples["open_to_merge"].append(landed - stamp(row["opened_at"]))
        if last:
            samples["merge_interval"].append(landed - prior)
            if last["guarded"] and row["guarded"]:
                samples["guarded_interval"].append(landed - prior)
        last = row
        if row["main"] == "success":
            samples["post_merge"].append(stamp(row["main_updated_at"]) - landed)
        if row["run_confirmed"]:
            samples["open_to_main"].append(stamp(row["main_updated_at"]) - stamp(row["opened_at"]))
        if row["pr"] != "success" or not row["base_matches"] or not row["after_parent"]:
            continue
        created, updated = stamp(row["pr_created_at"]), stamp(row["pr_updated_at"])
        samples["landing_to_next_ci"].append(created - prior)
        samples["pr_ci"].append(updated - created)
        head = selected.get(row["pr_run"])
        if head:
            samples["landing_to_job_start"].append(created + head["first_start_s"] - prior)
        times = timed.get(number, {}).get("times", {})
        review = times.get("final_review_complete")
        if review is not None:
            request = times["final_review_start"]
            samples["review_run_overlap"].append(max(0, min(review, updated) - max(request, created)))
            if head:
                samples["review_job_overlap"].append(job_overlap(request, review, head))
        if row["preceding_main"] != "success":
            continue
        before = runs[row["preceding_run"]]
        finished = stamp(before["updated_at"])
        samples["run_overlap"].append(max(0, min(finished, updated) - max(created, stamp(before["created_at"]))))
        if head and before["id"] in selected:
            main, = selected[before["id"]]["jobs"]
            samples["job_overlap"].append(job_overlap(stamp(main["started_at"]), stamp(main["completed_at"]), head))
        if review is None:
            critical["missing_review_timing"] += 1
            continue
        barriers = dict(preceding_main=finished, pr_ci=updated, final_review=review)
        latest = max(barriers.values())
        dispatch = times["merge_start"]
        require(latest <= dispatch, "merge request before final observations")
        slowest = [name for name, when in barriers.items() if when == latest]
        critical[slowest[0] if len(slowest) == 1 else "tie"] += 1
        samples["preceding_main_only"].append(max(0, finished - max(updated, review)))
        samples["after_last_gate"].append(dispatch - latest)
    return dict(critical)


def summarize(data, tip, start, end, landings, pushes, by_ref, windows):
    capture = data["pipeline"]
    progress = type(capture) is dict and capture.get("format") == PROGRESS_CAPTURE
    fields = (*FIELDS, "engineering", "obligations") if progress else FIELDS
    require(type(capture) is dict and set(capture) == {"format", "main", "end", *fields}
            and capture["format"] in (CAPTURE, WORK_CAPTURE, PROGRESS_CAPTURE)
            and capture["main"] == tip and capture["end"] == utc(end),
            "different pipeline snapshot")
    for field in fields:
        require(type(capture[field]) is list and len(capture[field]) <= throughput.MAX_ROWS
                and all(type(row) is dict for row in capture[field]), "invalid pipeline inventory")
    rows = throughput.window(end, landings, pushes, by_ref, span=end-start)["rows"]
    previous = {b["pr"]: a["merged"] for a, b in zip(landings, landings[1:])}
    runs = {run["id"]: run for run in data["runs"]}
    samples = defaultdict(list)
    work_ids = progress or capture["format"] == WORK_CAPTURE
    timed, queue = measure(capture["timings"], data["pulls"], start, end, samples, previous,
                           parents={item["pr"]: item["parent"] for item in landings}, work_ids=work_ids)
    selected, jobs, occupancy = runners(capture["runners"], runs, samples, start, end)
    advisory = forecasts(capture["forecasts"], landings, samples, start, end)
    require(not any(row["id"] in runs for row in capture["forecasts"]), "CI run reported as forecast")
    critical = cycles(rows, previous, runs, selected, timed, samples)
    latency = {key: stats(samples[key]) for key in ACTIVE + WAITS + CYCLE}
    ranked = sorted((key for key in ACTIVE + WAITS if latency[key]["count"]),
                    key=lambda key: (-latency[key]["median"], key))
    # This is an upper bound on idle time. Unobserved review, dependency
    # and platform constraints may account for the entire interval.
    idle = ("author_to_reviewer", "eligible_to_reservation", "repair_wait", "after_last_gate")
    delays = dict(candidate_idle_s={key: sum(samples[key]) if samples[key] else None for key in idle},
                  forecast_wait_s=sum(samples["forecast_wait"]) if samples["forecast_wait"] else None,
                  replenishment_s={key: sum(samples[key]) if samples[key] else None
                                   for key in ("next_draft_absent", "next_draft_in_preparation")},
                  necessary_wait_s={key: sum(samples[key]) if samples[key] else None
                                    for key in ("fifo_before_eligible", "preceding_main_only")},
                  external_queue_s=sum(samples["runner_queue"]) if jobs else None)
    # A pre-allocation v1 export must reproduce the old report byte for byte.
    extra = {}
    if work_ids or any("effort" in item for item in timed.values()):
        plan = repository.delivery_plan((repository.ROOT / "ROADMAP.md").read_text(encoding="utf-8"))
        if not work_ids:
            plan = {old: plan[current] for old, current in HISTORICAL_EFFORT.items()}
        effort = allocation(timed, plan, start, end)
        effort["missing_histories"] = queue["missing"]
        effort["left_truncated_histories"] = queue["left_truncated"]
        extra["effort"] = effort
    version = WORK_REPORT if work_ids else REPORT
    if progress:
        from tools import engineering

        version = PROGRESS_REPORT
        extra["engineering"] = engineering.summarize(capture, rows, selected, timed, start, end)
    return dict(format=version, diagnostic_only=True,
                repository=throughput.REPO, main=tip, **extra,
                snapshot_sha256=sha256(benchmark.comparable(data).encode()).hexdigest(), waiting=delays,
                concurrent_service=ratio(sum(value > 0 for value in samples["job_overlap"]),
                                         len(samples["job_overlap"])),
                start_exclusive=utc(start), end_inclusive=utc(end), seconds=latency,
                rolling_guarded=rolling(rows, start, end),
                complete_days=[{key: w[key] for key in ("end_inclusive", "landings", "run_confirmed", "guarded")}
                               for w in windows],
                required_mean_interval_s={str(goal): DAY / goal for goal in (*TARGETS, 250)},
                ci_targets=[dict(minutes=minutes, **{
                    key: ratio(sum(value < minutes * 60 for value in samples[key]), len(samples[key]))
                    for key in ("pr_ci", "post_merge")}) for minutes in (8, 6, 5)],
                observed_critical_gate=critical, largest_median_stages=ranked[:5], queue=queue,
                supply=supply(samples), runner_observation=occupancy, forecasts=advisory,
                workload=profiles(capture["profiles"], jobs), ci_attempts=attempts(data["runs"], start, end))
