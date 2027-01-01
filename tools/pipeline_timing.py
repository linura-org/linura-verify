"""Replay descriptive PR timings. This never reads or advances queue markers."""

from collections import Counter, defaultdict
from math import ceil
import re

from tools.identifiers import EFFORT, HISTORICAL_EFFORT
from tools.repository import require
from tools.throughput import distribution, oid, positive, stamp

# Events describe ownership of a measured interval only. There is no actor
# identity, permission, approval or verification result in a timing line.
NEXT = {
    None: ("implementation_start",),
    "implementation_start": ("author_handoff",),
    "author_handoff": ("review_start",),
    "review_start": ("review_handoff",),
    "review_handoff": ("fifo_reserved",),
    "fifo_reserved": ("sync_start", "final_review_start", "repair_requested", "forecast_wait_start"),
    "forecast_wait_start": ("forecast_wait_end",),
    "forecast_wait_end": ("sync_start", "final_review_start", "repair_requested"),
    "sync_start": ("sync_complete", "repair_requested"),
    "sync_complete": ("final_review_start", "repair_requested"),
    "repair_requested": ("repair_start",),
    "repair_start": ("repair_handoff", "conflict_start"),
    "conflict_start": ("conflict_resolved",),
    "conflict_resolved": ("repair_handoff",),
    "repair_handoff": ("fifo_reserved", "sync_start", "final_review_start", "repair_requested"),
    "final_review_start": ("final_review_complete", "repair_requested"),
    "final_review_complete": ("merge_start", "repair_requested"),
    "merge_start": (),
}
DURATIONS = {
    "author_handoff": ("implementation_start", "implementation"),
    "review_start": ("author_handoff", "author_to_reviewer"),
    "review_handoff": ("review_start", "internal_review"),
    "forecast_wait_end": ("forecast_wait_start", "forecast_wait"),
    "repair_start": ("repair_requested", "repair_wait"),
    "repair_handoff": ("repair_start", "repair"),
    "conflict_resolved": ("conflict_start", "conflict_resolution"),
    "sync_complete": ("sync_start", "synchronization"),
    "final_review_complete": ("final_review_start", "final_review"),
}
CHANGE = {"author_handoff", "review_handoff", "sync_complete", "conflict_resolved", "repair_handoff"}
READY = {"review_handoff", "repair_handoff"}


