import tempfile
import unittest
from pathlib import Path

from modules.env_loader import load_env, migrate_employment_types_setting


class EnvMigrationTests(unittest.TestCase):
    def test_expands_old_c2c_only_setting_and_preserves_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text(
                "GMAIL_EMAIL=person@example.com\n"
                "GMAIL_APP_PASSWORD=keep-this-secret\n"
                "ACCEPTED_EMPLOYMENT_TYPES=C2C\n",
                encoding="utf-8",
            )
            self.assertTrue(migrate_employment_types_setting(env))
            result = env.read_text(encoding="utf-8")
            self.assertIn("GMAIL_EMAIL=person@example.com", result)
            self.assertIn("GMAIL_APP_PASSWORD=keep-this-secret", result)
            self.assertIn("ACCEPTED_EMPLOYMENT_TYPES=C2C,W2,FULL_TIME,CONTRACT", result)

    def test_appends_setting_when_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("GMAIL_EMAIL=person@example.com\n", encoding="utf-8")
            self.assertTrue(migrate_employment_types_setting(env))
            self.assertIn("ACCEPTED_EMPLOYMENT_TYPES=C2C,W2,FULL_TIME,CONTRACT", env.read_text(encoding="utf-8"))

    def test_second_run_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("ACCEPTED_EMPLOYMENT_TYPES=C2C,W2,FULL_TIME,CONTRACT\n", encoding="utf-8")
            self.assertFalse(migrate_employment_types_setting(env))

    def test_preserves_an_existing_custom_non_c2c_only_list(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            original = "ACCEPTED_EMPLOYMENT_TYPES=W2,CONTRACT\n"
            env.write_text(original, encoding="utf-8")
            self.assertFalse(migrate_employment_types_setting(env))
            self.assertEqual(env.read_text(encoding="utf-8"), original)

    def test_missing_file_is_not_created(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            self.assertFalse(migrate_employment_types_setting(env))
            self.assertFalse(env.exists())

    def test_load_env_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("GEMINI_MODEL=test-model\n", encoding="utf-8-sig")
            import os
            old = os.environ.pop("GEMINI_MODEL", None)
            try:
                load_env(env)
                self.assertEqual(os.environ.get("GEMINI_MODEL"), "test-model")
            finally:
                os.environ.pop("GEMINI_MODEL", None)
                if old is not None:
                    os.environ["GEMINI_MODEL"] = old


if __name__ == "__main__":
    unittest.main()


class EnvRobustnessTests(unittest.TestCase):
    def _load(self, data: bytes, **pre):
        import os
        keys = ("GMAIL_EMAIL", "GMAIL_APP_PASSWORD")
        old = {k: os.environ.pop(k, None) for k in keys}
        os.environ.update(pre)
        try:
            with tempfile.TemporaryDirectory() as folder:
                env = Path(folder) / ".env"
                env.write_bytes(data)
                load_env(env)
            return {k: os.environ.get(k) for k in keys}
        finally:
            for k in keys:
                os.environ.pop(k, None)
                if old[k] is not None:
                    os.environ[k] = old[k]

    def test_utf16_file_is_read(self):
        data = "GMAIL_EMAIL=a@gmail.com\nGMAIL_APP_PASSWORD=abcd efgh ijkl mnop\n".encode("utf-16")
        got = self._load(data)
        self.assertEqual(got["GMAIL_EMAIL"], "a@gmail.com")
        self.assertEqual(got["GMAIL_APP_PASSWORD"], "abcd efgh ijkl mnop")

    def test_empty_existing_variable_does_not_block(self):
        got = self._load(b"GMAIL_EMAIL=a@gmail.com\n", GMAIL_EMAIL="")
        self.assertEqual(got["GMAIL_EMAIL"], "a@gmail.com")

    def test_comments_quotes_export(self):
        got = self._load(b'export GMAIL_EMAIL="a@gmail.com"  # mine\n# x\nGMAIL_APP_PASSWORD=abcd efgh ijkl mnop # note\n')
        self.assertEqual(got["GMAIL_EMAIL"], "a@gmail.com")
        self.assertEqual(got["GMAIL_APP_PASSWORD"], "abcd efgh ijkl mnop")
