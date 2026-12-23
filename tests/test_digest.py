import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("digest", ROOT / "build_digest.py")
digest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(digest)


class DigestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.fixtures = self.root / "fixtures"
        shutil.copytree(ROOT / "fixtures", self.fixtures)

    def update(self, relative, change):
        path = self.fixtures / relative
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))

    def first_only(self):
        self.update("entries.json", lambda data: data.update(entries=data["entries"][:1]))

    def run_digest(self, start="2026-12-14", end="2026-12-20"):
        return digest.render(self.fixtures / "sources.json", self.fixtures / "entries.json",
                             self.fixtures / "evidence", start, end, self.root / "out")

    def test_demo_includes_reviewed_supported_entries_only(self):
        report = self.run_digest()
        self.assertEqual(report["counts"], {"accepted": 3, "needs_review": 4})
        self.assertEqual({x["reason"] for x in report["needs_review"]},
                         {"outside_date_window", "quote_not_in_source", "missing_or_invalid_date", "review_required"})
        text = (self.root / "out/digest.md").read_text()
        self.assertIn("fictional releases", text)
        self.assertIn("https://docs.example.com/cli/changelog", text)
        self.assertNotIn("SAML was added", text)

    def test_date_bounds_are_inclusive(self):
        self.first_only()
        self.assertEqual(self.run_digest("2026-12-15", "2026-12-15")["counts"]["accepted"], 1)

    def test_invalid_dates_and_reversed_window_fail(self):
        for start, end in [("2026-02-30", "2026-12-20"), ("2026-12-21", "2026-12-20"),
                           ("20261214", "2026-12-20")]:
            with self.subTest(start=start), self.assertRaises(digest.InputError):
                self.run_digest(start, end)

    def test_fabricated_quote_is_excluded(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"][0].update(evidence_quote="A claim absent from the page."))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "quote_not_in_source")

    def test_date_passage_must_exist(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"][0].update(date_evidence="A nonexistent date heading"))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "date_evidence_not_in_source")

    def test_review_flag_must_be_boolean_true(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"][0].update(reviewed="true"))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "review_required")

    def test_source_cannot_be_swapped(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"][0].update(source_url="https://other.example.com/"))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "unknown_source_or_url")

    def test_truncated_evidence_is_not_accepted(self):
        self.first_only()
        self.update("evidence/index.json", lambda x: x["pages"][0].update(truncated=True))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "unaccepted_source_content")

    def test_unknown_evidence_flag_is_not_accepted(self):
        self.first_only()
        self.update("evidence/index.json", lambda x: x["pages"][0].pop("truncated"))
        self.assertEqual(self.run_digest()["needs_review"][0]["reason"], "unaccepted_source_content")

    def test_demo_and_live_inputs_cannot_mix(self):
        self.update("entries.json", lambda x: x.update(mode="live"))
        with self.assertRaises(digest.InputError):
            self.run_digest()

    def test_path_escape_fails_without_output(self):
        self.first_only()
        (self.fixtures / "outside.md").write_text("outside")
        self.update("evidence/index.json", lambda x: x["pages"][0].update(file="../outside.md"))
        with self.assertRaises(digest.InputError):
            self.run_digest()
        self.assertFalse((self.root / "out").exists())

    def test_existing_output_is_preserved(self):
        (self.root / "out").mkdir()
        marker = self.root / "out/keep.txt"
        marker.write_text("keep")
        with self.assertRaises(FileExistsError):
            self.run_digest()
        self.assertEqual(marker.read_text(), "keep")

    def test_duplicate_entry_is_not_repeated(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"].append(dict(x["entries"][0])))
        report = self.run_digest()
        self.assertEqual(report["counts"], {"accepted": 1, "needs_review": 1})
        self.assertEqual(report["needs_review"][0]["reason"], "missing_or_duplicate_id")

    def test_source_index_url_must_match(self):
        self.update("evidence/index.json", lambda x: x["pages"][0].update(url="https://wrong.example.com"))
        with self.assertRaises(digest.InputError):
            self.run_digest()

    def test_missing_source_is_visible_without_a_candidate(self):
        self.first_only()
        self.update("evidence/index.json", lambda x: x.update(pages=x["pages"][:1]))
        report = self.run_digest()
        self.assertEqual(report["counts"], {"accepted": 1, "needs_review": 0})
        self.assertEqual(report["source_coverage"][1]["reason"], "missing_evidence")
        self.assertIn("1 configured source(s) need review", (self.root / "out/digest.md").read_text())

    def test_empty_source_is_not_complete_coverage(self):
        self.first_only()
        (self.fixtures / "evidence/notes.md").write_text(" \n")
        report = self.run_digest()
        self.assertEqual(report["source_coverage"][0]["reason"], "empty_source_content")
        self.assertEqual(report["needs_review"][0]["reason"], "unaccepted_source_content")

    def test_credentials_in_configured_urls_fail(self):
        self.update("sources.json", lambda x: x["sources"][0].update(url="https://user:secret@docs.example.com/"))
        with self.assertRaises(digest.InputError):
            self.run_digest()

    def test_markdown_text_is_escaped(self):
        self.first_only()
        self.update("entries.json", lambda x: x["entries"][0].update(summary="<script>alert(1)</script> [fake](javascript:x)"))
        self.run_digest()
        text = (self.root / "out/digest.md").read_text()
        self.assertNotIn("<script>", text)
        self.assertIn(r"\<script\>", text)


if __name__ == "__main__":
    unittest.main()
