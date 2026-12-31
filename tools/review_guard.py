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
QUERY = """query($id:ID!){node(id:$id){... on IssueComment{
id body author{login ... on Bot{databaseId}} editor{login ... on Bot{databaseId}}
isMinimized lastEditedAt updatedAt}}}"""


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


def summary(body, sha):
    require(type(body) is str and body.count(HEADER) == body.count(STATE) == 1)
    lines = body.split("\n", 2)
    require(lines[0] == HEADER)
    match = re.fullmatch(r"<!-- codex-review-state:v1 (.+) -->", lines[1])
    require(match)
    state = parse(match[1])
    require(type(state) is dict and set(state) == {"code_review", "security_review"})
    for key, review in state.items():
        require(type(review) is dict and set(review) == FIELDS)
        if key == "security_review" and all(item is None for item in review.values()):
            continue
        require(review["commit_sha"] == sha and review["status"] == "completed"
                and review["has_any_findings"] is False
                and review["has_unresolved_findings"] is False)


def identity(person):
    return (type(person) is dict and person["login"] == LOGIN
            and type(person["databaseId"]) is int and person["databaseId"] == BOT)


def timestamp(value):
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def inspect_comment(read, number, sha):
    comments = read(f"{ROOT}/issues/{number}/comments?per_page=100")
    # Refuse a possibly truncated page, even if the first summary looks clean.
    require(type(comments) is list and len(comments) < 100)
    matches = [c for c in comments if HEADER in c["body"] or STATE in c["body"]]
    require(len(matches) == 1)
    c = matches[0]
    require(c["user"]["type"] == "Bot" and c["user"]["login"] == LOGIN + "[bot]"
            and type(c["user"]["id"]) is int and c["user"]["id"] == BOT
            and type(c["performed_via_github_app"]["id"]) is int
            and c["performed_via_github_app"]["id"] == APP)
    require(type(c["id"]) is int and c["id"] > 0 and
            re.fullmatch(r"[A-Za-z0-9_=-]{1,128}", c["node_id"]))
    result = read("graphql", "-f", "query=" + QUERY, "-f", "id=" + c["node_id"])
    require("errors" not in result)
    node = result["data"]["node"]
    require(node["id"] == c["node_id"] and node["isMinimized"] is False
            and node["body"] == c["body"] and identity(node["author"])
            and node["updatedAt"] == c["updated_at"]
            and timestamp(c["created_at"]) <= timestamp(c["updated_at"]))
    if node["lastEditedAt"] is None:
        require(node["editor"] is None and c["created_at"] == c["updated_at"])
    else:
        require(identity(node["editor"]) and node["lastEditedAt"] == node["updatedAt"])
    summary(c["body"], sha)
    return c["id"], c["updated_at"]


def observe(read, number, head, base):
    require(type(number) is int and number > 0 and head != base)
    for pin in (head, base):
        require(re.fullmatch("[0-9a-f]{40}", pin) and pin != "0" * 40)
    path = f"{ROOT}/pulls/{number}"

    def check_refs():
        require(read(f"{ROOT}/git/ref/heads/main")["object"]["sha"] == base)
        p = read(path)
        require(type(p["number"]) is int and p["number"] == number and p["state"] == "open" and p["draft"] is False
                and type(p["user"]["id"]) is int and p["user"]["id"] > 0
                and type(p["head"]["ref"]) is str and p["head"]["ref"].strip()
                and p["user"]["id"] != BOT and p["base"]["ref"] == "main")
        for label, pin in (("head", head), ("base", base)):
            ref = p[label]
            require(ref["repo"]["full_name"] == REPO
                    and type(ref["repo"]["id"]) is int and ref["repo"]["id"] == 1514908880
                    and ref["sha"] == pin)
        return p["head"]["ref"], p["user"]["id"]

    before = check_refs()
    result = inspect_comment(read, number, head)
    require(before == check_refs())
    return result


def main(args):
    try:
        require(len(args) == 3 and re.fullmatch("[1-9][0-9]{0,9}", args[0]))
        number = int(args[0])
        comment, updated = observe(api, number, *args[1:])
    except (OSError, ValueError, TypeError, IndexError, KeyError, RecursionError, subprocess.SubprocessError):
        print("Review unavailable, inconsistent or incomplete.", file=sys.stderr)
        return 1
    print(json.dumps(dict(diagnostic_only=True, pr=number, head=args[1], base=args[2],
                          comment=comment, updated_at=updated), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
