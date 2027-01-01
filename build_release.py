#!/usr/bin/env python3
"""Build a source-only ZIP from an explicit allowlist, never from working data."""

import argparse
import hashlib
import os
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


VERSION = "0.5.0-rc.3"
ROOT = Path(__file__).resolve().parent
FILES = (
    ".gitignore", ".github/workflows/test.yml",
    "README.md", "CHANGELOG.md", "RELEASING.md", "SECURITY.md", "ui.FLOWS.md", "LICENSE",
    "claude_migrate.py", "claude_migrate_ui.py", "migration_formats.py", "skill_packages.py",
    "start-mac.command", "start-windows.cmd", "build_release.py",
    "test_claude_migrate.py", "test_claude_migrate_ui.py", "test_release_candidate.py",
    "examples/demo-skill.md", "examples/demo-transcript.md",
    "docs/images/migration-picker-demo.png", "docs/images/migration-picker-skills-demo.png",
    "ui/app.js", "ui/index.html", "ui/style.css",
)


def build(output):
    with output.open("xb") as stream:
        try:
            with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=9) as archive:
                for filename in FILES:
                    path = ROOT / filename
                    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                        raise ValueError(f"Missing or unexpected release file: {filename}")
                    item = ZipInfo(f"ai-migration-picker-{VERSION}/{filename}", (2026, 1, 1, 0, 0, 0))
                    item.create_system = 3
                    item.external_attr = (0o100755 if path.suffix == ".command" else 0o100644) << 16
                    archive.writestr(item, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
        except BaseException:
            stream.close()
            output.unlink(missing_ok=True)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path(f"ai-migration-picker-{VERSION}.zip"))
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("output must end in .zip")
    try:
        build(args.output)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Could not build release: {error}\n")
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"{digest}  {os.fspath(args.output)}")


if __name__ == "__main__":
    main()
