import tempfile
import unittest
from pathlib import Path

try:
    from docx import Document
except ImportError:
    Document = None

from modules.resume_customizer import tailor_resume, extract_target_role
from client_config import CLIENTS


@unittest.skipIf(Document is None, "python-docx not installed")
class ResumeCustomizerTests(unittest.TestCase):
    def _source_resume(self, folder: str) -> Path:
        source = Path(folder) / "source.docx"
        doc = Document()
        doc.add_paragraph("Subhrajeet Das")
        doc.add_paragraph("Project: NutriBite AI using Python, FastAPI and PostgreSQL")
        # The real candidate resume stores its BI skills in a table.  This
        # catches regressions where table-cell text is ignored by matching.
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "BI & Databases"
        table.cell(0, 1).text = "Power BI fundamentals, DAX fundamentals, SQL, PostgreSQL"
        doc.save(source)
        return source

    def test_customization_preserves_original_and_adds_compact_alignment(self):
        with tempfile.TemporaryDirectory() as temp:
            source = self._source_resume(temp)
            jd = (
                "Job Title: Power BI Developer\n"
                "Location: Dallas, Texas, USA\n"
                "Employment Type: W2 / Contract\n"
                "Responsibilities: Build Power BI dashboards and reports.\n"
                "Required Skills: Power BI, DAX, SQL, Python."
            )
            result = tailor_resume(source, jd, CLIENTS["subhrajeet_das"], ai_enabled=False, output_dir=Path(temp) / "generated")
            self.assertTrue(Path(result["docx"]).is_file())
            self.assertTrue(source.is_file())
            output = Document(result["docx"])
            all_text = "\n".join(p.text for p in output.paragraphs)
            all_text += "\n" + "\n".join(cell.text for table in output.tables for row in table.rows for cell in row.cells)
            self.assertIn("NutriBite AI", all_text)
            self.assertIn("TARGET ROLE: Power BI Developer", all_text)
            self.assertIn("Power BI fundamentals", all_text)
            self.assertIn("DAX fundamentals", all_text)
            self.assertIn("SQL", result["matched_skills"])
            self.assertIn("Python", result["matched_skills"])
            self.assertEqual(result["target_role"], "Power BI Developer")
            self.assertEqual(result["target_role_source"], "job_description")
            # There should be no forced page break that strands the alignment
            # section on an otherwise mostly empty second page.
            xml = output._element.body.xml
            self.assertNotIn('w:type="page"', xml)
            self.assertNotIn("w:pageBreakBefore", xml)

    def test_extract_target_role_from_common_label(self):
        role, source = extract_target_role("Position: Junior Data Analyst - Remote\nOther details...", "Python Developer")
        self.assertEqual(role, "Junior Data Analyst - Remote")
        self.assertEqual(source, "job_description")

    def test_unlabelled_short_first_line_can_be_used_as_target_role(self):
        role, source = extract_target_role("FastAPI Developer\nLocation: Remote USA\nBuild APIs with Python and SQL.", "Python Developer")
        self.assertEqual(role, "FastAPI Developer")
        self.assertEqual(source, "job_description_first_line")

    def test_candidate_default_used_when_title_is_not_identifiable(self):
        role, source = extract_target_role("We are looking for a capable engineer.\nResponsibilities: Build APIs.", "Junior Python Developer")
        self.assertEqual(role, "Junior Python Developer")
        self.assertEqual(source, "candidate_default")

    def test_placeholder_job_description_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            source = self._source_resume(temp)
            jd = "Job Title: Power BI Developer. Experience: [Use the actual experience requirement from the post]"
            with self.assertRaisesRegex(ValueError, "placeholder text"):
                tailor_resume(source, jd, CLIENTS["subhrajeet_das"], ai_enabled=False, output_dir=Path(temp) / "generated")

    def test_power_bi_is_matched_at_verified_fundamentals_level(self):
        with tempfile.TemporaryDirectory() as temp:
            source = self._source_resume(temp)
            jd = "Job Title: Power BI Developer. Required: Power BI, SQL, DAX and Python. Build dashboards."
            result = tailor_resume(source, jd, CLIENTS["subhrajeet_das"], ai_enabled=False, output_dir=Path(temp) / "generated")
            self.assertIn("Power BI fundamentals", result["matched_skills"])
            self.assertIn("DAX fundamentals", result["matched_skills"])
            self.assertNotIn("Power BI", result["matched_skills"])


if __name__ == "__main__":
    unittest.main()
