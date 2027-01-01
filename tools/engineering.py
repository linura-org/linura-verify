"""I15 diagnostic observations. No admission, integration or qualification authority."""

from collections import Counter, defaultdict
import re

from tools import identifiers, native, repository, review_guard, throughput
from tools.pipeline_timing import stats
from tools.repository import require
from tools.throughput import DAY, oid, positive, stamp, utc

KINDS = ("implementation", "correction", "infrastructure", "documentation", "experiment", "qualification")
FACETS = ("implementation", "model_proof", "rust_construct", "semantics", "source", "native",
          "physical", "real_rust", "end_to_end", "reusable", "assumption_removed", "assumption_narrowed",
          "reproduction", "case", "gate")
INDEPENDENT = ("reproduction", "case", "gate")
VERIFICATION = ("model_proof", "source", "native", "physical", "real_rust", "end_to_end")


def fields(row, *names):
    require(type(row) is dict and set(row) == set(names), "invalid observation fields")


def token(value):
    return type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9_./-]{0,127}", value)


def digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) and value != "0"*64


def inventory():
    def read(path):
        return (repository.ROOT / path).read_text(encoding="utf-8")

    return identifiers.inventory(read("ARCHITECTURE.md"), read("ROADMAP.md"), read("docs/qualification.md"),
                                 repository.read_json(repository.ROOT / "contracts/claims.json"))


def component(path):
    if path.startswith(b"tests/"):
        return "tests"
    if path.endswith(b".md"):
        return "documentation"
    if path.endswith(b".lean"):
        return "lean"
    if path.endswith(b".rs"):
        return "rust"
    if path.startswith(b".github/"):
        return "github"
    if path.endswith(b".py"):
        return "python"
    return "other"


def changes(landed):
    """Use squash contents, not aggregate commit churn. No paths leave the reader."""
    require(oid(landed), "invalid diff revision")
    raw = native.run_tool(["git", "show", "-1", "--pretty=format:%T%x00", "-z", "--numstat",
                           "--no-renames", "--no-textconv", "--no-ext-diff", landed, "--"],
                          cwd=repository.ROOT, env=throughput.git_env(), limit=throughput.LIMIT,
                          timeout=15, capture_errors=True)
    tree = raw[:40].decode("ascii")
    require(oid(tree) and raw[40:41] == b"\0" and raw.endswith(b"\0")
            and (len(raw) == 41 or raw[41:42] == b"\n"), "invalid diff framing")
    result = defaultdict(Counter)
    for record in raw[42:].split(b"\0")[:-1]:
        added, deleted, path = record.split(b"\t", 2)
        require(path, "missing diff path")
        binary = added == deleted == b"-"
        require(binary or (added.isdigit() and deleted.isdigit()), "invalid numstat")
        result[component(path)].update(files=1, binary=int(binary), additions=0 if binary else int(added),
                                      deletions=0 if binary else int(deleted))
    return tree, dict(result)


def review_event(review, row, times, seen):
    """Match exactly one historical or current I16 output, never a partial upgrade."""
    common = ("diagnostic_only", "pr", "head", "base", "comment", "updated_at")
    legacy = type(review) is dict and set(review) == set(common)
    if not legacy:
        fields(review, *common, "created_at", "last_edited_at", "completed_at",
               "trigger_id", "triggered_at", "trigger", "displayed_at", "separate_update")
    require(review["diagnostic_only"] is True and positive(review["pr"]) and review["pr"] == row["number"]
            and review["head"] == row["head"] and review["base"] == row["parent"]
            and positive(review["comment"])
            and {"final_review_start", "final_review_complete", "merge_start"} <= times.keys(),
            "unmatched final review")
    start, end, merge = times["final_review_start"], times["final_review_complete"], times["merge_start"]
    updated = stamp(review["updated_at"])
    require(end <= merge and stamp(row["pr_updated_at"]) <= merge, "checks after merge start")
    summary = ("comment", review["comment"])
    require(summary not in seen, "reused review comment")
    if legacy:
        # The old diagnostic required object update and publication to coincide.
        require(start <= updated <= end, "unmatched final review")
    else:
        require(review["trigger"] in ("ready", "request") and positive(review["trigger_id"]),
                "invalid review trigger")
        # A request is an issue comment. Readiness IDs belong to the issue event namespace.
        trigger = ("ready" if review["trigger"] == "ready" else "comment", review["trigger_id"])
        require(trigger != summary and trigger not in seen, "reused review trigger")
        require(stamp(review["triggered_at"]) == start < end == stamp(review["completed_at"])
                and end <= updated <= merge and review["separate_update"] is (end != updated),
                "inconsistent review publication")
        created = stamp(review["created_at"])
        require(stamp(row["opened_at"]) <= created <= end and created != start, "invalid comment creation")
        if review["last_edited_at"] is None:
            require(created == end == updated, "inconsistent unedited summary")
        else:
            # Even a reused summary must have room for a distinct post-trigger
            # running version before completion at whole-second precision.
            require(created < end == stamp(review["last_edited_at"]) and start + 1 < end,
                    "inconsistent edited summary")
        clocks = review["displayed_at"]
        require(type(clocks) is dict and clocks.keys() <= {"code_review", "security_review"},
                "unknown review display")
        for raw in clocks.values():
            require(type(raw) is str, "invalid review display")
            second, _ = review_guard.display_time(raw)
            require(review_guard.timestamp(review["triggered_at"]) < second
                    <= review_guard.timestamp(review["completed_at"]), "inconsistent review display")
        seen.add(trigger)
    seen.add(summary)


