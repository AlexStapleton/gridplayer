"""Generate a local H.264 quality ladder for browser_grid, without a download."""

from pathlib import Path

from tests.real_app.media import _ffmpeg, _pattern


def make_hls(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    # Repeated by the player on long runs. Keyframes line up every two seconds.
    heights = (1080, 720, 480, 360)
    filters = "[0:v]split=4[a][b][c][d]"
    mappings = []
    for i, (height, bitrate) in enumerate(zip(heights, (6000, 3000, 1500, 800))):
        filters += f";[{'abcd'[i]}]scale=-2:{height}[v{i}]"
        mappings.extend(["-map", f"[v{i}]", f"-b:v:{i}", f"{bitrate}k"])
    _ffmpeg(
        *_pattern(30, size="1920x1080", source="testsrc2"),
        "-filter_complex",
        filters,
        *mappings,
        *("-c:v", "libx264", "-preset", "veryfast", "-g", "50", "-sc_threshold", "0"),
        *("-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod"),
        *("-master_pl_name", "master.m3u8"),
        *("-var_stream_map", "v:0 v:1 v:2 v:3"),
        "v%v/index.m3u8",
        cwd=directory,
    )


if __name__ == "__main__":
    make_hls(Path("build/bench-media/browser-hls"))
