"""Offline tests for sending chat messages: understanding the request, finding the person, never sending by itself."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi-server"))
import send  # noqa: E402

ENV = {"ROCKETCHAT_URL": "https://chat.example", "ROCKETCHAT_USER_ID": "ME1", "ROCKETCHAT_TOKEN": "t"}


class SendTest(unittest.TestCase):
    def setUp(self):
        send._subs_cache[:] = [0.0, []]   # no cached rooms between tests
    def test_parse(self):
        cases = {
            "send sam: hello, test from AI": ("sam", "hello, test from AI"),
            "send message to sam: build is ready": ("sam", "build is ready"),
            "please send a message to Sam on chat that the PR is merged": ("Sam", "the PR is merged"),
            "tell sam that lunch is at 1": ("sam", "lunch is at 1"),
            "send hi to sam": ("sam", "hi"),
            "send hello how are you to sam on chat": ("sam", "hello how are you"),
            "send message to sam": ("sam", ""),
            "dm @sam.parker test": ("sam.parker", "test"),
            "sent to Priya Mehta: test AI edge lab": ("Priya Mehta", "test AI edge lab"),
            "send Priya M on chat: hi": ("Priya M", "hi"),
        }
        for text, (to, body) in cases.items():
            self.assertEqual(send.parse(text)[1:], (to, body), text)
        for text in ("tell me about the robot", "write a poem about rain", "what is the minimum password length?",
                     "write an email to HR", "send"):
            self.assertIsNone(send.parse(text), text)

    def test_people_prefers_your_dm_contacts(self):
        subs = {"update": [{"t": "d", "name": "sam.shaw", "fname": "Sam Shah"},
                           {"t": "d", "name": "a, sam.x", "fname": "Ana, Sam X"},   # group DM: skipped
                           {"t": "c", "name": "sam-team"}]}                          # channel: skipped
        auto = {"items": [{"_id": "U2", "username": "sam.parker", "name": "Sam Parker"},
                          {"_id": "ME1", "username": "me", "name": "Sam Me"}]}       # yourself: skipped
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send.today, "_rc_get", side_effect=lambda p, q=None: subs if p == "subscriptions.get" else auto):
            got = send.people("sam")
        self.assertEqual(sorted(p["username"] for p in got), ["sam.parker", "sam.shaw"])
        subs["update"].append({"t": "d", "name": "priya.m", "fname": "Priya Mehta"})
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send.today, "_rc_get", side_effect=lambda p, q=None: subs if p == "subscriptions.get" else {"items": []}):
            self.assertEqual([p["username"] for p in send.people("Priya Mehta")], ["priya.m"])
            self.assertEqual([p["username"] for p in send.people("priya m")], ["priya.m"])

    def test_draft_never_sends(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send, "people", return_value=[{"username": "sam", "name": "Sam"}]), \
             mock.patch.object(send, "_rc_post") as post:
            d = send.draft("send sam: hi")
            self.assertEqual((d["text"], d["to"][0]["username"]), ("hi", "sam"))
            self.assertIn("What should I send", send.draft("send message to sam")["error"])
            self.assertEqual(send.draft("what is 2+2?"), {"match": False})
            post.assert_not_called()
        with mock.patch.object(send, "people", return_value=[]), mock.patch.dict(os.environ, ENV):
            self.assertEqual(send.draft("tell nobodyx that hi"), {"match": False})   # maybe just a question
            self.assertIn("No one called", send.draft("send nobodyx: hi")["error"])

    def test_exact_name_beats_prefix_and_bots(self):
        subs = {"update": [{"t": "d", "name": "devops.bot", "fname": "devops.bot"},
                           {"t": "d", "name": "devang.s", "fname": "Devang Shah"},
                           {"t": "d", "name": "dev.ross", "fname": "Dev Ross"}]}
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send.today, "_rc_get", side_effect=lambda p, q=None: subs if p == "subscriptions.get" else {"items": []}):
            self.assertEqual([p["username"] for p in send.people("dev")], ["dev.ross", "devang.s", "devops.bot"])
        self.assertIsNone(send.parse("ping dev and ask whether the page is fixed"))   # left to the AI

    def test_ai_understands_other_wording(self):
        subs = {"update": [{"t": "d", "name": "priya.m", "fname": "Priya Mehta"}]}
        fake_ai = lambda msgs, model=None: '{"send": true, "to": "priya", "text": "Is the PR merged?"}'
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send.today, "_rc_get", side_effect=lambda p, q=None: subs if p == "subscriptions.get" else {"items": []}):
            d = send.draft("ask priya if the PR is merged", ai=fake_ai)
            self.assertEqual((d["to"][0]["username"], d["text"], d["by_ai"]), ("priya.m", "Is the PR merged?", True))
            # no contact named, or no message verb → the model is never asked (normal questions stay fast)
            boom = mock.Mock(side_effect=AssertionError("model should not run"))
            self.assertEqual(send.draft("ask the docs about error E04", ai=boom), {"match": False})
            self.assertEqual(send.draft("who is priya?", ai=boom), {"match": False})
            self.assertEqual(send.draft("did priya reply about the PR?", ai=boom), {"match": False})
            # the model says no, returns junk, or invents a name → treated as a normal question
            for out in ('{"send": false}', "not json", '{"send": true, "to": "Rahul", "text": "hi"}'):
                self.assertEqual(send.draft("remind priya about it", ai=lambda m, model=None: out), {"match": False}, out)

    def test_send_posts_one_direct_message(self):
        with mock.patch.dict(os.environ, ENV), \
             mock.patch.object(send, "_rc_post", return_value={"success": True, "message": {"rid": "R1"}}) as post:
            r = send.send("sam", " hi ")
        post.assert_called_once_with("chat.postMessage", {"channel": "@sam", "text": "hi"})
        self.assertEqual(r["url"], "https://chat.example/direct/R1")
        with mock.patch.dict(os.environ, ENV), self.assertRaises(ValueError):
            send.send("#general bad", "hi")


if __name__ == "__main__":
    unittest.main()
