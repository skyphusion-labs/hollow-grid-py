"""The package version has one source: pyproject.toml."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

import hollow_grid


class VersionTests(unittest.TestCase):
    def test_version_matches_pyproject(self) -> None:
        root = Path(__file__).resolve().parents[2]
        with (root / "pyproject.toml").open("rb") as fh:
            declared = tomllib.load(fh)["project"]["version"]
        self.assertEqual(hollow_grid.__version__, declared)

    def test_user_agent_uses_version(self) -> None:
        from hollow_grid.grid import remote

        self.assertIn(hollow_grid.__version__, remote.USER_AGENT)


if __name__ == "__main__":
    unittest.main()
