import unittest
from modules.healthcheck import collect_health

class HealthcheckTests(unittest.TestCase):
    def test_healthcheck_returns_valid_status_rows(self):
        rows = collect_health()
        self.assertTrue(rows)
        for status, label, detail in rows:
            self.assertIn(status, {"PASS", "WARN", "BLOCKED"})
            self.assertTrue(label)
            self.assertTrue(detail)

    def test_manual_linkedin_workflow_is_reported(self):
        rows = collect_health()
        check = [row for row in rows if row[1] == "LinkedIn workflow"]
        self.assertEqual(len(check), 1)
        self.assertIn("no scraping", check[0][2].lower())

    def test_public_contact_guard_is_reported(self):
        rows = collect_health()
        check = [row for row in rows if row[1] == "Public-contact guard"]
        self.assertEqual(len(check), 1)
        self.assertEqual(check[0][0], "PASS")

    def test_demo_profile_guard_is_reported(self):
        rows = collect_health()
        demo = [row for row in rows if row[1] == "Fictional demo profile guard"]
        self.assertEqual(len(demo), 1)
        self.assertEqual(demo[0][0], "PASS")

if __name__ == "__main__":
    unittest.main()
