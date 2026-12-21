import unittest
from unittest.mock import patch

from client_config import CLIENTS
from main import select_role_groups, select_search_markets


class SearchSetupTests(unittest.TestCase):
    def test_default_market_is_india_and_us(self):
        with patch("builtins.input", return_value=""):
            self.assertEqual(select_search_markets(), ("IN", "US"))

    def test_user_can_choose_india_only(self):
        with patch("builtins.input", return_value="1"):
            self.assertEqual(select_search_markets(), ("IN",))

    def test_recommended_role_groups_select_python_and_data_bi(self):
        with patch("builtins.input", return_value="1,2"):
            cfg = select_role_groups(CLIENTS["subhrajeet_das"])
        roles = set(cfg["search_roles"])
        self.assertIn("Junior Python Developer", roles)
        self.assertIn("Data Analyst", roles)
        self.assertNotIn("Java Developer", roles)

    def test_all_role_groups_include_java_react(self):
        with patch("builtins.input", return_value="4"):
            cfg = select_role_groups(CLIENTS["subhrajeet_das"])
        self.assertIn("Java Developer", cfg["search_roles"])
        self.assertIn("React Developer", cfg["search_roles"])


if __name__ == "__main__":
    unittest.main()
