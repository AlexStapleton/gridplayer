"""What the Windows package and its installer have to have, none of which says
so when it's missing: the scripts are read, as only Windows can run them."""

import re
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

sys.path.insert(0, str(SCRIPTS / "windows"))

import generate_file_associations as associations  # noqa: E402

sys.path.remove(str(SCRIPTS / "windows"))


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


def test_the_installer_takes_out_only_folders_of_the_apps_own():
    """The app's folder can be a portable copy's, with the user's data in it."""

    names = [
        re.search(r'Name: "(.*?)"', line).group(1) for line in _section("InstallDelete")
    ]

    assert r"{app}\_internal" in names
    assert all(re.fullmatch(r"\{app\}\\\w+", name) for name in names)
    assert not any("portable" in name for name in names)


def test_a_playlists_icon_is_where_the_package_has_it():
    block = associations.generate_ext_block(
        "gpls", "Playlist", is_multiselect=False, is_new_ext=True
    )

    assert "os.path.join(BUILD_DIR, \"mime.ico\"), '.')" in _read(
        "pyinstaller", "pyinstaller_win.spec"
    )
    assert r'ValueData: "{app}\_internal\mime.ico"' in block


def test_default_apps_is_pointed_at_what_the_app_opens():
    client = associations.generate_client_block()
    capabilities = r"Software\Clients\Media\GridPlayer\Capabilities"

    registered = next(
        line for line in client.splitlines() if "RegisteredApplications" in line
    )

    assert f'ValueData: "{capabilities}"' in registered
    assert f'Subkey: "{capabilities}"' in client


@pytest.mark.parametrize("spec", ["pyinstaller_win.spec", "pyinstaller_mac.spec"])
def test_streamlink_can_tell_its_list_of_plugins_is_its_own(spec):
    """Without its metadata it loads every plugin for each session made."""

    assert 'copy_metadata("streamlink")' in _read("pyinstaller", spec)
