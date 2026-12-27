"""A statistics window can stay open across a video and a picture."""

from gridplayer.dialogs.playback_stats import PlaybackDialog

SETTINGS = {"video_defaults/picture_time": 0}


def scenario(d):
    d.open(d.media.pictures / "1 clip.mp4")
    tile = d.wait_for_cell("1 clip.mp4")
    d.act(tile, "Playback Statistics")
    panel = tile.findChild(PlaybackDialog)
    d.wait_until(lambda: panel.fields["drops"].text().isdigit(), "playing video")
    d.act(tile, "Play From Folder Everything")
    d.act(tile, "Play Next File")
    d.wait_until(lambda: tile.is_picture and tile.is_video_initialized, "still picture")
    panel.refresh()
    d.check(
        "picture uses no media library", panel.fields["player"].text() == "Unavailable"
    )
    d.check("picture dimensions", " x " in panel.fields["video"].text())
    panel.close()
