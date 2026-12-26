"""What the Windows package and its installer have to have, none of which says
so when it's missing: the scripts are read, as only Windows can run them."""

import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _read(*path):
    return SCRIPTS.joinpath(*path).read_text(encoding="utf-8")


def _section(name):
    installer = _read("windows", "installer.iss")
    found = re.search(rf"^\[{name}\]\n(.*?)(?=^\[|\Z)", installer, re.M | re.S)

    return [
        line
        for line in found.group(1).splitlines()
        if line.strip() and not line.startswith(";")
    ]


def test_the_installer_replaces_files_of_the_same_version():
    (files,) = _section("Files")

    assert "ignoreversion" in files
