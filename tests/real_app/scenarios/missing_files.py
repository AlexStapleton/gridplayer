"""A playlist opened with some of its videos not there, their drive not plugged in: each
keeps its cell, which says so, a save keeps it in the playlist as it was, and once the
file is back, Reload plays it from where it was."""

import json
import shutil

POSITION_MS = 6000

SETTINGS = {"video_defaults/muted": True, "playlist/save_position": True}


def scenario(d):
    clips = [d.media.folder / name for name in ("a.mp4", "b.mp4")]
    drive = d.out.resolve() / "drive"
    away = drive / "holiday.mp4"
    # picked for it, and on the same drive
    subtitles = drive / "holiday.srt"

    playlist = d.out / "some.gpls"
    playlist.write_text(
        json.dumps(
            {
                "format": "gridplayer-playlist",
                "version": 1,
                "videos": [
                    {"uri": str(clips[0])},
                    {
                        "uri": str(away),
                        "title": "Our holiday",
                        "current_position": POSITION_MS,
                        "external_subtitles": [str(subtitles)],
                        "subtitle_selection": {
                            "kind": "external",
                            "file": str(subtitles),
                        },
                    },
                ],
            }
        )
    )

    d.player.process_arguments([str(playlist)])
    d.wait_until(lambda: len(d.cells) == 2, "a cell for each")
    d.wait_for_cell("a.mp4")

    cell = d.cells[1]
    d.wait_until(lambda: cell.is_error, "it fails")
    d.check("it says why", cell.status.last_error.title == "File not found")
    d.shot("missing")

    # what's changed for every video is for this one as well
    managers = d.player._managers_inst
    managers["playlist"]._give_videos_here({"video_defaults/color": "#ff0000"})

    managers["playlist"].cmd_save_playlist()
    saved = json.loads(playlist.read_text())["videos"]
    d.check("kept", [video["uri"] for video in saved] == [str(clips[0]), str(away)])
    d.check("and where it was", saved[1]["current_position"] == POSITION_MS)
    d.check(
        "and the subtitles picked for it",
        saved[1]["subtitle_selection"].get("file") == str(subtitles),
    )

    drive.mkdir()
    shutil.copy(clips[1], away)
    subtitles.write_text("1\n00:00:00,000 --> 00:00:20,000\nHello\n")

    cell.reload()
    d.wait_for_cell("holiday.mp4")
    d.wait_until(lambda: cell.time >= POSITION_MS, "plays on from where it was")
    d.check("by its name", cell.title == "Our holiday")
    d.check("with its subtitles", subtitles in cell.subtitles._attached_files)