def exact(record, row, tree, selected, timing, review_ids, proposals):
    """Cross-check a collector's proposal and I16 observation against the landed history."""
    fields(record, "pr_run", "push_run", "proposal", "review", "checkouts")
    pr, main = record["pr_run"], record["push_run"]
    require(positive(pr) and positive(main) and pr == row["pr_run"] and main == row["push_run"]
            and pr in selected and main in selected and row["guarded"], "unconfirmed final checks")
    proposal, review = record["proposal"], record["review"]
    fields(proposal, "job", "sha", "parents", "tree")
    merge = next(job for job in selected[pr]["jobs"] if job["role"] == "merge")
    require(positive(proposal["job"]) and proposal["job"] == merge["id"] and oid(proposal["sha"])
            and proposal["sha"] not in proposals
            and proposal["sha"] not in (row["head"], row["parent"], row["landed"])
            and proposal["parents"] == [row["parent"], row["head"]] and proposal["tree"] == tree,
            "stale proposed tree")
    # Job names/metadata describe the workflow run. Retain the checkout
    # observations themselves, including the temporary merge commit.
    actual = record["checkouts"]
    require(type(actual) is list and len(actual) == 3, "missing tested revisions")
    expected = {"head": row["head"], "merge": proposal["sha"], "revision": row["landed"]}
    pins = {job["id"]: expected[job["role"]] for run in (pr, main) for job in selected[run]["jobs"]}
    for pin in actual:
        fields(pin, "job", "sha", "tree")
        require(positive(pin["job"]) and oid(pin["sha"]) and pins.pop(pin["job"], None) == pin["sha"]
                and pin["tree"] == tree, "unmatched checkout")
    require(not pins, "incomplete checkout observations")
    review_event(review, row, timing.get("times", {}), review_ids)
    proposals.add(proposal["sha"])
    return sum(job["service_s"] for run in (pr, main) for job in selected[run]["jobs"])


def observed(values, total):
    return dict(observed=len(values), unknown=total-len(values), count=sum(values) if values else None,
                affected=sum(n > 0 for n in values) if values else None,
                percent_affected=round(100*sum(n > 0 for n in values)/len(values), 2) if values else None)


def landings(entries, rows, selected, timed):
    inventory_by_pr = {row["number"]: row for row in rows}
    totals, sizes, trees = defaultdict(Counter), defaultdict(list), {}
    kinds, coverage, services = Counter(), {}, {}
    observations = defaultdict(list)
    review_ids, proposals = set(), set()
    for row in rows:
        number = row["number"]
        trees[number], composition = changes(row["landed"])
        for category, data in composition.items():
            totals[category].update(data)
        for key in ("files", "additions", "deletions", "binary"):
            sizes[key].append(sum(change[key] for change in composition.values()))
        sizes["text_churn"].append(sizes["additions"][-1] + sizes["deletions"][-1])
    for entry in entries:
        fields(entry, "number", "head", "parent", "landed", "kind", "findings", "regressions", "verification")
        number = entry["number"]
        require(positive(number) and number in inventory_by_pr and number not in coverage, "unmatched landing")
        row = inventory_by_pr[number]
        require(all(entry[k] == row[k] for k in ("head", "parent", "landed"))
                and entry["kind"] in KINDS, "stale engineering scope")
        kinds[entry["kind"]] += 1
        coverage[number] = entry
        for key in ("findings", "regressions"):
            value = entry[key]
            if value is not None:
                require(type(value) is int and value >= 0, "invalid observation count")
                observations[key].append(value)
        if entry["verification"] is not None:
            services[number] = exact(entry["verification"], row, trees[number], selected,
                                     timed.get(number, {}), review_ids, proposals)
    repairs = [len(timed[n]["spans"].get("repair", [])) for n in inventory_by_pr
               if n in timed and "implementation_start" in timed[n]["times"]]
    result = dict(landings=len(rows), classifications=dict(kinds), unclassified=len(rows)-len(coverage),
                  sizes={k: stats(v) for k, v in sizes.items()}, composition=dict(totals),
                  findings=observed(observations["findings"], len(rows)),
                  regressions=observed(observations["regressions"], len(rows)),
                  repairs=observed(repairs, len(rows)), matched_merges=len(services),
                  unmatched_merges=len(rows)-len(services), matched_runner_seconds=sum(services.values()) or None,
                  runner_seconds_per_merge=stats(list(services.values())))
    return result, coverage, services


