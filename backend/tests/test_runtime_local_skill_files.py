"""Runtime-host skill filesystem discovery and import safety tests."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "agentflow_runtime_local_skills", ROOT / "scripts" / "runtime_local_skills.py")
local_skills = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(local_skills)


class RuntimeLocalSkillFilesTests(unittest.TestCase):
    def test_discovers_provider_and_universal_roots_then_loads_exact_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            skill_dir = home / ".codex" / "skills" / "review"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: Review\ndescription: Inspect code\n---\n# Review\n", encoding="utf-8")
            (skill_dir / "guide.md").write_text("Guide", encoding="utf-8")
            ignored = home / ".agents" / "skills" / "hidden"
            ignored.mkdir(parents=True)
            (ignored / "SKILL.md").write_text("# hidden", encoding="utf-8")

            listed, supported = local_skills.list_local_skills("codex", home=home)
            self.assertTrue(supported)
            review = next(item for item in listed if item["name"] == "Review")
            self.assertEqual(review["description"], "Inspect code")
            self.assertEqual(review["file_count"], 2)
            self.assertNotIn("content", review)

            bundle, loaded = local_skills.load_local_skill_bundle("codex", review["key"], home=home)
            self.assertTrue(loaded)
            self.assertEqual(bundle["content_md"].splitlines()[-1], "# Review")
            self.assertEqual({f["path"] for f in bundle["files"]}, {"SKILL.md", "guide.md"})

    def test_rejects_traversal_symlinks_and_oversized_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / ".codex" / "skills"
            skill_dir = root / "review"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text("# Review", encoding="utf-8")
            outside = home / "secret.md"
            outside.write_text("secret", encoding="utf-8")
            (skill_dir / "escape.md").symlink_to(outside)
            listed, _ = local_skills.list_local_skills("codex", home=home)
            self.assertEqual(listed[0]["file_count"], 1)
            with self.assertRaises(ValueError):
                local_skills.load_local_skill_bundle("codex", "codex:provider:../../secret", home=home)
            (skill_dir / "huge.txt").write_text("x" * (local_skills.MAX_FILE_BYTES + 1), encoding="utf-8")
            with self.assertRaises(ValueError):
                local_skills.load_local_skill_bundle("codex", listed[0]["key"], home=home)

    def test_unknown_runtime_is_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            listed, supported = local_skills.list_local_skills("unknown", home=Path(tmp))
            self.assertEqual(listed, [])
            self.assertFalse(supported)


if __name__ == "__main__":
    unittest.main()
