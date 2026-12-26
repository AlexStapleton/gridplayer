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


@pytest.mark.parametrize(
    ("script", "place"),
    [("build_win.sh", '/hrtfs "$VLC_EMBED_SRC"'), ("build_mac.sh", "share/hrtfs")],
)
def test_headphones_have_the_file_they_need(script, place):
    assert place in _read("pyinstaller", script)


def test_any_number_of_files_can_be_opened_together():
    """Past 15 Windows leaves the item out of the menu, unless told."""

    block = associations.generate_ext_block(
        "mp4", "Video", is_multiselect=True, is_new_ext=False
    )
    told = [line for line in block.splitlines() if "MultiSelectModel" in line]

    assert any(r"SystemFileAssociations\.mp4\shell\GridPlayer" in t for t in told)
    assert any(r"GridPlayer.mp4\shell\open" in line for line in told)


def test_a_playlist_opens_with_the_app():
    block = associations.generate_ext_block(
        "gpls", "Playlist", is_multiselect=False, is_new_ext=True
    )
    own = next(line for line in block.splitlines() if r'Classes\.gpls"' in line)

    assert 'ValueData: "GridPlayer.gpls"' in own


def test_every_registry_line_is_whole():
    """Only Windows can read them for real: each at least closes its quotes."""

    lines = associations.generate_client_block().splitlines()
    lines += associations.generate_ext_block("mp4", "Video", True, True).splitlines()

    for line in lines:
        assert line.startswith(("Root: HKA; ", "Root: HKCR; "))
        assert line.count('"') % 2 == 0
        assert "{app}" in line or "{" not in line
