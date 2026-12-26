"""Stage the complete weekly result before replacing any files in the repository."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from . import snapshot
from .report import readme_latest, render_report, update_changelog, update_marked


def publish(root: Path, snap: dict, diff: dict, inc: dict) -> None:
    """Use same-filesystem replacements and roll back ordinary file-operation failures."""
    with tempfile.TemporaryDirectory(dir=root, prefix=".watch-") as tmp:
        stage = Path(tmp)
        for folder in ("snapshots", "reports"):
            dest = root / folder
            if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
                raise ValueError("Expected a repository directory for %s" % folder)

        json_path = snapshot.save(snap, stage / "snapshots").relative_to(stage)
        snapshot.load(stage / json_path)  # Ensure next week can use this baseline.
        report_path = Path("reports") / (snap["date"] + ".md")
        (stage / "reports").mkdir()
        (stage / report_path).write_text(render_report(snap, diff, inc), encoding="utf-8")
        outputs = [json_path, report_path, Path("CHANGELOG.md")]
        if (root / "README.md").exists():
            outputs.append(Path("README.md"))
        for path in outputs:
            dest = root / path
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                raise ValueError("Expected a regular output file for %s" % path)
            if path.name in ("README.md", "CHANGELOG.md") and dest.exists():
                shutil.copy2(dest, stage / path)
        if (stage / "README.md").exists():
            update_marked(stage / "README.md", "<!-- LATEST:START -->", "<!-- LATEST:END -->",
                          readme_latest(snap, diff, inc))
        update_changelog(stage / "CHANGELOG.md", snap, diff, inc)

        # Back up just the files being touched, including those due for retention.
        dates = {p.relative_to(root) for p in snapshot.dated_files(root / "snapshots")}
        expired = sorted(dates | {json_path})[:-snapshot.KEEP]
        if json_path in expired:
            raise ValueError("Snapshot date falls outside the retention window")
        backups = stage / "before"
        for path in outputs + expired:
            if (root / path).exists():
                (backups / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root / path, backups / path)

        changed = []
        created = []
        try:
            for path in outputs:
                dest = root / path
                if not dest.parent.exists():
                    dest.parent.mkdir()
                    created.append(dest.parent)
                (stage / path).replace(dest)
                changed.append(path)
            for path in expired:
                (root / path).unlink()
                changed.append(path)
        except OSError:
            for path in reversed(changed):
                if (backups / path).exists():
                    (backups / path).replace(root / path)
                else:
                    (root / path).unlink()
            for folder in reversed(created):
                folder.rmdir()
            raise
