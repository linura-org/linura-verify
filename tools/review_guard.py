"""Read-only Codex review diagnostic. Never emits statuses or merges."""

from datetime import datetime
import json
import re
import subprocess
import sys

REPO = "linura-org/linura-verify"
ROOT = f"repos/{REPO}"
BOT = 199175422
APP = 1144995
LOGIN = "chatgpt-codex-connector"
HEADER = "<!-- codex-pull-request-review-summary -->"
STATE = "<!-- codex-review-state:"
FIELDS = {"status", "commit_sha", "has_any_findings", "has_unresolved_findings"}
REPO_ID = 1514908880
QUERY = """query($id:ID!){node(id:$id){... on IssueComment{
id fullDatabaseId body createdAt updatedAt lastEditedAt includesCreatedEdit isMinimized
author{__typename login ... on Bot{id databaseId} ... on User{id databaseId}}
editor{__typename login ... on Bot{id databaseId}}
repository{nameWithOwner databaseId}
pullRequest{id number headRefName headRefOid baseRefName baseRefOid isDraft state}
userContentEdits(first:100){totalCount pageInfo{hasPreviousPage hasNextPage}
nodes{id editor{__typename login ... on Bot{id databaseId}} editedAt deletedAt deletedBy{login} diff}}}}}"""


def require(condition):
    if not condition:
        raise ValueError("unverified review")


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def parse(text):
    return json.loads(text, object_pairs_hook=unique)


def api(path, *args):
    """Only trusted, fixed GitHub API queries. Never evaluate PR content."""
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", path, *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=20, check=True)
    return parse(result.stdout)


def pin(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) and value != "0" * 40


def positive(value):
    return type(value) is int and value > 0


def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_=-]{1,128}", value)


