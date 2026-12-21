import unittest
from modules.job_filter import (
    extract_job_title, extract_job_location, is_us_location, parse_age_hours,
    has_explicit_c2c, extract_employment_types, role_matches, filter_post, requires_us_citizenship, eligibility_warnings,
)
from client_config import CLIENTS

class JobFilterTests(unittest.TestCase):
    def valid_post(self, **overrides):
        row = {
            "job_description": (
                "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
                "C2C contract opportunity\nPython, FastAPI, SQL and PostgreSQL."
            ),
            "location": "Dallas, TX, USA",
            "posted_age_hours": 2,
        }
        row.update(overrides)
        return row

    def test_accept_recent_us_python_c2c(self):
        ok, reason = filter_post(self.valid_post(), "Junior Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)

    def test_accept_w2_only_without_c2c(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "W2 only. Python, FastAPI, SQL."
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)

    def test_accept_full_time_only_without_c2c(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "Full-time opportunity. Python, FastAPI, SQL."
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)

    def test_accept_contract_only_without_c2c(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "Contract role. Python, FastAPI, SQL."
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)

    def test_accept_w2_when_c2c_is_explicitly_not_accepted(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "No C2C; W2 only. Python, FastAPI, SQL."
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)

    def test_reject_when_no_supported_employment_type_is_present(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "Python FastAPI SQL PostgreSQL"
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("employment arrangement", reason)

    def test_reject_no_c2c_without_any_supported_alternative(self):
        row = self.valid_post(job_description=(
            "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "No C2C. Python, FastAPI, SQL."
        ))
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("employment arrangement", reason)

    def test_reject_missing_age(self):
        row = self.valid_post(job_description="Hiring: Python Developer\nLocation: Dallas, TX, USA\nC2C", posted_age_hours="")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("age", reason.lower())

    def test_reject_old_post(self):
        row = self.valid_post(posted_age_hours=36)
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("24", reason)

    def test_reject_non_us_location(self):
        row = self.valid_post(location="Bengaluru, India")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("US", reason)

    def test_reject_local_only(self):
        row = self.valid_post(job_description="2h • Hiring: Python Developer\nLocation: Dallas, TX, USA\nLocal candidates only. C2C.")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("Local", reason)

    def test_reject_senior_title_for_real_junior_profile(self):
        row = self.valid_post(job_description="2h • Hiring: Senior Python Developer\nLocation: Dallas, TX, USA\nC2C")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("Seniority", reason)

    def test_reject_five_year_requirement_for_real_profile(self):
        row = self.valid_post(job_description="2h • Hiring: Python Developer\nLocation: Dallas, TX, USA\nExperience: 5+ years\nC2C")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("5+", reason)

    def test_citizenship_gate_is_a_review_warning_not_a_discovery_filter(self):
        row = self.valid_post(job_description="2h • Hiring: Python Developer\nLocation: Dallas, TX, USA\nUS Citizens Only. C2C")
        ok, reason = filter_post(row, "Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)
        self.assertTrue(any("citizenship" in x.lower() for x in eligibility_warnings(row, CLIENTS["subhrajeet_das"])))

    def test_demo_profile_can_match_nine_year_citizen_only_post(self):
        row = self.valid_post(job_description=(
            "2h • Hiring: Senior Python Developer\nLocation: Austin, TX, USA\n"
            "Experience: 8 years\nUS Citizens Only\nC2C contract"
        ), location="Austin, TX, USA")
        ok, reason = filter_post(row, "Senior Python Developer", CLIENTS["demo_senior_python"])
        self.assertTrue(ok, reason)

    def test_demo_profile_rejects_twelve_year_role(self):
        row = self.valid_post(job_description=(
            "2h • Hiring: Senior Python Developer\nLocation: Austin, TX, USA\n"
            "Experience: 12+ years\nUS Citizens Only\nC2C contract"
        ), location="Austin, TX, USA")
        ok, reason = filter_post(row, "Senior Python Developer", CLIENTS["demo_senior_python"])
        self.assertFalse(ok)
        self.assertIn("12", reason)

    def test_junior_modifier_not_required_in_actual_title(self):
        self.assertTrue(role_matches(
            "2h •\nJob Title: Python Developer\nLocation: Dallas, TX\nC2C",
            "Junior Python Developer"
        ))

    def test_business_intelligence_aliases(self):
        self.assertTrue(role_matches(
            "2h •\nJob Title: BI Analyst\nLocation: Dallas, TX\nC2C",
            "Business Intelligence Analyst"
        ))

    def test_power_bi_analyst_alias(self):
        self.assertTrue(role_matches(
            "2h •\nJob Title: Power BI Analyst\nLocation: Dallas, TX\nC2C",
            "Junior Power BI Analyst"
        ))

    def test_extract_title_with_emoji(self):
        self.assertEqual(
            extract_job_title("🚀 Hiring: Senior Python Developer\nLocation: Austin, TX"),
            "Senior Python Developer"
        )

    def test_extract_job_location_prefers_labeled_line(self):
        self.assertEqual(
            extract_job_location("Recruiter based in India\nJob Location: Dallas, TX, USA"),
            "Dallas, TX, USA"
        )

    def test_remote_usa_is_valid(self):
        self.assertTrue(is_us_location("Remote - USA"))

    def test_weehawken_nj_city_state_is_us(self):
        self.assertTrue(is_us_location("Weehawken NJ"))
        self.assertEqual(extract_job_location("We do have a job opening for Power BI Engineer - Weehawken NJ (4 days WFO)"), "Weehawken NJ")

    def test_us_it_group_heading_is_not_a_location(self):
        self.assertFalse(is_us_location("US IT Jobs & C2C/W2/Full-Time Network"))
        self.assertEqual(extract_job_location("US IT Jobs & C2C/W2/Full-Time Network"), "")

    def test_us_based_candidate_restriction_is_a_review_warning(self):
        row = self.valid_post(job_description=(
            "30m •\nImmediate Hiring | Python Developer\n"
            "AVAILABLE FOR CANDIDATES BASED IN USA\nUSA | W2 | C2C | Contract"
        ), location="USA", posted_age_hours=0.5)
        ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)
        self.assertTrue(any("located in the united states" in x.lower() for x in eligibility_warnings(row, CLIENTS["subhrajeet_das"])))

    def test_reject_not_for_indians(self):
        row = self.valid_post(job_description=(
            "45m •\nImmediate Hiring | Data Analyst\nAVAILABLE FOR CANDIDATES BASED IN USA\n"
            "USA | W2 | C2C | Contract\nNot for INDIANS"
        ), location="USA", posted_age_hours=0.75)
        ok, reason = filter_post(row, "Data Analyst", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("excludes Indian", reason)

    def test_wfo_outside_candidate_location_is_a_review_warning(self):
        row = self.valid_post(job_description=(
            "3h •\nJob Title: Power BI Engineer\nLocation: Weehawken NJ\n"
            "4 days WFO. C2C contract"
        ), location="Weehawken NJ", posted_age_hours=3)
        ok, reason = filter_post(row, "Junior Power BI Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)
        self.assertTrue(any("physical presence" in x.lower() for x in eligibility_warnings(row, CLIENTS["subhrajeet_das"])))

    def test_india_not_us(self):
        self.assertFalse(is_us_location("Bhubaneswar, Odisha, India"))

    def test_age_parser_units(self):
        self.assertAlmostEqual(parse_age_hours("35m •"), 35/60)
        self.assertEqual(parse_age_hours("3h •"), 3)
        self.assertEqual(parse_age_hours("2d •"), 48)

    def test_c2c_detection(self):
        self.assertTrue(has_explicit_c2c("C2C contract"))
        self.assertTrue(has_explicit_c2c("Corp-to-Corp only"))
        self.assertFalse(has_explicit_c2c("Contract role"))
        self.assertEqual(extract_employment_types("C2C / W2 / Full-Time / Contract"),
                         ["C2C", "W2", "FULL_TIME", "CONTRACT"])
        self.assertEqual(extract_employment_types("No C2C; W2 only"), ["W2"])
        self.assertEqual(extract_employment_types("C2C not accepted; full-time role"), ["FULL_TIME"])

    def test_w2_full_time_and_contract_are_independent_accepted_options(self):
        for arrangement in ("W2 only", "Full-Time only", "Contract only", "C2C only"):
            with self.subTest(arrangement=arrangement):
                row = self.valid_post(job_description=(
                    "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n" + arrangement
                ))
                ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
                self.assertTrue(ok, reason)

    def test_no_c2c_does_not_block_w2_or_full_time_alternatives(self):
        for arrangement in ("No C2C; W2 only", "No C2C; Full-time only", "No C2C; Contract only"):
            with self.subTest(arrangement=arrangement):
                row = self.valid_post(job_description=(
                    "2h •\nHiring: Python Developer\nLocation: Dallas, TX, USA\n" + arrangement
                ))
                ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
                self.assertTrue(ok, reason)


    def test_no_sponsorship_condition_becomes_warning(self):
        row = self.valid_post(job_description=(
            "2h • Hiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "C2C contract. No visa sponsorship available."
        ), location="Dallas, TX, USA")
        ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)
        self.assertTrue(any("work authorization" in x.lower() for x in eligibility_warnings(row, CLIENTS["subhrajeet_das"])))

    def test_us_person_only_becomes_warning(self):
        row = self.valid_post(job_description=(
            "2h • Hiring: Python Developer\nLocation: Dallas, TX, USA\n"
            "C2C contract. US Persons Only."
        ), location="Dallas, TX, USA")
        ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
        self.assertTrue(ok, reason)
        self.assertTrue(any("us-person" in x.lower() for x in eligibility_warnings(row, CLIENTS["subhrajeet_das"])))

    def test_post_timestamp_preferred_over_duration_in_body(self):
        self.assertEqual(parse_age_hours("3h ·\nWe will respond within 2 hours. C2C"), 3)


    def test_just_now_timestamp_is_zero_hours(self):
        self.assertEqual(parse_age_hours("just now\nHiring: Python Developer"), 0.0)

    def test_reject_one_day_boundary_as_ambiguous_for_last_24_hours(self):
        row = self.valid_post(posted_age_hours=24)
        ok, reason = filter_post(row, "Junior Python Developer", CLIENTS["subhrajeet_das"])
        self.assertFalse(ok)
        self.assertIn("24 hours", reason)

if __name__ == "__main__":
    unittest.main()
