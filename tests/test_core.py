"""Tests for SKILL.md Frontmatter Validator."""
import os
import tempfile
import unittest
from skill_md_frontmatter_validator.core import validate_skill_content, validate_skill_directory


class TestSkillValidator(unittest.TestCase):
    def test_valid_skill_with_relative_link(self):
        doc = """---
name: repo-triage-agent
description: Triages incoming GitHub issues by inspecting logs and reproducing stack traces.
---
# Repo Triage
Use [triage.py](scripts/triage.py) before replying.
"""
        report = validate_skill_content(doc, existing_paths={"scripts/triage.py"})
        self.assertTrue(report.valid)
        self.assertEqual(report.skill_name, "repo-triage-agent")
        self.assertEqual(report.links_checked, 1)
        self.assertEqual(len(report.issues), 0)

    def test_rejects_bad_name_and_missing_asset(self):
        doc = """---
name: Bad_Camel_Name
description: Short
---
See [missing.md](references/missing.md) and [escape](../../etc/passwd).
"""
        report = validate_skill_content(doc, existing_paths={"SKILL.md"})
        codes = {i.code for i in report.issues}
        self.assertFalse(report.valid)
        self.assertIn("INVALID_NAME_FORMAT", codes)
        self.assertIn("SHORT_DESCRIPTION", codes)
        self.assertIn("BROKEN_RELATIVE_LINK", codes)
        self.assertIn("UNSAFE_LINK_PATH", codes)

    def test_token_budget_warning_and_multiline_yaml(self):
        filler = " ".join(["instruction"] * 600)
        doc = f"""---
name: deep-audit
description: >
  Audits service boundaries and emits structured architecture summaries.
---
{filler}
"""
        report = validate_skill_content(doc, max_tokens=200)
        self.assertTrue(report.valid)
        self.assertIn("Audits service boundaries", report.frontmatter["description"])
        self.assertTrue(any(i.code == "TOKEN_BUDGET_EXCEEDED" for i in report.issues))

    def test_directory_validation_and_missing_file_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = os.path.join(tmp, "clean-skill")
            os.makedirs(os.path.join(skill_dir, "scripts"))
            with open(os.path.join(skill_dir, "scripts", "run.py"), "w", encoding="utf-8") as f:
                f.write("print('ok')\n")
            with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write("---\nname: clean-skill\ndescription: Runs clean repository verification checks reliably.\n---\nRun [runner](scripts/run.py).\n")
            report = validate_skill_directory(skill_dir)
            self.assertTrue(report.valid)

        with self.assertRaises(FileNotFoundError):
            validate_skill_directory(os.path.join(tempfile.gettempdir(), "nonexistent-skill-dir-xyz"))

    def test_empty_content_raises(self):
        with self.assertRaises(ValueError):
            validate_skill_content("   ")
