import unittest
from unittest.mock import patch
from modules.analytics import dashboard_metrics

class AnalyticsTests(unittest.TestCase):
    def test_terminal_dashboard_metrics(self):
        leads = [
            {"role": "Python Developer", "approved": "0", "email_sent_status": "pending", "timestamp": "2026-12-18T01:00:00"},
            {"role": "Python Developer", "approved": "1", "email_sent_status": "pending", "timestamp": "2026-12-18T02:00:00"},
        ]
        manual = [{"role": "Data Analyst", "timestamp": "2026-12-18T00:00:00"}]
        history = [
            {"email_sent_status": "sent", "replied": "1", "is_test": "0"},
            {"email_sent_status": "sent", "replied": "0", "is_test": "1"},
        ]
        with patch("modules.analytics.load_recruiters", return_value=leads), patch("modules.analytics.load_manual_review_posts", return_value=manual), patch("modules.analytics.load_history", return_value=history), patch("modules.analytics.pending_followups", return_value=[]):
            metrics = dashboard_metrics()
        self.assertEqual(metrics["total_leads"], 3)
        self.assertEqual(metrics["email_ready"], 2)
        self.assertEqual(metrics["pending_review"], 1)
        self.assertEqual(metrics["approved"], 1)
        self.assertEqual(metrics["manual_review"], 1)
        self.assertEqual(metrics["sent"], 1)
        self.assertEqual(metrics["replied"], 1)
        self.assertEqual(metrics["test_emails"], 1)

if __name__ == "__main__":
    unittest.main()
