"""The offline test suite never calls GitHub or accepts a review to run."""

from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import review_guard as guard  # noqa: E402

HEAD, MAIN = "a" * 40, "b" * 40


def clean():
    return dict(status="completed", commit_sha=HEAD, has_any_findings=False,
                has_unresolved_findings=False)


def body(code=None, security=None):
    state = dict(code_review=clean() if code is None else code,
                 security_review=dict.fromkeys(clean()) if security is None else security)
    return guard.HEADER + "\n" + guard.STATE + "v1 " + json.dumps(state) + " -->\n\nDetails"


def running():
    return dict(status="running", commit_sha=HEAD, has_any_findings=None, has_unresolved_findings=None)


def displayed(state, instant, manual=False):
    trigger = "Manual request" if manual else "Draft marked ready"
    line = (f'| 📝 **Code Review** | **{state["status"].title()}** '
            f'<relative-time datetime="{instant}">{instant}</relative-time> | '
            f'\x60{HEAD[:7]}\x60 | {trigger} |')
    return body(state) + "\n" + line + "\n"


class ReviewGuardTests(unittest.TestCase):
    def setUp(self):
        repo = dict(full_name="linura-org/linura-verify", id=1514908880)
        self.pr = dict(node_id="PR_x", number=4, draft=False, state="open", user=dict(id=7),
                       head=dict(sha=HEAD, repo=repo, ref="feature"),
                       base=dict(sha=MAIN, repo=repo, ref="main"))
        user = dict(login="chatgpt-codex-connector[bot]", type="Bot", id=199175422, node_id="BOT_xyz")
        author = dict(__typename="Bot", id="BOT_xyz", login="chatgpt-codex-connector", databaseId=199175422)
        now = "2026-01-01T00:01:00Z"
        self.c = dict(id=8238626603, node_id="IC_xyz", body=body(), user=user, updated_at=now,
                      created_at="2026-01-01T00:00:00Z", performed_via_github_app=dict(id=1144995),
                      issue_url=f"https://api.github.com/{guard.ROOT}/issues/4")
        self.node = dict(id="IC_xyz", body=body(), isMinimized=False, author=author,
                         editor=author.copy(), updatedAt=now, lastEditedAt=now, createdAt=self.c["created_at"],
                         fullDatabaseId=str(self.c["id"]), repository=dict(nameWithOwner=guard.REPO,
                         databaseId=guard.REPO_ID), pullRequest=dict(id="PR_x", number=4, headRefOid=HEAD,
                         baseRefOid=MAIN, headRefName="feature", baseRefName="main", state="OPEN", isDraft=False))
        self.comments = [dict(body="ordinary discussion", id=71), self.c]
        self.ready = dict(id=45, event="ready_for_review", actor=dict(id=7),
                          created_at="2025-12-31T23:59:50Z")
        self.timeline = [dict(event="committed", sha=HEAD), self.ready]
        self.override_events = None
        self.nodes = {self.c["node_id"]: self.node}
        self.history([(self.c["created_at"], body(running())), (now, body())])

    def history(self, ordered):
        self.edits = [dict(id=f"edit_{i}", editor=self.node["author"].copy(), editedAt=at,
                           deletedAt=None, deletedBy=None, diff=text)
                      for i, (at, text) in reversed(list(enumerate(ordered)))]
        self.node["userContentEdits"] = dict(nodes=self.edits, totalCount=len(self.edits),
                                             pageInfo=dict(hasNextPage=False, hasPreviousPage=False))
        self.node["includesCreatedEdit"] = bool(ordered)
        if ordered:
            self.node["createdAt"] = self.c["created_at"] = ordered[0][0]
            self.node["lastEditedAt"] = self.node["updatedAt"] = self.c["updated_at"] = ordered[-1][0]
            self.node["body"] = self.c["body"] = ordered[-1][1]

    def request(self, instant, text=None):
        command = text or f"@codex review\n\nReview {HEAD} against {MAIN}."
        user = dict(login="author", id=7, type="User", node_id="USER_x")
        c = dict(id=77, node_id="IC_req", body=command, user=user, issue_url=self.c["issue_url"],
                 created_at=instant, updated_at=instant)
        self.comments.append(c)
        self.timeline.append(dict(c, event="commented", actor=user.copy()))
        self.nodes["IC_req"] = dict(id="IC_req", body=command, fullDatabaseId="77",
                                     author=dict(__typename="User", login="author", id="USER_x", databaseId=7),
                                     createdAt=instant, updatedAt=instant, lastEditedAt=None, editor=None,
                                     isMinimized=False, includesCreatedEdit=False, repository=self.node["repository"],
                                     pullRequest=self.node["pullRequest"], userContentEdits=dict(
                                         nodes=[], totalCount=0, pageInfo=dict(hasNextPage=False, hasPreviousPage=False)))
        return c

    def recovery(self):
        # Synthetic identities, actual four-version sequence and timestamp precision.
        self.ready["created_at"] = "2027-01-01T10:22:47Z"
        self.request("2027-01-01T10:45:37Z")
        records = [
            ("2027-01-01T10:22:58Z", displayed(running(), "2027-01-01T10:22:56.268767Z")),
            ("2027-01-01T10:26:32Z", displayed(clean(), "2027-01-01T10:26:32.278190Z")),
            ("2027-01-01T10:45:52Z", displayed(running(), "2027-01-01T10:45:50.417204Z", True)),
            ("2027-01-01T10:48:29Z", displayed(clean(), "2027-01-01T10:48:28.918234Z", True)),
        ]
        self.history(records)
        return records

    def read(self, path, *args):
        if path == guard.ROOT + "/git/ref/heads/main":
            return dict(object=dict(sha=MAIN))
        if path == guard.ROOT + "/pulls/4":
            return self.pr
        if path == guard.ROOT + "/issues/4/comments?per_page=100":
            return self.comments
        if path == guard.ROOT + "/issues/4/timeline?per_page=100":
            if self.override_events is not None:
                return self.override_events
            ordinary = [dict(c, event="commented") for c in self.comments
                        if c is not self.c and c.get("node_id") != "IC_req"]
            summary = deepcopy(dict(self.c, event="commented", actor=self.c["user"].copy()))
            # Editing an existing summary never moves its creation event.
            events = self.timeline + ordinary
            index = next((i for i, e in enumerate(events)
                          if e.get("created_at", "") > summary["created_at"]), len(events))
            return events[:index] + [summary] + events[index:]
        self.assertEqual((path, *args[:-1]), ("graphql", "-f", "query=" + guard.QUERY, "-f"))
        self.assertTrue(args[-1].startswith("id="))
        return dict(data=dict(node=self.nodes[args[-1][3:]]))

    def observe(self):
        return guard.observe(self.read, 4, HEAD, MAIN)

    def test_exact_review(self):
        self.assertEqual(self.observe(), (8238626603, self.c["updated_at"]))
        self.node.update(lastEditedAt=None, editor=None)
        self.c.update(created_at=self.c["updated_at"])
        self.node.update(createdAt=self.c["created_at"])
        self.history([])
        self.observe()
        guard.summary(body(security=clean()), HEAD)

    def test_review_channels(self):
        for change in (dict(status="running"), dict(commit_sha=MAIN), dict(commit_sha=HEAD[:10]),
                       dict(has_any_findings=True), dict(has_unresolved_findings=True),
                       dict(has_any_findings=0), dict(has_unresolved_findings=None),
                       dict(status="skipped"), dict(extra=False)):
            for kind in ("code", "security"):
                with self.subTest(kind=kind, change=change), self.assertRaises(ValueError):
                    guard.summary(body(**{kind: {**clean(), **change}}), HEAD)

    def test_missing_ambiguous_or_malformed(self):
        for content in ("clean", body() + body(), body().replace("v1", "v2"),
                        body().replace('"status":', '"status": "pending", "status":'),
                        body(code=dict.fromkeys(clean())), body(security={}), body(code={})):
            with self.assertRaises(ValueError):
                guard.summary(content, HEAD)
        for comments in ([], self.comments * 2, self.comments + [dict(id=i+100, body="x") for i in range(98)]):
            self.comments = comments
            with self.assertRaises(ValueError):
                self.observe()

    def test_authentication(self):
        for obj, key, wrong in (
            (self.c["user"], "id", 1), (self.c["user"], "type", "User"),
            (self.c["performed_via_github_app"], "id", 15368),
            (self.node, "id", "IC_other"), (self.node, "isMinimized", True),
            (self.node, "editor", None), (self.node, "editor", dict(login="author", databaseId=7)),
            (self.node, "updatedAt", "other"), (self.node, "body", body() + "edit"),
            (self.pr, "number", 4.0), (self.pr["user"], "id", None),
            (self.pr["head"], "ref", ""), (self.pr["head"]["repo"], "id", 1514908880.0),
            (self.pr, "draft", True), (self.pr, "state", "closed"),
            (self.pr["user"], "id", guard.BOT), (self.pr["head"], "sha", MAIN),
            (self.pr["base"], "sha", HEAD), (self.pr["base"], "ref", "other"),
            (self.pr["head"]["repo"], "id", 123)):
            with self.subTest(key=key), patch.dict(obj, {key: wrong}), self.assertRaises(ValueError):
                self.observe()

    def test_malformed_or_backwards_time(self):
        for value in ("garbage", "2026-02-31T12:00:00Z", "2025-01-01T00:00:00Z"):
            self.c["updated_at"] = value
            self.node.update(lastEditedAt=value, updatedAt=value)
            with self.assertRaises(ValueError):
                self.observe()

    def test_changed_during_read(self):
        def read(path, *args):
            if path == "graphql":
                self.pr["head"]["sha"] = "c" * 40
            return self.read(path, *args)
        with self.assertRaises(ValueError):
            guard.observe(read, 4, HEAD, MAIN)

    def test_live_base_changed_despite_pr_metadata(self):
        def read(path, *args):
            if path.endswith("/git/ref/heads/main"):
                return dict(object=dict(sha="c" * 40))
            return self.read(path, *args)
        with self.assertRaises(ValueError):
            guard.observe(read, 4, HEAD, MAIN)

    def test_no_fallback(self):
        with patch.object(guard, "api", side_effect=OSError), patch.object(sys, "stderr"):
            self.assertEqual(guard.main(["4", HEAD, MAIN]), 1)
            self.assertEqual(guard.main(["4", HEAD[:10], MAIN]), 1)

    def test_publication_is_separate_from_object_and_display_time(self):
        # A later object update cannot move the completion anchor, by any amount.
        self.ready.update(created_at="2027-01-01T03:20:38Z")
        self.history([("2027-01-01T03:20:49Z", body(running())),
                      ("2027-01-01T03:25:35Z", displayed(clean(), "2027-01-01T03:25:35.196288Z"))])
        for updated in ("2027-01-01T03:25:35Z", "2027-01-01T03:25:36Z", "2027-01-01T03:35:12Z"):
            self.c["updated_at"] = self.node["updatedAt"] = updated
            result = guard.diagnose(self.read, 4, HEAD, MAIN)
            self.assertEqual(result["last_edited_at"], "2027-01-01T03:25:35Z")
            self.assertEqual(result["completed_at"], "2027-01-01T03:25:35Z")
            self.assertEqual(result["separate_update"], updated != result["completed_at"])
            self.assertEqual(result["displayed_at"]["code_review"], "2027-01-01T03:25:35.196288Z")
            self.assertEqual(self.observe(), (self.c["id"], updated))

    def test_clocks_cannot_disagree_even_by_one_second(self):
        for obj, key, wrong in (
            (self.node, "createdAt", "2026-01-01T00:00:01Z"),
            (self.c, "created_at", "2026-01-01T00:00:01Z"),
            (self.node, "updatedAt", "2026-01-01T00:01:01Z"),
            (self.c, "updated_at", "2026-01-01T00:01:01Z"),
            (self.node, "lastEditedAt", "2026-01-01T00:00:59Z"),
            (self.edits[-1], "editedAt", "2026-01-01T00:00:01Z"),
            (self.edits[0], "editedAt", "2026-01-01T00:00:59Z"),
            (self.ready, "created_at", self.c["created_at"]),
        ):
            with self.subTest(key=key), patch.dict(obj, {key: wrong}), self.assertRaises(ValueError):
                self.observe()
        self.node["updatedAt"] = self.c["updated_at"] = "2026-01-01T00:00:59Z"
        with self.assertRaises(ValueError):
            self.observe()

    def test_display_is_optional_but_cannot_contradict_the_record(self):
        stamp = "2026-01-01T00:00:59.124Z"
        good = displayed(clean(), stamp)
        for text in (good.replace(stamp, "2026-01-01T00:01:01Z"), good.replace(stamp, "yesterday"),
                     good.replace(stamp, "2026-01-01T00:00:59.1234567Z"),
                     good.replace(stamp, "2026-01-01T00:00:59Z", 1),
                     good.replace("\x60" + HEAD[:7], "\x600123456"), good.replace("Completed", "Running"),
                     good.replace("Draft marked ready", "Manual request")):
            self.history([("2026-01-01T00:00:00Z", body(running())), ("2026-01-01T00:01:00Z", text)])
            with self.assertRaises(ValueError):
                self.observe()

    def test_visible_review_row_cannot_drop_the_clock(self):
        stamp = "2026-01-01T00:00:59.124Z"
        good = displayed(clean(), stamp)
        for label in ("Code Review", "Security Review"):
            row = f"| **{label}** | **Running** | `{MAIN[:7]}` | Manual request |"
            for base in (body(), good):
                self.history([(self.c["created_at"], body(running())), (self.c["updated_at"], base + "\n" + row)])
                with self.subTest(row=row), self.assertRaises(ValueError):
                    self.observe()

    def test_complete_unredacted_history_and_pr_identity(self):
        history = self.node["userContentEdits"]
        for obj, key, wrong in (
            (self.c, "issue_url", self.c["issue_url"] + "0"), (self.node, "fullDatabaseId", self.c["id"]),
            (self.node, "fullDatabaseId", "11"), (self.node, "includesCreatedEdit", False),
            (self.node["pullRequest"], "number", 3), (self.node["pullRequest"], "id", "other"),
            (self.node["pullRequest"], "headRefOid", MAIN), (self.node["pullRequest"], "baseRefOid", HEAD),
            (self.node["pullRequest"], "state", "MERGED"), (self.node["pullRequest"], "isDraft", True),
            (self.node["repository"], "databaseId", 1), (self.node["repository"], "nameWithOwner", "x/y"),
            (self.node["author"], "__typename", "User"), (self.node["editor"], "id", "another"),
            (self.edits[-1]["editor"], "databaseId", 7), (self.edits[0], "editor", None),
            (self.edits[0], "id", self.edits[-1]["id"]), (self.edits[-1], "id", ""),
            (self.edits[-1], "deletedAt", self.c["updated_at"]), (self.edits[0], "deletedBy", {}),
            (self.edits[0], "diff", body() + " "), (self.edits[1], "diff", None),
            (self.edits[1], "diff", "-old\n+new"), (history, "totalCount", 3),
            (history, "totalCount", 2.0), (history, "nodes", list(reversed(self.edits))),
            (history["pageInfo"], "hasPreviousPage", True), (history["pageInfo"], "hasNextPage", True),
        ):
            with self.subTest(key=key), patch.dict(obj, {key: wrong}), self.assertRaises(ValueError):
                self.observe()

    def test_live_captured_twice_and_no_vote_on_disagreement(self):
        seen = []

        def read(path, *args):
            seen.append(path)
            return self.read(path, *args)

        self.assertEqual(guard.observe(read, 4, HEAD, MAIN), (self.c["id"], self.c["updated_at"]))
        self.assertEqual(seen[:len(seen)//2], seen[len(seen)//2:])
        self.assertEqual(seen.count("graphql"), 2)
        self.assertEqual(seen.count(guard.ROOT + "/pulls/4"), 4)
        self.assertEqual(seen.count(guard.ROOT + "/git/ref/heads/main"), 4)
        for obj, key, change in (
            (self.edits[0], "id", "different"), (self.edits[-1], "diff", body(running()) + " revised"),
            (self.node, "isMinimized", True), (self.ready, "id", 52),
            (self.c["performed_via_github_app"], "id", 15368),
        ):
            def drift(path, *args):
                if path.endswith("comments?per_page=100") and seen.count("graphql") == 1:
                    obj[key] = change
                return read(path, *args)
            seen.clear()
            with self.subTest(key=key), patch.dict(obj), self.assertRaises(ValueError):
                guard.observe(drift, 4, HEAD, MAIN)

    def test_recovery_requires_new_exact_generation_and_one_trigger(self):
        records = self.recovery()
        result = guard.diagnose(self.read, 4, HEAD, MAIN, request_id=77)
        self.assertEqual((result["trigger"], result["trigger_id"], result["completed_at"]),
                         ("request", 77, "2027-01-01T10:48:29Z"))
        with self.assertRaises(ValueError):
            guard.diagnose(self.read, 4, HEAD, MAIN, request_id=78)
        for subset in (records[:2], records[:3], records[:2] + records[3:],
                       records[:3] + [(records[-1][0], records[1][1])],
                       records + [("2027-01-01T10:48:30Z", records[-1][1])]):
            self.history(subset)
            with self.assertRaises(ValueError):
                self.observe()
        self.history(records)
        self.timeline.append(self.timeline[-1])
        with self.assertRaises(ValueError):
            self.observe()

    def test_timeline_summary_must_match_once(self):
        events = self.read(guard.ROOT + "/issues/4/timeline?per_page=100")
        self.override_events = events
        self.observe()
        event = events[-1]
        for obj, key, wrong in (
            (event, "id", 1), (event, "node_id", "IC_previous"), (event, "body", body() + " "),
            (event, "created_at", self.c["updated_at"]), (event, "updated_at", self.c["created_at"]),
            (event["actor"], "id", 7), (event["user"], "id", 99),
            (event["performed_via_github_app"], "id", 15368), (event["actor"], "type", "User"),
            (event["actor"], "node_id", "wrong"), (event, "minimized", True),
            (event, "issue_url", "https://api.github.com/repos/other/project/issues/4"),
        ):
            with self.subTest(key=key), patch.dict(obj, {key: wrong}), self.assertRaises(ValueError):
                self.observe()
        for other in (events[:-1], events + [event], events + [dict(event, id=900, body=body(running()))]):
            self.override_events = other
            with self.assertRaises(ValueError):
                self.observe()

    def test_summary_creation_order_and_reused_comment(self):
        events = self.read(guard.ROOT + "/issues/4/timeline?per_page=100")
        self.override_events = [events[-1], *events[:-1]]
        with self.assertRaises(ValueError):
            self.observe()
        self.override_events = None
        self.recovery()
        events = self.read(guard.ROOT + "/issues/4/timeline?per_page=100")
        # A single summary predates the recovery request. Only the new
        # running and completed versions can satisfy the new generation.
        self.assertEqual(events[2]["id"], self.c["id"])
        self.assertEqual(events[3]["id"], self.timeline[-1]["id"])
        self.observe()
        self.override_events = [*events[:2], events[3], events[2], *events[4:]]
        with self.assertRaises(ValueError):
            self.observe()

    def test_duplicate_or_missing_timeline_request_cannot_hide_behind_text(self):
        self.recovery()
        events = self.read(guard.ROOT + "/issues/4/timeline?per_page=100")
        request = self.timeline[-1]
        duplicate = dict(request, body="ordinary discussion")
        for history in ([duplicate, *events], [duplicate if e is request else e for e in events],
                        [e for e in events if e is not request]):
            self.override_events = history
            with self.assertRaises(ValueError):
                self.observe()

    def test_preserve_prior_ready_event_identity_and_reject_replay(self):
        previous = dict(self.ready, id=43, created_at="2025-12-30T00:00:00Z")
        self.timeline.insert(0, previous)
        self.observe()
        for change in (dict(id=self.ready["id"]), dict(actor={"id": None}),
                       dict(created_at="invalid"), dict(actor="invalid")):
            with self.subTest(change=change), patch.dict(previous, change), self.assertRaises(ValueError):
                self.observe()

    def test_second_read_cannot_reselect_the_same_trigger_from_different_history(self):
        observed = []
        def drift(path, *args):
            result = self.read(path, *args)
            if path.endswith("timeline?per_page=100"):
                observed.append(path)
                if len(observed) == 2:
                    result.insert(0, dict(event="committed", sha=MAIN))
            return result
        with self.assertRaises(ValueError):
            guard.observe(drift, 4, HEAD, MAIN)
        self.assertEqual(len(observed), 2)

    def test_interrupted_request_missing_mutated_hidden_or_replayed(self):
        self.recovery()
        req, graph = self.comments[-1], self.nodes["IC_req"]
        for obj, key, value in ((req, "body", "@codex review"), (graph, "body", "other"),
                                (graph, "isMinimized", True), (graph, "lastEditedAt", graph["updatedAt"]),
                                (graph["author"], "databaseId", guard.BOT), (req["user"], "id", 999),
                                (self.timeline[-1], "created_at", "2027-01-01T10:46:00Z")):
            with self.subTest(key=key), patch.dict(obj, {key: value}), self.assertRaises(ValueError):
                self.observe()
        self.comments.pop()
        with self.assertRaises(ValueError):
            self.observe()
        self.timeline.pop()
        with self.assertRaises(ValueError):
            guard.diagnose(self.read, 4, HEAD, MAIN, request_id=77)

    def test_manual_legacy_trigger_and_fresh_head_only(self):
        self.timeline.pop()
        self.request("2025-12-31T23:59:50Z", "@codex final review")
        self.observe()
        for event in (dict(event="committed", sha=MAIN), dict(event="committed", sha=HEAD),
                      dict(event="head_ref_force_pushed"), dict(event="comment_deleted"),
                      dict(event="converted_to_draft"), dict(event="base_ref_changed")):
            self.timeline.append(event)
            with self.assertRaises(ValueError):
                self.observe()
            self.timeline.pop()
        self.timeline += [dict(event="renamed")] * (100 - len(self.timeline))
        with self.assertRaises(ValueError):
            self.observe()

    def test_active_security_must_also_finish_without_findings_on_this_revision(self):
        first = ("2026-01-01T00:00:00Z", body(running(), running()))
        code = ("2026-01-01T00:00:30Z", body(clean(), running()))
        end = "2026-01-01T00:01:00Z"
        self.history([first, code, (end, body(clean(), clean()))])
        self.observe()
        for channel in (None, running(), dict(clean(), commit_sha=MAIN), dict(clean(), has_any_findings=True)):
            self.history([first, code, (end, body(clean(), channel))])
            with self.assertRaises(ValueError):
                self.observe()

    def test_fractional_seconds_keep_full_precision_on_supported_python(self):
        second = guard.timestamp("2026-01-01T00:00:00Z")
        for digits, micros in (("", 0), (".7", 700000), (".09", 90000), (".000001", 1), (".999999", 999999)):
            self.assertEqual(guard.display_time(f"2026-01-01T00:00:00{digits}Z"), (second, micros))
        self.assertLess(guard.display_time("2026-01-01T00:00:00.1234Z"),
                        guard.display_time("2026-01-01T00:00:00.123401Z"))

    def test_unaccounted_security_request_blocks_a_clean_summary(self):
        self.comments.append(dict(id=92, body='Comment "@codex review" or "@codex security review".'))
        self.observe()
        self.request("2026-01-01T00:02:00Z", "@codex security review")
        with self.assertRaises(ValueError):
            self.observe()

    def test_intermediate_display_time_cannot_reverse_or_supply_freshness(self):
        for start, finish in (("2026-01-01T00:00:00.900Z", "2026-01-01T00:00:00.100Z"),
                              ("2025-12-31T23:59:49.001Z", "2026-01-01T00:01:00Z")):
            self.history([("2026-01-01T00:00:00Z", displayed(running(), start)),
                          ("2026-01-01T00:01:00Z", displayed(clean(), finish))])
            with self.assertRaises(ValueError):
                self.observe()
        self.node["updatedAt"] = self.c["updated_at"] = "2026-01-01T00:01:20Z"
        self.ready.update(created_at="2026-01-01T00:01:10Z")
        with self.assertRaises(ValueError):
            self.observe()

    def test_two_cycles_on_one_trigger_do_not_count_as_recovery(self):
        self.history([("2026-01-01T00:00:00Z", body(running())), ("2026-01-01T00:01:00Z", body()),
                      ("2026-01-01T00:02:00Z", body(running())), ("2026-01-01T00:03:00Z", body())])
        with self.assertRaises(ValueError):
            self.observe()
        self.request("2026-01-01T00:04:00Z")
        with self.assertRaises(ValueError):
            self.observe()

    def test_edited_or_unbound_follow_up_cannot_reuse_clean_result(self):
        for command in ("@codex final review", "Please @codex review", f"@codex review\n\n{MAIN} {HEAD}",
                        f"@codex review\n\n{HEAD[:8]} {MAIN}", f"@codex review\n\n{HEAD} {MAIN}"):
            self.request("2026-01-01T00:02:00Z", command)
            with self.assertRaises(ValueError):
                self.observe()
            self.comments.pop()
            self.timeline.pop()
        self.history([("2026-01-01T00:00:00Z", body(dict(running(), commit_sha=MAIN))),
                      ("2026-01-01T00:01:00Z", body())])
        with self.assertRaises(ValueError):
            self.observe()

    def test_observe_cannot_mix_distinct_clean_captures_or_cross_a_ref_change(self):
        for drift in ("update", "head", "trigger", "base", "editor"):
            calls = []
            def read(path, *args):
                if path.endswith("comments?per_page=100"):
                    calls.append(path)
                    if len(calls) == 2:
                        if drift == "update":
                            self.node["updatedAt"] = self.c["updated_at"] = "2026-01-01T00:01:01Z"
                        elif drift == "trigger":
                            self.ready["created_at"] = "2025-12-31T23:59:49Z"
                        elif drift == "editor":
                            self.edits[-1]["editor"]["login"] = "author"
                        else:
                            self.pr[drift]["sha"] = "d" * 40
                return self.read(path, *args)
            with self.subTest(drift=drift), patch.dict(self.node), patch.dict(self.c), patch.dict(self.ready), \
                    patch.dict(self.pr["head"]), patch.dict(self.pr["base"]), patch.dict(self.edits[-1]["editor"]), \
                    self.assertRaises(ValueError):
                guard.observe(read, 4, HEAD, MAIN)

    def test_unedited_path_requires_pristine_fresh_creation(self):
        self.node.update(lastEditedAt=None, editor=None, createdAt=self.c["updated_at"])
        self.c.update(created_at=self.c["updated_at"])
        self.history([])
        result = guard.diagnose(self.read, 4, HEAD, MAIN)
        self.assertEqual(result["completed_at"], self.c["created_at"])
        self.assertIsNone(result["last_edited_at"])
        for obj, change in ((self.node, dict(includesCreatedEdit=True)), (self.node, dict(editor=self.node["author"])),
                            (self.ready, dict(created_at=self.c["created_at"])),
                            (self.node["userContentEdits"], dict(nodes=[{}], totalCount=1))):
            with patch.dict(obj, change), self.assertRaises(ValueError):
                self.observe()
        self.node["updatedAt"] = self.c["updated_at"] = "2026-01-01T00:01:01Z"
        with self.assertRaises(ValueError):
            self.observe()

    def test_partial_graphql_or_interrupted_second_pass_emits_nothing(self):
        for fail in ("partial", "offline", "missing"):
            calls = []
            def read(path, *args):
                result = self.read(path, *args)
                if path == "graphql":
                    calls.append(path)
                    if len(calls) == 2:
                        if fail == "offline":
                            raise OSError("network")
                        if fail == "missing":
                            return {}
                        return result | {"errors": [{"message": "partial data"}]}
                return result
            out = StringIO()
            with patch.object(guard, "api", side_effect=read), patch.object(sys, "stdout", out), \
                    patch.object(sys, "stderr"):
                self.assertEqual(guard.main(["4", HEAD, MAIN]), 1)
            self.assertEqual(len(calls), 2)
            self.assertFalse(out.getvalue())

    def test_original_cli_round_trip_over_offline_json_only(self):
        def fake_gh(argv, **kwargs):
            self.assertEqual(argv[:4], ["gh", "api", "--hostname", "github.com"])
            self.assertEqual(kwargs["stdin"], guard.subprocess.DEVNULL)
            self.assertTrue(kwargs["check"])
            result = self.read(*argv[4:])
            return guard.subprocess.CompletedProcess(argv, 0, stdout=json.dumps(result).encode())
        out = StringIO()
        with patch.object(guard.subprocess, "run", side_effect=fake_gh), patch.object(sys, "stdout", out):
            self.assertEqual(guard.main(["4", HEAD, MAIN]), 0)
        record = json.loads(out.getvalue())
        old_keys = dict(diagnostic_only=True, pr=4, head=HEAD, base=MAIN, comment=self.c["id"],
                        updated_at=self.c["updated_at"])
        self.assertEqual({key: record[key] for key in old_keys}, old_keys)
        with self.assertRaises(ValueError):
            guard.parse('{"data": {}, "data": {}}')

    def test_cli_retains_update_and_distinguishes_completion(self):
        self.recovery()
        out = StringIO()
        with patch.object(guard, "api", side_effect=self.read), patch.object(sys, "stdout", out):
            self.assertEqual(guard.main(["4", HEAD, MAIN, "--request-id", "77"]), 0)
        record = json.loads(out.getvalue())
        self.assertTrue(record["diagnostic_only"])
        self.assertEqual(record["updated_at"], self.c["updated_at"])
        self.assertEqual(record["completed_at"], self.node["lastEditedAt"])
        self.assertEqual(record["displayed_at"]["code_review"], "2027-01-01T10:48:28.918234Z")
        for extra in (["--request-id", "7"], ["--request-id", "0"], ["--force", "77"]):
            out = StringIO()
            with patch.object(guard, "api", side_effect=self.read), patch.object(sys, "stdout", out), \
                    patch.object(sys, "stderr"):
                self.assertEqual(guard.main(["4", HEAD, MAIN, *extra]), 1)
            self.assertFalse(out.getvalue())


if __name__ == "__main__":
    unittest.main()