def stats(values):
    count = len(values)
    return dict(distribution(values), p90=sorted(values)[(90 * count - 1) // 100] if count >= 10 else None)


def sections(groups):
    """Reassemble old body sections without changing order within a section."""
    require(type(groups) is list and 1 <= len(groups) <= 256, "invalid timing sections")
    unique, total = {}, 0
    for lines in groups:
        require(type(lines) is list and 1 <= len(lines) <= 256 - total, "invalid timing section")
        previous = None
        seen = set()
        for line in lines:
            require(type(line) is str and 22 <= len(line) <= 160 and line not in seen, "invalid repeated event")
            seen.add(line)
            when = stamp(line[2:22])
            require(previous is None or when >= previous, "unordered timing section")
            previous = when
            unique[line] = when
            total += 1
    # Stable ties retain the original section and line order. Never guess
    # at a different order to repair an impossible transition.
    return sorted(unique, key=unique.get), total - len(unique)


def replay(pull, lines, cutoff, *, left_truncated=False, legacy=False):
    """Validate a prefix from the first implementation. Never interpolate a missing endpoint."""
    opened = stamp(pull.get("created_at"))
    end = stamp(pull["merged_at"]) if pull["merged_at"] else cutoff
    require(opened <= end <= cutoff and type(lines) is list and 1 <= len(lines) <= 256, "invalid timing scope")
    previous, moment, pin = None, None, None
    clock, spans = {}, defaultdict(list)
    ready, arrivals, intervals = [], [], []
    superseded = 0
    for line in lines:
        require(type(line) is str and len(line) <= 160, "invalid timing line")
        match = re.fullmatch(r"- (\S+) ([a-z_]+) ([0-9a-f]{40}) ([0-9a-f]{40})", line)
        require(match, "malformed timing line")
        text, stage, head, base = match.groups()
        when = stamp(text)
        allowed = NEXT[previous]
        if previous is None and left_truncated:
            allowed = ("review_start", "review_handoff", "fifo_reserved")
        # Older body writers sometimes appended the replacement synchronization
        # alone in a separate section. Count the old reviewed work, but never
        # attribute its review, reservation or sync start to the new revision.
        replacement = (legacy and previous in ("final_review_start", "final_review_complete")
                       and stage == "sync_complete" and head != pin[0])
        if replacement:
            allowed = (stage,)
            superseded += 1
            for key in ("sync_start", "final_review_start", "final_review_complete"):
                clock.pop(key, None)
            arrivals.clear()
        require(stage in allowed and oid(head) and oid(base) and head != base,
                "unknown, missing or repeated transition")
        if previous is None:
            if left_truncated:
                require(opened <= when <= end, "invalid initial observation")
            else:
                require(when <= opened, "implementation after draft")
                spans["start_to_creation"].append(opened - when)
        else:
            require(max(opened, moment) <= when <= end, "unordered stage times")
            require(head == pin[0] or stage in CHANGE, "stale timing pin")
            require(base == pin[1] or (stage == "fifo_reserved" and previous == "review_handoff") or replacement,
                    "base changed outside reservation")
        if stage in DURATIONS:
            origin, key = DURATIONS[stage]
            if origin in clock:
                spans[key].append(when - clock[origin])
        if stage in READY:
            ready.append(when)
        if previous in READY:
            intervals.append((moment, when))
            spans["reviewer_to_merger"].append(when - moment)
        if stage == "fifo_reserved":
            arrivals.append(when)
        if stage == "repair_requested":
            clock.pop("final_review_complete", None)
        clock[stage] = when
        previous, moment, pin = stage, when, (head, base)
    if previous in READY:
        intervals.append((moment, end + 1))
    require(pin[0] == pull.get("head"), "stale timing revision")
    # Open PR base metadata can advance independently of the branch. Once
    # integration completes, changes to either final pin invalidate timing.
    if "fifo_reserved" in clock:
        require(pin[1] == pull.get("base"), "stale integrated base")
    if pull["merged_at"]:
        require(previous == "merge_start", "truncated landed timing record")
        spans["merge"].append(end - moment)
    return dict(times=clock, spans=spans, ready=ready, arrivals=arrivals, intervals=intervals,
                last=previous, superseded=superseded)


def measure(exports, pulls, start, end, samples, previous, *, parents=None, work_ids=False):
    """A missing history is unknown. A duplicate cannot be a second observation."""
    by_number, active = {}, []
    for row in pulls:
        opened = stamp(row.get("created_at"))
        if row["merged_at"]:
            closed = stamp(row["merged_at"])
        elif row.get("state") == "open":
            closed = end + 1
        else:
            require(row.get("state") == "closed", "unknown PR state")
            closed = stamp(row.get("closed_at"))
        require(opened <= closed, "invalid open interval")
        if opened <= end and closed > start:
            by_number[row["number"]] = row
            active.append((max(start, opened), min(closed, end)))
    empty, last = 0, start
    for opened, closed in sorted(active):
        empty += max(0, opened - last)
        last = max(closed, last)
    empty += end - last
    timed, arrivals, intervals = {}, defaultdict(list), []
    truncated = duplicates = superseded = 0
    for entry in exports:
        number = entry.get("number")
        partial = entry.get("left_truncated", False)
        legacy = "sections" in entry
        field = "sections" if legacy else "events"
        require(type(partial) is bool and set(entry) - {"left_truncated", "effort"} == {"number", field}
                and positive(number) and number in by_number and number not in timed,
                "unmatched or repeated timing inventory")
        row = by_number[number]
        require(row["merged_at"] or row["state"] == "open", "closed without landing")
        lines, repeated = sections(entry[field]) if legacy else (entry[field], 0)
        result = replay(row, lines, end, left_truncated=partial, legacy=legacy)
        if parents is not None and number in parents:
            require(row["base"] == parents[number], "timing base differs from landed parent")
        if "effort" in entry:
            result["effort"] = parse_effort(entry["effort"], result["times"], work_ids=work_ids)
        duplicates += repeated
        superseded += result["superseded"]
        truncated += partial
        timed[number] = result
        for key, values in result["spans"].items():
            samples[key].extend(values)
        for key in ("author_handoff", "review_handoff"):
            if key in result["times"] and start < result["times"][key] <= end:
                arrivals[key].append(result["times"][key])
        if result["arrivals"] and number in previous:
            require(previous[number] <= result["arrivals"][0], "early FIFO reservation")
        if result["arrivals"] and result["ready"] and number in previous and result["ready"][0] <= result["arrivals"][0]:
            eligible = max(result["ready"][0], previous[number])
            require(eligible <= result["arrivals"][0], "early FIFO reservation")
            opening = stamp(row["created_at"])
            samples["next_draft_absent"].append(max(0, opening - previous[number]))
            samples["next_draft_in_preparation"].append(max(0, eligible - max(opening, previous[number])))
            samples["fifo_before_eligible"].append(eligible - result["ready"][0])
            samples["eligible_to_reservation"].append(result["arrivals"][0] - eligible)
        intervals.extend(result["intervals"])
    for key in ("author_handoff", "review_handoff"):
        times = sorted(arrivals[key])
        samples[key + "_interval"].extend(b - a for a, b in zip(times, times[1:]))
    # Half-open intervals with simultaneous acquisition/release coalesced.
    points = Counter({start: 0, end: 0})
    for left, right in intervals:
        if right > start and left <= end:
            points[max(start, left)] += 1
            if right <= end:
                points[right] -= 1
    depth, last, histogram = 0, start, Counter()
    for instant, delta in sorted(points.items()):
        if instant > last:
            histogram[depth] += instant - last
        depth += delta
        last = instant
    missing = len(by_number) - len(timed)
    complete = not (missing or truncated or superseded)
    return timed, dict(timed=len(timed), missing=missing, left_truncated=truncated, complete=complete,
                       duplicate_section_events=duplicates, superseded_cycles=superseded,
                       no_open_seconds=empty, created=sum(start < stamp(row["created_at"]) <= end
                                                        for row in by_number.values()),
                       observed_ready_at_end=depth, observed_seconds_by_depth=dict(sorted(histogram.items())),
                       empty_seconds=histogram[0] if complete else None,
                       last_events=dict(Counter(record["last"] for record in timed.values())))


def supply(samples):
    delivery = stats(samples["review_handoff_interval"])["p90"]
    consumption = stats(samples["guarded_interval"])["median"]
    # Cover a p90 replenishment gap using typical observed service. No target
    # when supply or demand is sparse, or when service cannot be resolved.
    depth = None
    if delivery and consumption and len(samples["guarded_interval"]) >= 10:
        depth = max(1, ceil(delivery / consumption))
    return dict(review_gap_p90_s=delivery, guarded_interval_median_s=consumption,
                author_interval_median_s=stats(samples.get("author_handoff_interval", []))["median"],
                review_interval_median_s=stats(samples["review_handoff_interval"])["median"],
                estimated_ready_target=min(depth, 100) if depth else None,
                exceeds_drain_limit=depth > 100 if depth else None,
                supply_slower_than_integration=(stats(samples["review_handoff_interval"])["median"] > consumption
                                                if depth else None))


def parse_effort(lines, times, *, work_ids=True):
    """Literal body projection. A wall interval is only an upper bound on foreground work."""
    require(type(lines) is list and len(lines) == 3 and all(type(s) is str and len(s) <= 64 for s in lines)
            and "implementation_start" in times and "author_handoff" in times, "unbound effort observation")
    primary = re.fullmatch(r"Primary effort ([A-G]|W[1-7])", lines[0])
    secondary = re.fullmatch(r"Secondary effort (none|[A-G](?:,[A-G]){0,5}|W[1-7](?:,W[1-7]){0,5})", lines[1])
    cost = re.fullmatch(r"Active engineering seconds (unknown|[1-9][0-9]{0,11})", lines[2])
    require(primary and secondary and cost, "invalid effort projection")
    tags = [] if secondary[1] == "none" else secondary[1].split(",")
    require(primary[1] not in tags and len(set(tags)) == len(tags), "duplicate effort classification")
    seconds = None if cost[1] == "unknown" else int(cost[1])
    require(seconds is None or seconds <= times["author_handoff"] - times["implementation_start"],
            "active effort exceeds elapsed implementation")
    key = primary[1]
    if key in HISTORICAL_EFFORT:
        require(all(v in HISTORICAL_EFFORT for v in tags), "mixed effort labels")
        if work_ids:
            key = HISTORICAL_EFFORT[key]
            tags = [HISTORICAL_EFFORT[v] for v in tags]
    else:
        require(work_ids and key in EFFORT and all(v in EFFORT for v in tags), "unexpected effort IDs")
    return dict(primary=key, secondary=tags, seconds=seconds)


def allocation(timed, plan, start, end):
    """Count each observed author handoff once, including work still waiting for integration."""
    measured, primary, secondary, unknown = Counter(), Counter(), Counter(), Counter()
    missing = 0
    for result in timed.values():
        finished = result["times"].get("author_handoff")
        if finished is None or not start < finished <= end:
            continue
        row = result.get("effort")
        if row is None:
            missing += 1
            continue
        key = row["primary"]
        require(key in plan and all(tag in plan for tag in row["secondary"]), "unmapped effort")
        primary[key] += 1
        secondary.update(row["secondary"])
        if row["seconds"] is None:
            unknown[key] += 1
        else:
            measured[key] += row["seconds"]
    total = sum(measured.values())
    categories = {}
    for key, rule in plan.items():
        categories[key] = dict(**rule, primary_handoffs=primary[key], secondary_mentions=secondary[key],
                               unknown_duration=unknown[key], measured_seconds=measured.get(key),
                               share_of_measured_percent=round(100 * measured[key] / total, 2) if total else None)
    return dict(categories=categories, measured_seconds=total or None, missing_classification=missing,
                observed_handoffs=sum(primary.values()) + missing,
                unknown_seconds_handoffs=missing + sum(unknown.values()))
