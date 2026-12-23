"""Regression tests for beta hardening without additional optional packages."""
import unittest
from pathlib import Path
import runpy
import tomllib
import privyrex
from unittest.mock import patch

from privyrex import DataError
from privyrex.parquet import _cleanup_temp


class TestReleaseHardening(unittest.TestCase):
    def test_temp_cleanup_does_not_leak_path(self):
        with patch("privyrex.parquet.os.unlink", side_effect=PermissionError("private/path/identifier")):
            with self.assertRaises(DataError) as error:
                _cleanup_temp("private/path/identifier", published=False)
            self.assertNotIn("private/path", str(error.exception))
            self.assertTrue(error.exception.__suppress_context__)

    def test_published_output_status_is_explicit(self):
        with patch("privyrex.parquet.os.unlink", side_effect=PermissionError("private/path")):
            with self.assertRaises(DataError) as error:
                _cleanup_temp("private/path", published=True)
            self.assertIn("output published", str(error.exception))
            self.assertNotIn("private/path", str(error.exception))

    def test_already_removed_temp_is_safe(self):
        with patch("privyrex.parquet.os.unlink", side_effect=FileNotFoundError):
            _cleanup_temp("missing", published=False)


class TestReleaseContract(unittest.TestCase):
    def test_release_version_consistency(self):
        root = Path(__file__).resolve().parents[1]
        gate = runpy.run_path(str(root / "scripts/check_release_artifacts.py"))
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["version"], privyrex.__version__)
        self.assertEqual(gate["VERSION"], privyrex.__version__)

    def test_release_manifest_covers_all_modules_and_required_files(self):
        root = Path(__file__).resolve().parents[1]
        gate = runpy.run_path(str(root / "scripts/check_release_artifacts.py"))
        self.assertEqual(gate["PACKAGE"], {p.name for p in (root / "src/privyrex").glob("*.py")})
        self.assertTrue({"semantic.py", "context.py"} <= gate["PACKAGE"])
        self.assertTrue(all((root / p).is_file() for p in gate["REQUIRED"]))
