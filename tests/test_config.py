import unittest

from config import (
    DEFAULT_SUPPORTED_EMPLOYMENT_TYPES,
    parse_supported_employment_types,
)


class EmploymentTypeConfigTests(unittest.TestCase):
    def test_default_accepts_all_four_requested_arrangements(self):
        self.assertEqual(
            parse_supported_employment_types(None),
            ("C2C", "W2", "FULL_TIME", "CONTRACT"),
        )
        self.assertEqual(DEFAULT_SUPPORTED_EMPLOYMENT_TYPES, (
            "C2C", "W2", "FULL_TIME", "CONTRACT"
        ))

    def test_parser_accepts_common_full_time_and_w2_spellings(self):
        self.assertEqual(
            parse_supported_employment_types("C2C; W-2 | Full-Time, Contract"),
            ("C2C", "W2", "FULL_TIME", "CONTRACT"),
        )

    def test_parser_deduplicates_and_respects_an_explicit_custom_list(self):
        self.assertEqual(
            parse_supported_employment_types("W2, w2, contract"),
            ("W2", "CONTRACT"),
        )

    def test_empty_or_unknown_values_fall_back_to_all_supported_types(self):
        self.assertEqual(parse_supported_employment_types("  "), DEFAULT_SUPPORTED_EMPLOYMENT_TYPES)
        self.assertEqual(parse_supported_employment_types("temporary"), DEFAULT_SUPPORTED_EMPLOYMENT_TYPES)


if __name__ == "__main__":
    unittest.main()
