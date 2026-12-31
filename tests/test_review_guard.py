"""The offline test suite never calls GitHub or accepts a review to run."""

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


class ReviewGuardTests(unittest.TestCase):
    def setUp(self):
        repo = dict(full_name="linura-org/linura-verify", id=1514908880)
        self.pr = dict(number=4, draft=False, state="open", user=dict(id=7),
                       head=dict(sha=HEAD, repo=repo, ref="feature"),
                       base=dict(sha=MAIN, repo=repo, ref="main"))
        user = dict(login="chatgpt-codex-connector[bot]", type="Bot", id=199175422)
        author = dict(login="chatgpt-codex-connector", databaseId=199175422)
        now = "2026-01-01T00:01:00Z"
        self.c = dict(id=8238626603, node_id="IC_xyz", body=body(), user=user, updated_at=now,
                      created_at="2026-01-01T00:00:00Z", performed_via_github_app=dict(id=1144995))
        self.node = dict(id="IC_xyz", body=body(), isMinimized=False, author=author,
                         editor=author, updatedAt=now, lastEditedAt=now)
        self.comments = [dict(body="ordinary discussion"), self.c]

    def read(self, path, *args):
        if path == guard.ROOT + "/git/ref/heads/main":
            return dict(object=dict(sha=MAIN))
        if path == guard.ROOT + "/pulls/4":
            return self.pr
        if path == guard.ROOT + "/issues/4/comments?per_page=100":
            return self.comments
        self.assertEqual((path, *args), ("graphql", "-f", "query=" + guard.QUERY, "-f", "id=IC_xyz"))
        return dict(data=dict(node=self.node))

    def observe(self):
        return guard.observe(self.read, 4, HEAD, MAIN)

    def test_exact_review(self):
        self.assertEqual(self.observe(), (8238626603, self.c["updated_at"]))
        self.node.update(lastEditedAt=None, editor=None)
        self.c.update(created_at=self.c["updated_at"])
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
        for comments in ([], self.comments * 2, self.comments + [dict(body="x")] * 98):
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