def timestamp(value):
    # Compare GitHub's UTC seconds exactly. Never round a more precise API
    # value or silently equate two different seconds.
    require(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def channels(body):
    require(type(body) is str and body.count(HEADER) == body.count(STATE) == 1)
    lines = body.split("\n", 2)
    require(len(lines) >= 2 and lines[0] == HEADER)
    match = re.fullmatch(r"<!-- codex-review-state:v1 (.+) -->", lines[1])
    require(match)
    state = parse(match[1])
    require(type(state) is dict and set(state) == {"code_review", "security_review"})
    for key, review in state.items():
        require(type(review) is dict and set(review) == FIELDS)
        if key == "security_review" and all(item is None for item in review.values()):
            state[key] = None
            continue
        require(pin(review["commit_sha"]))
        flags = review["has_any_findings"], review["has_unresolved_findings"]
        if review["status"] == "running":
            require(all(item is None for item in flags))
        else:
            require(review["status"] == "completed" and all(type(item) is bool for item in flags))
    return state


def summary(body, sha):
    for review in channels(body).values():
        if review is not None:
            require(review["commit_sha"] == sha and review["status"] == "completed"
                    and review["has_any_findings"] is False
                    and review["has_unresolved_findings"] is False)


def identity(person, user):
    return (type(person) is dict and person.get("__typename") == "Bot" and person.get("login") == LOGIN
            and positive(person.get("databaseId")) and person["databaseId"] == BOT
            and person.get("id") == user["node_id"])


def graph(read, comment, pr):
    """Match the same object and PR through two independent API surfaces."""
    require(positive(comment["id"]) and identifier(comment["node_id"])
            and identifier(comment["user"]["node_id"])
            and comment["issue_url"] == f"https://api.github.com/{ROOT}/issues/{pr['number']}")
    result = read("graphql", "-f", "query=" + QUERY, "-f", "id=" + comment["node_id"])
    require("errors" not in result)
    node = result["data"]["node"]
    repo, pull = node["repository"], node["pullRequest"]
    require(repo["nameWithOwner"] == REPO and positive(repo["databaseId"]) and repo["databaseId"] == REPO_ID
            and pull["id"] == pr["node_id"] and positive(pull["number"]) and pull["number"] == pr["number"]
            and pull["state"] == "OPEN" and pull["isDraft"] is False)
    for label in ("head", "base"):
        require(pull[label + "RefName"] == pr[label]["ref"] and pull[label + "RefOid"] == pr[label]["sha"])
    require(node["id"] == comment["node_id"] and node["fullDatabaseId"] == str(comment["id"])
            and node["body"] == comment["body"] and node["isMinimized"] is False
            and node["createdAt"] == comment["created_at"] and node["updatedAt"] == comment["updated_at"]
            and timestamp(node["createdAt"]) <= timestamp(node["updatedAt"]))
    history = node["userContentEdits"]
    page, edits = history["pageInfo"], history["nodes"]
    require(page["hasPreviousPage"] is False and page["hasNextPage"] is False
            and type(edits) is list and type(history["totalCount"]) is int
            and len(edits) == history["totalCount"] <= 100)
    if node["lastEditedAt"] is None:
        require(node["editor"] is None and node["createdAt"] == node["updatedAt"]
                and node["includesCreatedEdit"] is False and not edits)
    return node


def versions(node, user):
    """The creation history object can materialize later. Only editedAt dates its content."""
    require(identity(node["author"], user))
    if node["lastEditedAt"] is None:
        return [(node["createdAt"], node["body"])]
    require(node["includesCreatedEdit"] is True and identity(node["editor"], user))
    edits = node["userContentEdits"]["nodes"]
    require(len(edits) >= 2 and edits[0]["editedAt"] == node["lastEditedAt"]
            and edits[0]["diff"] == node["body"] and edits[-1]["editedAt"] == node["createdAt"]
            and timestamp(node["lastEditedAt"]) <= timestamp(node["updatedAt"]))
    ids, records = set(), []
    for edit in reversed(edits):
        require(identifier(edit["id"]) and edit["id"] not in ids and identity(edit["editor"], user)
                and edit["deletedAt"] is None and edit["deletedBy"] is None)
        ids.add(edit["id"])
        # GitHub documents diff only as a nullable summary. Require complete
        # review bodies. Never reconstruct a patch or redacted text.
        channels(edit["diff"])
        when = timestamp(edit["editedAt"])
        require(not records or timestamp(records[-1][0]) < when)
        records.append((edit["editedAt"], edit["diff"]))
    return records


def display_time(raw):
    # Python 3.10 has a narrower fromisoformat grammar. Preserve the exact
    # fractional value without a float or truncation.
    match = re.fullmatch(r"(.{19})(?:\.([0-9]{1,6}))?Z", raw)
    require(match)
    return timestamp(match[1] + "Z"), int((match[2] or "").ljust(6, "0"))


def display(body, state, trigger, published, manual):
    """Optional bot presentation. It can contradict but never establish a review."""
    times = {}
    for line in body.splitlines():
        # No presentation is fine. An identifiable review row with a
        # missing or damaged clock must not hide contradictory metadata.
        row_label = "|" in line and re.search(r"\b(?:Code|Security) Review\b", line, re.IGNORECASE)
        if "<relative-time" not in line and not row_label:
            continue
        tag = re.search(r'<relative-time datetime="([^"]+)">([^<]+)</relative-time>', line)
        require(tag and tag[1] == tag[2] and line.count("<relative-time") == 1)
        raw = tag[1]
        second, _ = display_time(raw)
        # No equality between the connector presentation clock and the
        # publication clock. A later displayed second is contradictory.
        require(trigger < second <= published)
        name = "security_review" if "Security Review" in line else "code_review"
        row = state[name]
        require(name not in times and row is not None)
        require(re.findall(r"\*\*(Code Review|Security Review)\*\*", line)
                == ["Security Review" if name == "security_review" else "Code Review"])
        require(re.findall(r"\*\*(Running|Completed)\*\*", line) == [row["status"].title()])
        commit = re.search(r"\| \x60([0-9a-f]{7,40})\x60 \| (.+) \|$", line)
        require(commit and row["commit_sha"].startswith(commit[1])
                and commit[2] == ("Manual request" if manual else "Draft marked ready"))
        times[name] = raw
    return times


def transition(records, trigger, sha, manual):
    """The latest trigger, not object update time, selects one generation."""
    require(all(timestamp(t) != trigger for t, _ in records))
    fresh = [(timestamp(t), body) for t, body in records if timestamp(t) > trigger]
    require(fresh and (len(records) == 1 or len(fresh) >= 2))
    progress = {"code_review": [], "security_review": []}
    previous, seen_times = None, {}
    for when, body in fresh:
        state = channels(body)
        clocks = display(body, state, trigger, when, manual)
        require(state != previous)
        for key, row in state.items():
            seq = progress[key]
            if row is None:
                require(not seq)
                continue
            require(row["commit_sha"] == sha)
            if row["status"] == "completed":
                require(row["has_any_findings"] is False and row["has_unresolved_findings"] is False)
            if key in clocks:
                if key in seen_times:
                    if seq[-1] == row["status"]:
                        require(clocks[key] == seen_times[key])
                    else:
                        require(display_time(seen_times[key]) < display_time(clocks[key]))
                seen_times[key] = clocks[key]
            if not seq or seq[-1] != row["status"]:
                seq.append(row["status"])
        previous = state
    expected = ["completed"] if len(records) == 1 else ["running", "completed"]
    require(progress["code_review"] == expected and progress["security_review"] in ([], expected))
    return clocks


def page(read, number, item):
    rows = read(f"{ROOT}/issues/{number}/{item}?per_page=100")
    require(type(rows) is list and len(rows) < 100 and all(type(r) is dict for r in rows))
    return rows


def same_comment(event, comment):
    require(all(event[k] == comment[k] for k in ("id", "node_id", "issue_url", "body", "created_at", "updated_at"))
            and positive(event["id"]) and positive(comment["id"])
            and (event.get("minimized") is None or event["minimized"] is False))
    for person in (event["actor"], event["user"]):
        require(positive(person["id"]) and all(person[k] == comment["user"][k]
                                               for k in ("id", "type", "login", "node_id")))


def command(body):
    # Do not silently skip an embedded command or a second line. The bot's
    # quoted help text is not a request.
    return re.search(r"(?:^|\s)@codex\s+(?:(?:final|security)\s+)*review\b", body, re.IGNORECASE)


def activation(read, pr, comments, timeline):
    """Locate a unique trigger following the current head in GitHub's timeline."""
    head, base = pr["head"]["sha"], pr["base"]["sha"]
    commits = [(i, e["sha"]) for i, e in enumerate(timeline) if e["event"] == "committed"]
    require(commits and commits[-1][1] == head and all(pin(value) for _, value in commits)
            and sum(value == head for _, value in commits) == 1)
    recent = timeline[commits[-1][0]+1:]
    require(not any(e["event"] in {"head_ref_force_pushed", "base_ref_changed", "head_ref_deleted",
                                   "head_ref_restored", "closed", "reopened", "converted_to_draft",
                                   "comment_deleted", "merged"} for e in recent))
    requests = [c for c in comments if command(c["body"])]
    events = [e for e in timeline if e["event"] == "commented" and command(e["body"])]
    for c, e in zip(requests, events, strict=True):
        same_comment(e, c)
    ready = [e for e in recent if e["event"] == "ready_for_review"]
    active = [e for e in recent if e["event"] == "commented" and command(e["body"])]
    require(len(ready) <= 1 and len(active) <= 1 and (ready or active))
    if ready:
        event = ready[0]
        require(positive(event["id"]) and positive(event["actor"]["id"]) and event["actor"]["id"] != BOT)
        timestamp(event["created_at"])
        if not active:
            return event, None
        require(recent.index(event) < recent.index(active[0])
                and timestamp(event["created_at"]) < timestamp(active[0]["created_at"]))
    event = active[0]
    c = requests[-1]
    require(positive(c["user"]["id"]) and c["user"]["id"] == pr["user"]["id"])
    require(re.fullmatch(r"@codex (?:final )?review(?:\n\n[^\n]+)?", c["body"]))
    pins = re.findall(r"\b[0-9a-fA-F]{40}\b", c["body"])
    if pins or ready or "\n" in c["body"]:
        require(pins == [head, base])
    node = graph(read, c, pr)
    author = node["author"]
    require(node["lastEditedAt"] is None and author["__typename"] == c["user"]["type"] == "User"
            and author["login"] == c["user"]["login"] and author["id"] == c["user"]["node_id"]
            and positive(author["databaseId"]) and author["databaseId"] == c["user"]["id"])
    return event, node


def inspect_comment(read, pr):
    comments = page(read, pr["number"], "comments")
    timeline = page(read, pr["number"], "timeline")
    require(all(type(e["event"]) is str and e["event"] and
                (e.get("actor") is None or type(e["actor"]) is dict) for e in timeline))
    ready = [e for e in timeline if e["event"] == "ready_for_review"]
    require(all(positive(e["id"]) and positive(e["actor"]["id"]) and e["actor"]["id"] != BOT
                and timestamp(e["created_at"]) for e in ready)
            and len({e["id"] for e in ready}) == len(ready))
    require(all(type(c["body"]) is str and positive(c["id"]) for c in comments)
            and len({c["id"] for c in comments}) == len(comments))
    # Match the entire set by ID before filtering on command text. A
    # second version of a request could otherwise look like ordinary prose.
    discussion = {c["id"]: c["body"] for c in comments}
    entries = [e for e in timeline if e["event"] == "commented"]
    require(len(entries) == len(discussion)
            and all(positive(e["id"]) for e in entries)
            and {e["id"]: e["body"] for e in entries} == discussion)
    matches = [c for c in comments if HEADER in c["body"] or STATE in c["body"]]
    require(len(matches) == 1)
    c = matches[0]
    user = c["user"]
    require(user["type"] == "Bot" and user["login"] == LOGIN + "[bot]"
            and positive(user["id"]) and user["id"] == BOT
            and positive(c["performed_via_github_app"]["id"]) and c["performed_via_github_app"]["id"] == APP)
    events = [e for e in timeline if e["event"] == "commented"
              and (HEADER in e["body"] or STATE in e["body"] or e["id"] == c["id"])]
    require(len(events) == 1)
    same_comment(events[0], c)
    application = events[0]["performed_via_github_app"]["id"]
    require(positive(application) and application == APP)
    summary(c["body"], pr["head"]["sha"])
    event, request = activation(read, pr, comments, timeline)
    node = graph(read, c, pr)
    records = versions(node, user)
    if request is not None and ready:
        # Recovery must show a fresh transition, even if an old summary disappeared.
        require(len(records) > 1)
    trigger = timestamp(event["created_at"])
    # Creation must be on the same side of the trigger on both surfaces.
    # An existing summary can get a fresh generation through later edits.
    created = timestamp(node["createdAt"])
    require(created != trigger and
            (created < trigger) == (timeline.index(events[0]) < timeline.index(event)))
    clocks = transition(records, trigger, pr["head"]["sha"], request is not None)
    report = dict(comment=c["id"], updated_at=c["updated_at"], created_at=c["created_at"],
                  last_edited_at=node["lastEditedAt"], completed_at=records[-1][0],
                  trigger_id=event["id"], triggered_at=event["created_at"],
                  trigger="request" if request else "ready", displayed_at=clocks,
                  separate_update=records[-1][0] != c["updated_at"])
    # Freeze all relevant bytes now, even when an injected reader reuses objects.
    # Include the ordered history that selected the trigger, not only
    # the winning event. Omit volatile fields such as avatar URLs.
    history = [(e["event"], e.get("sha"), e.get("id"), e.get("node_id"),
                (e.get("actor") or {}).get("id"), e.get("created_at"), e.get("updated_at"), e.get("body"))
               for e in timeline]
    return report, json.dumps([node, request, history, report], sort_keys=True)


def refs(read, number, head, base):
    require(read(f"{ROOT}/git/ref/heads/main")["object"]["sha"] == base)
    p = read(f"{ROOT}/pulls/{number}")
    require(positive(p["number"]) and p["number"] == number and identifier(p["node_id"])
            and p["state"] == "open" and p["draft"] is False and positive(p["user"]["id"])
            and p["user"]["id"] != BOT and type(p["head"]["ref"]) is str
            and p["head"]["ref"].strip() and p["base"]["ref"] == "main")
    for label, value in (("head", head), ("base", base)):
        ref = p[label]
        require(ref["repo"]["full_name"] == REPO and positive(ref["repo"]["id"])
                and ref["repo"]["id"] == REPO_ID and ref["sha"] == value)
    return p


def diagnose(read, number, head, base, *, request_id=None):
    require(positive(number) and pin(head) and pin(base) and head != base)
    require(request_id is None or positive(request_id))
    observations = []
    for _ in range(2):
        p = refs(read, number, head, base)
        before = p["node_id"], p["head"]["ref"], p["user"]["id"]
        report, evidence = inspect_comment(read, p)
        if request_id is not None:
            require(report["trigger"] == "request" and report["trigger_id"] == request_id)
        after = refs(read, number, head, base)
        require(before == (after["node_id"], after["head"]["ref"], after["user"]["id"]))
        observations.append((before, evidence))
    require(observations[0] == observations[1])
    return report


def observe(read, number, head, base):
    result = diagnose(read, number, head, base)
    return result["comment"], result["updated_at"]


def main(args):
    try:
        require(len(args) in (3, 5) and re.fullmatch("[1-9][0-9]{0,9}", args[0]))
        request_id = None
        if len(args) == 5:
            require(args[3] == "--request-id" and re.fullmatch("[1-9][0-9]{0,19}", args[4]))
            request_id = int(args[4])
        number = int(args[0])
        result = diagnose(api, number, args[1], args[2], request_id=request_id)
    except (OSError, ValueError, TypeError, IndexError, KeyError, RecursionError, subprocess.SubprocessError):
        print("Review unavailable, inconsistent or incomplete.", file=sys.stderr)
        return 1
    print(json.dumps(dict(diagnostic_only=True, pr=number, head=args[1], base=args[2], **result), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
