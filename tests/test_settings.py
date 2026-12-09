"""Connections window: .env is written safely, secrets never go back to the browser."""
import os, subprocess, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi-server"))
import settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); self.env = os.path.join(self.d.name, ".env")
        with open(self.env, "w") as f:
            f.write("# my settings\nMODEL=qwen3:1.7b\nIMAP_HOST=\nROCKETCHAT_URL=https://old.example\n")
        self.p = mock.patch.object(settings, "ENV_FILE", self.env); self.p.start()
        self.e = mock.patch.dict(os.environ, {}, clear=False); self.e.start()
        for k in settings.KEYS:
            os.environ.pop(k, None)

    def tearDown(self):
        self.p.stop(); self.e.stop(); self.d.cleanup()

    def test_tricky_password_survives_the_shell_loader(self):
        pw = "a$b'c \"d\" $(echo expanded) `echo x` ok"   # must come back exactly, never run or expanded
        settings.write_env({"IMAP_PASSWORD": pw, "IMAP_HOST": "imappro.zoho.in"}, self.env)
        out = subprocess.run(["bash", "-c", f'source "{ROOT}/scripts/lib.sh" >/dev/null 2>&1; unset IMAP_PASSWORD; _load_env "{self.env}"; '
                              'printf %s "$IMAP_PASSWORD"'], capture_output=True, text=True,
                             env={"PATH": os.environ["PATH"]})
        self.assertEqual(out.stdout, pw)
        text = open(self.env).read()
        self.assertIn("# my settings\nMODEL=qwen3:1.7b\nIMAP_HOST='imappro.zoho.in'", text)   # other lines kept, in place
        self.assertEqual(oct(os.stat(self.env).st_mode & 0o777), "0o600")

    def test_secrets_are_never_shown_and_empty_keeps_them(self):
        settings.save("chat", {"ROCKETCHAT_URL": "https://chat.example", "ROCKETCHAT_USER_ID": "U1", "ROCKETCHAT_TOKEN": ""})
        self.assertFalse(settings.view()["chat"]["locked"])                 # token still missing: form may fill it
        settings.save("chat", {"ROCKETCHAT_URL": "https://chat.example", "ROCKETCHAT_USER_ID": "U1", "ROCKETCHAT_TOKEN": "s3cr'et9"})
        v = settings.view()["chat"]
        self.assertNotIn("s3cr", repr(v))
        self.assertEqual([f.get("saved") for f in v["fields"] if f["secret"]], [True])
        self.assertEqual(settings.env_file(self.env)["ROCKETCHAT_TOKEN"], "s3cr'et9")

    def test_env_file_wins_form_is_only_a_fallback(self):
        with open(self.env, "a") as f:
            f.write("IMAP_HOST=imappro.zoho.in\nIMAP_USER=me@x.example\nIMAP_PASSWORD='p w'\n")
        self.assertTrue(settings.view()["mail"]["locked"])
        self.assertFalse(settings.view()["notes"]["locked"])
        for call in (lambda: settings.save("mail", {"IMAP_HOST": "evil.example"}), lambda: settings.save("mail", {}, clear=True)):
            with self.assertRaises(ValueError):
                call()
        self.assertIn("IMAP_HOST=imappro.zoho.in", open(self.env).read())   # .env untouched
        settings.save("notes", {"TODAY_NOTES": "~/todo.md"})                 # missing section: form fills it

    def test_rejects_plain_http_for_chat_and_calendar(self):
        with self.assertRaises(ValueError):
            settings.save("chat", {"ROCKETCHAT_URL": "http://chat.example", "ROCKETCHAT_USER_ID": "U1",
                                   "ROCKETCHAT_TOKEN": "t"})
        with self.assertRaises(ValueError):
            settings.save("calendar", {"TODAY_ICS": "http://cal.example/private.ics"})
        settings.save("calendar", {"TODAY_ICS": "webcal://cal.example/private.ics"})  # = https

    def test_rejects_multiline_and_unknown(self):
        with self.assertRaises(ValueError):
            settings.save("mail", {"IMAP_HOST": "x\nMODEL=evil"})
        with self.assertRaises(ValueError):
            settings.save("MODEL", {})


if __name__ == "__main__":
    unittest.main()
