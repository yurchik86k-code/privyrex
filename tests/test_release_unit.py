"""Regression tests for beta hardening without additional optional packages."""
import unittest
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
