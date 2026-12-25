"""Extract one exact release section without reusing a prior version's notes."""

from pathlib import Path
import re
import sys


def notes(source, version):
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a stable package version")
    sections = re.split(r"^##[ \t]+", source, flags=re.M)[1:]
    releases = [s for s in sections if s.splitlines()[0].strip() != "Unreleased"]
    matches = [s for s in releases if re.fullmatch(
        rf"{re.escape(version)} · \d{{4}}-\d{{2}}-\d{{2}}", s.partition("\n")[0].strip()
    )]
    if len(matches) != 1 or matches[0] != releases[0]:
        raise ValueError(f"Expected a unique latest changelog section for {version}")
    body = matches[0].partition("\n")[2].strip()
    if not body:
        raise ValueError("Empty release notes")
    return body


if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1] / "CHANGELOG.md"
    print(notes(source.read_text(encoding="utf-8"), sys.argv[1]))
