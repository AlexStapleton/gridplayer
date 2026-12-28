"""The notes of a development build's pre-release (scripts/prerelease_notes.py)."""

import importlib.util
from argparse import Namespace
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "prerelease_notes.py"

SHA = "0123456789abcdef0123456789abcdef01234567"
ORIGINAL = "https://github.com/author/app"
FORK = "https://github.com/someone/app"

NAMES = [
    "App-dev-win64-portable.zip",
    "App dev_intel64.dmg",
    "App-dev-x86_64.AppImage.zsync",
]

NOTHING_NEW = "# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2026-01-01\n\n- Old\n"
SOMETHING_NEW = NOTHING_NEW.replace(
    "[Unreleased]\n", "[Unreleased]\n\n### Added\n\n- New\n"
)


@pytest.fixture(scope="module")
def notes():
    spec = importlib.util.spec_from_file_location("prerelease_notes", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def _args(repo=ORIGINAL, upstream=""):
    return Namespace(
        repo=repo,
        upstream=upstream,
        sha=SHA,
        ref="develop",
        version="1.2.0.dev.0123456",
    )


def test_says_which_file_is_for_what(notes):
    table = notes.files_table(NAMES)

    assert "| Windows, portable | `App-dev-win64-portable.zip` |" in table
    # as GitHub names it
    assert "| macOS on Intel | `App.dev_intel64.dmg` |" in table
    assert "zsync" not in table


def test_says_what_was_not_built(notes):
    missing = notes.files_table(NAMES).splitlines()[-1]

    assert missing == (
        "Not built this time: Windows on ARM, macOS on Apple silicon, Linux, Linux on ARM."
    )


def test_the_changelog_says_what_changed(notes):
    text = notes.compose(_args(), NAMES, SOMETHING_NEW, ["fix: a commit"])

    assert "## Changes since 1.2.0\n\n### Added\n\n- New\n" in text
    assert "A commit" not in text
    assert "Old" not in text
    assert f"{ORIGINAL}/compare/v1.2.0...{SHA}" in text
    assert "fork" not in text


def test_with_nothing_in_it_the_commits_do(notes):
    commits = ["fix: b", "docs: c", "feat(windows): a", "fix: b", "Merge x"]

    text = notes.compose(_args(), NAMES, NOTHING_NEW, commits)

    assert "### Added\n\n- A\n\n### Fixed\n\n- B\n\n" in text


def test_a_fork_says_it_is_one(notes):
    text = notes.compose(_args(FORK, ORIGINAL), NAMES, NOTHING_NEW, [])

    assert f"From a fork of [GridPlayer]({ORIGINAL})" in text
    assert f"{ORIGINAL}/releases/latest" in text
    assert f"{ORIGINAL}/compare/v1.2.0...someone:{SHA}" in text
    assert "## Changes" not in text
