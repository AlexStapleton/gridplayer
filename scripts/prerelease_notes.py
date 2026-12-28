#!/usr/bin/env python3
"""Print the notes of a development build's pre-release, from what is in dist:
which file is for what, and what changed (.github/workflows/prerelease_github.yml).

What changed is what the changelog has as unreleased, or where that has nothing,
as in a fork, the commits not in the default branch.
"""

import argparse
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

# what a file is for, by the end of its name
SYSTEMS = (
    ("-win64-portable.zip", "Windows, portable"),
    ("-win64-install.exe", "Windows, installer"),
    ("-winarm64-portable.zip", "Windows on ARM, portable"),
    ("-winarm64-install.exe", "Windows on ARM, installer"),
    ("_intel64.dmg", "macOS on Intel"),
    ("_arm64.dmg", "macOS on Apple silicon"),
    ("-x86_64.AppImage", "Linux"),
    ("-aarch64.AppImage", "Linux on ARM"),
)

COMMIT_KINDS = {"feat": "Added", "fix": "Fixed", "perf": "Faster"}
COMMIT_RE = re.compile(r"^(feat|fix|perf)(?:\([^)]*\))?!?: (.+)$")


def files_table(names) -> str:
    rows = [
        # (GitHub puts dots for a name's spaces)
        f"| {system} | `{name.replace(' ', '.')}` |"
        for end, system in SYSTEMS
        for name in sorted(names)
        if name.endswith(end)
    ]
    built = {
        system.partition(",")[0]
        for end, system in SYSTEMS
        if any(name.endswith(end) for name in names)
    }
    systems = dict.fromkeys(system.partition(",")[0] for _end, system in SYSTEMS)
    missing = [system for system in systems if system not in built]

    table = "\n".join(("| For | File |", "| --- | --- |", *rows))

    if missing:
        table += f"\n\nNot built this time: {', '.join(missing)}."

    return table


def unreleased(changelog: str) -> str:
    found = re.search(
        r"^## \[Unreleased\][^\n]*\n(.*?)(?=^## \[|\Z)", changelog, re.DOTALL | re.M
    )
    text = found[1].strip() if found else ""

    return text if re.search(r"^- ", text, re.MULTILINE) else ""


def last_release(changelog: str) -> str | None:
    found = re.search(r"^## \[(\d[^\]]*)\]", changelog, re.MULTILINE)
    return found and found[1]


def commit_changes(subjects) -> str:
    """The commits that change the app, the same one on two branches once."""

    changes: dict[str, list[str]] = {title: [] for title in COMMIT_KINDS.values()}

    for subject in dict.fromkeys(subjects):
        found = COMMIT_RE.match(subject)
        if found:
            text = found[2]
            changes[COMMIT_KINDS[found[1]]].append(f"- {text[0].upper()}{text[1:]}")

    return "\n\n".join(
        f"### {title}\n\n" + "\n".join(lines)
        for title, lines in changes.items()
        if lines
    )


def compose(args, names, changelog: str, subjects) -> str:
    source = args.upstream or args.repo
    released = last_release(changelog)
    commit = f"[`{args.sha[:7]}`]({args.repo}/commit/{args.sha})"

    parts = [
        f"Built from `{args.ref}` at {commit} on {datetime.now(UTC):%Y-%m-%d}."
        f" Reports version `{args.version}`.",
        "> **Development build, not a stable release.** For everyday use grab the"
        f" [latest release]({source}/releases/latest).\n"
        ">\n"
        "> It may change your settings and playlists in ways the stable release"
        " cannot read back. To keep them apart, use the Windows portable zip, or start"
        " it with `--user-data-dir <folder>`.",
    ]

    if args.upstream:
        parts.append(
            f"> **From a fork of [GridPlayer]({args.upstream}), not from its author.**"
            ' Leave "Check for updates" off: it looks at the original, and an update'
            " from there takes this one's place."
        )

    parts += ["## Files", files_table(names)]

    changes = unreleased(changelog) or commit_changes(subjects)

    if changes:
        since = f" since {released}" if released else ""
        parts += [f"## Changes{since}", changes]

    if released:
        owner = args.repo.rstrip("/").split("/")[-2]
        head = f"{owner}:{args.sha}" if args.upstream else args.sha
        parts.append(
            f"[All commits since {released}]({source}/compare/v{released}...{head})"
        )

    return "\n\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--repo", required=True, help="its address")
    parser.add_argument("--upstream", default="", help="of a fork, the original's")
    parser.add_argument("--base", required=True, help="the default branch")
    args = parser.parse_args()

    subjects = subprocess.run(
        ["git", "log", "--no-merges", "--format=%s", f"{args.base}..{args.sha}"],
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.splitlines()

    names = [path.name for path in args.dist.iterdir()]
    print(compose(args, names, CHANGELOG.read_text(encoding="utf-8"), subjects))


if __name__ == "__main__":
    main()