def evidence(item, index):
    fields(item, "kind", "id", "after", "before", "independent", "change")
    kind, key = item["kind"], item["id"]
    require(kind in FACETS and type(key) is str, "unsupported evidence type")
    if kind == "case":
        require(any(key in group for group in index["qualification_cases"].values()), "unknown qualification case")
    elif kind == "gate":
        require(key in index["validation_gates"], "unknown validation gate")
    else:
        require(token(key), "invalid capability key")
    before, after, independent = item["before"], item["after"], item["independent"]
    require(all(v is None or digest(v) for v in (before, after, independent))
            and (before is None or after is None or before != after)
            and (independent is None or (after and independent not in (before, after))), "invalid evidence pins")
    require(item["change"] in (None, "introduced", "modified") and
            (item["change"] is None or (before and after)), "unsubstantiated change")
    matched = bool(after and (kind not in INDEPENDENT or independent))
    if kind in ("assumption_removed", "assumption_narrowed"):
        matched = matched and before is not None and item["change"] == "modified"
    return (kind, key), matched


def obligations(entries, rows, coverage, services, timed, start, end):
    index = inventory()
    ordered = {r["number"]: i for i, r in enumerate(rows)}
    owners = Counter()
    keys, facts, matched, changes_seen = set(), set(), set(), set()
    outcomes, completed, bundles, receipts = [], Counter(), set(), {}
    introduced, guarantees, bindings = set(), {}, {}
    by_landing = defaultdict(set)
    for entry in entries:
        fields(entry, "key", "scope", "milestones", "contributors", "landed", "completed_at", "requires")
        key, scope = entry["key"], entry["scope"]
        require(token(key) and key not in keys and digest(scope), "duplicate or invalid obligation")
        keys.add(key)
        milestones = entry["milestones"]
        require(type(milestones) is list and milestones
                and all(type(m) is str and m in index["milestones"] for m in milestones)
                and len(set(milestones)) == len(milestones), "invalid milestone assignments")
        contributors = entry["contributors"]
        require(type(contributors) is list and contributors and all(positive(n) and n in coverage for n in contributors)
                and contributors == sorted(set(contributors), key=ordered.get), "invalid contributor chain")
        owners.update(contributors)
        last = contributors[-1]
        require(entry["landed"] == coverage[last]["landed"], "stale final revision")
        requirements = entry["requires"]
        require(type(requirements) is list and requirements, "missing outcome requirements")
        local, supported, changed, new = set(), set(), set(), set()
        for item in requirements:
            identity, ok = evidence(item, index)
            fact = (scope, *identity)
            require(fact not in local, "repeated scoped requirement")
            local.add(fact)
            reference = (entry["landed"], *fact)
            require(receipts.setdefault(reference, item) == item, "conflicting records for one capability")
            for pin in (item["after"], item["independent"]):
                if pin is not None:
                    bound = (scope, entry["landed"])
                    require(bindings.setdefault(pin, bound) == bound, "evidence reused across scopes or revisions")
            if ok:
                supported.add(fact)
                if item["change"]:
                    changed.add(fact)
                if item["change"] == "introduced":
                    new.add(fact)
        bundle = frozenset(local)
        require(bundle not in bundles, "duplicate outcome under different key")
        bundles.add(bundle)
        at = entry["completed_at"]
        if at is not None:
            require(stamp(rows[ordered[last]]["merged_at"]) <= stamp(at) <= end, "outcome outside observation")
        confirmed = all(n in services for n in contributors)
        if confirmed and at is not None:
            require(all(stamp(rows[ordered[n]]["main_updated_at"]) <= stamp(at) for n in contributors),
                    "completion before verification")
        counted = confirmed and at is not None and local == supported
        facts.update(local)
        if confirmed:
            matched.update(supported)
        kind = coverage[last]["kind"]
        if counted:
            changes_seen.update(changed)
            introduced.update(new)
            completed[kind] += 1
        guarantees[key] = frozenset(fact for fact in local if fact[1] in VERIFICATION)
        if counted and kind in ("implementation", "correction") and guarantees[key]:
            by_landing[last].add(guarantees[key])
        outcomes.append(dict(key=key, kind=kind, milestones=milestones, contributors=contributors,
                             confirmed=confirmed, complete=counted, verification=False, completed_at=at if counted else None,
                             missing=sorted(kind + "/" + name for _, kind, name in local - supported)))

    # No arbitrary allocation of a shared contributor's time to one or more outcomes.
    effort, compute = [], []
    days = [dict(end_inclusive=utc(t), observed_completions=0 if entries else None,
                 observed_verifications=0 if entries else None) for t in range(start+DAY, end+1, DAY)]
    credited = set()
    def priority(row):
        return row["completed_at"] or "", -len(guarantees[row["key"]]), row["key"]

    for outcome in sorted(outcomes, key=priority):
        outcome.update(engineering_seconds=None, runner_seconds=None)
        if not outcome["complete"]:
            continue
        # A diagnostic tied to a subset of the same landing's guarantees
        # may be recorded earlier. Credit the complete superset instead.
        claims = guarantees[outcome["key"]]
        contributors = outcome["contributors"]
        peers = by_landing[contributors[-1]]
        if claims in peers and claims - credited and not any(claims < other for other in peers):
            outcome["verification"] = True
            credited.update(claims)
        day = days[(stamp(outcome["completed_at"]) - start - 1) // DAY]
        day["observed_completions"] += 1
        day["observed_verifications"] += outcome["verification"]
        if all(owners[n] == 1 for n in contributors):
            costs = [timed.get(n, {}).get("effort", {}).get("seconds") for n in contributors]
            if None not in costs:
                outcome["engineering_seconds"] = sum(costs)
                effort.append(sum(costs))
            outcome["runner_seconds"] = sum(services[n] for n in contributors)
            compute.append(outcome["runner_seconds"])

    def counts(items):
        return Counter(kind for _, kind, _ in items)

    required, supported, new = map(counts, (facts, matched, changes_seen))
    distinct = Counter(k for k, _ in {(k, ident) for _, k, ident in changes_seen})
    first = Counter(k for k, _ in {(k, ident) for _, k, ident in introduced})
    facets = {kind: dict(required=required[kind], confirmed=supported[kind], observed_changes=new[kind],
                         distinct_changed_ids=distinct[kind], distinct_introduced_ids=first[kind])
              for kind in sorted(required)}
    return dict(observed=len(outcomes), completed_by_kind=dict(completed),
                complete=sum(completed.values()) if entries else None,
                verifications=sum(o["verification"] for o in outcomes) if entries else None,
                daily=days, facets=facets, outcomes=outcomes, multi_outcome_contributors=sum(n > 1 for n in owners.values()),
                unassigned_landings=len(rows)-len(owners), engineering_seconds_per_obligation=stats(effort),
                runner_seconds_per_obligation=stats(compute), roadmap_completion_date=None)


def summarize(capture, rows, selected, timed, start, end):
    from tools.pipeline import rolling

    result, coverage, services = landings(capture["engineering"], rows, selected, timed)
    confirmed = [row for row in rows if row["number"] in services]
    result["observed_rolling_24h"] = rolling(confirmed, start, end) if services else None
    result["serialized_integration_s"] = stats([
        stamp(row["main_updated_at"]) - timed[row["number"]]["times"]["fifo_reserved"]
        for row in confirmed if "fifo_reserved" in timed[row["number"]]["times"]])
    result["obligations"] = obligations(capture["obligations"], rows, coverage, services, timed, start, end)
    return result


def efficiency(record):
    """Reuse the pinned I1 validator and I2 matched edits. Never add nested phase timers."""
    from tools import paired_graph

    result = paired_graph.report(record)
    suite = next(row for row in record["measurements"] if row["phase"] == "suite")
    result["suite"] = dict(cpu_ns=suite["cpu_ns"], wall_ns=suite["wall_ns"],
                           peak_process_rss_kib=record["max_process_rss_kib"])
    for pair in result["pairs"].values():
        full, selective = (pair["a4_callbacks"][mode] for mode in ("full", "selective"))
        pair["observed_difference"] = {key: full[key] - selective[key]
                                       for key in ("submitted", "packet_bytes", "cpu_ns", "wall_ns")}
    return result
