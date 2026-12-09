import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _environment_keys(path: Path) -> set[str]:
    return {
        line.partition("=")[0]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }


class ProjectSetupTests(unittest.TestCase):
    def test_environment_example_covers_all_settings(self) -> None:
        example_keys = _environment_keys(ROOT / ".env.example")
        settings_keys = {name.upper() for name in Settings.model_fields}

        self.assertEqual(settings_keys - example_keys, set())

    def test_environment_example_is_not_ignored(self) -> None:
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!.env.example", gitignore)

    def test_setup_recipe_creates_env_only_when_missing(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        recipe = next(
            line.strip().partition(" -c ")[2].strip('"')
            for line in makefile.splitlines()
            if line.startswith("\t$(PYTHON) -c ")
        )

        with TemporaryDirectory() as temporary_directory:
            workdir = Path(temporary_directory)
            (workdir / ".env.example").write_text("DEMO_MODE=true\n", encoding="utf-8")
            subprocess.run([sys.executable, "-c", recipe], cwd=workdir, check=True)
            self.assertEqual(
                (workdir / ".env").read_text(encoding="utf-8"),
                "DEMO_MODE=true\n",
            )

            (workdir / ".env").write_text("JWT_SECRET=user-value\n", encoding="utf-8")
            subprocess.run([sys.executable, "-c", recipe], cwd=workdir, check=True)
            self.assertEqual(
                (workdir / ".env").read_text(encoding="utf-8"),
                "JWT_SECRET=user-value\n",
            )
