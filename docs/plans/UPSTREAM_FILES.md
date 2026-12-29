# Fork changes relative to 0d395209

Fork b413728f compared with upstream 53f365be. Paths follow Git rename detection. Conflict means the simulated merge reported that path. Other files can still depend on changed interfaces. A dash means no corresponding upstream diff.

| Fork path | Fork change | Upstream change or destination | Conflict |
|---|---|---|---|
| `.github/workflows/build.yml` | Edited | - |  |
| `.github/workflows/prerelease_github.yml` | Edited | M | Yes |
| `.github/workflows/test.yml` | Edited | M |  |
| `.github/workflows/windows-browser.yml` | Added | - |  |
| `README.md` | Edited | M |  |
| `docs/ROADMAP.md` | Edited | M |  |
| `docs/plans/BROWSER_STREAMS.md` | Added | - |  |
| `docs/plans/PROGRAM_AUDIT.md` | Added | - |  |
| `docs/plans/PR_INTEGRATION.md` | Added | - |  |
| `docs/plans/YOUTUBE_1440P.md` | Added | - |  |
| `docs/reviews/CODE_REVIEW_2026-12.md` | Added | - |  |
| `gridplayer/__main__.py` | Edited | M | Yes |
| `gridplayer/dialogs/media_list.py` | Edited | M | Yes |
| `gridplayer/dialogs/performance.py` | Added | - |  |
| `gridplayer/dialogs/playback_stats.py` | Added | - |  |
| `gridplayer/dialogs/playlist_bookmarks.py` | Edited | M | Yes |
| `gridplayer/dialogs/settings.py` | Edited | M | Yes |
| `gridplayer/main/init_log.py` | Edited | M |  |
| `gridplayer/main/self_check.py` | Edited | M |  |
| `gridplayer/main/working_folder.py` | Added | - |  |
| `gridplayer/models/browser_feed.py` | Added | - |  |
| `gridplayer/models/performance.py` | Added | - |  |
| `gridplayer/models/playback_stats.py` | Added | - |  |
| `gridplayer/models/playlist.py` | Edited | M | Yes |
| `gridplayer/models/stream.py` | Edited | M | Yes |
| `gridplayer/mpv_player/player.py` | Edited | M | Yes |
| `gridplayer/multiprocess/command_loop.py` | Edited | M | Yes |
| `gridplayer/multiprocess/instance_process.py` | Edited | M | Yes |
| `gridplayer/params/actions.py` | Edited | D | Yes |
| `gridplayer/params/menu.py` | Edited | M | Yes |
| `gridplayer/params/settings_fields/choices.py` | Edited | M |  |
| `gridplayer/params/settings_fields/streaming.py` | Edited | M |  |
| `gridplayer/params/settings_pages.py` | Edited | M |  |
| `gridplayer/params/static.py` | Edited | M | Yes |
| `gridplayer/player/managers/active_block.py` | Edited | M | Yes |
| `gridplayer/player/managers/add_videos.py` | Edited | M | Yes |
| `gridplayer/player/managers/base.py` | Edited | M | Yes |
| `gridplayer/player/managers/bookmarks.py` | Edited | M |  |
| `gridplayer/player/managers/drag_n_drop.py` | Edited | M |  |
| `gridplayer/player/managers/playlist.py` | Edited | M | Yes |
| `gridplayer/player/managers/recent_list.py` | Edited | M | Yes |
| `gridplayer/player/managers/settings.py` | Edited | M | Yes |
| `gridplayer/player/managers/stream_proxy.py` | Edited | M | Yes |
| `gridplayer/player/managers/video_blocks.py` | Edited | M | Yes |
| `gridplayer/player/managers/window_state.py` | Edited | M | Yes |
| `gridplayer/player/player.py` | Edited | M | Yes |
| `gridplayer/settings.py` | Edited | M | Yes |
| `gridplayer/utils/cache.py` | Edited | M | Yes |
| `gridplayer/utils/cookies.py` | Edited | `gridplayer/utils/net/cookies.py` | Yes |
| `gridplayer/utils/excepthook.py` | Edited | `gridplayer/dialogs/excepthook.py` | Yes |
| `gridplayer/utils/file_checks.py` | Edited | `gridplayer/utils/media_lists/file_checks.py` | Yes |
| `gridplayer/utils/files.py` | Edited | `gridplayer/utils/media_lists/files.py` | Yes |
| `gridplayer/utils/js_runtime.py` | Edited | `gridplayer/utils/ytdlp/js_runtime.py` |  |
| `gridplayer/utils/keepawake.py` | Edited | `gridplayer/utils/system/keepawake.py` | Yes |
| `gridplayer/utils/list_progress.py` | Edited | `gridplayer/utils/media_lists/list_progress.py` | Yes |
| `gridplayer/utils/local_server.py` | Edited | `gridplayer/utils/net/local_server.py` | Yes |
| `gridplayer/utils/log_config.py` | Edited | M | Yes |
| `gridplayer/utils/network.py` | Edited | `gridplayer/utils/net/network.py` |  |
| `gridplayer/utils/network_drive.py` | Added | - |  |
| `gridplayer/utils/next_file.py` | Edited | `gridplayer/utils/media_lists/next_file.py` |  |
| `gridplayer/utils/performance.py` | Added | - |  |
| `gridplayer/utils/qt.py` | Edited | M |  |
| `gridplayer/utils/safe_write.py` | Added | - |  |
| `gridplayer/utils/single_instance.py` | Edited | `gridplayer/utils/system/single_instance.py` | Yes |
| `gridplayer/utils/stream_proxy/m3u8.py` | Edited | M | Yes |
| `gridplayer/utils/stream_proxy/segment.py` | Added | - |  |
| `gridplayer/utils/stream_proxy/server.py` | Edited | M | Yes |
| `gridplayer/utils/stream_proxy/session.py` | Edited | M | Yes |
| `gridplayer/utils/stream_proxy/stream_proxy.py` | Edited | M | Yes |
| `gridplayer/utils/stream_proxy/wrappers.py` | Edited | M | Yes |
| `gridplayer/utils/streamlink_plugins.py` | Added | - |  |
| `gridplayer/utils/url_resolve/ad_media.py` | Added | - |  |
| `gridplayer/utils/url_resolve/resolver_base.py` | Edited | M | Yes |
| `gridplayer/utils/url_resolve/resolver_browser.py` | Added | - |  |
| `gridplayer/utils/url_resolve/resolver_streamlink.py` | Edited | M | Yes |
| `gridplayer/utils/url_resolve/resolver_yt_dlp.py` | Edited | M | Yes |
| `gridplayer/utils/url_resolve/site_cookies.py` | Added | - |  |
| `gridplayer/utils/url_resolve/static.py` | Edited | M |  |
| `gridplayer/utils/url_resolve/stream_detect.py` | Edited | M | Yes |
| `gridplayer/utils/url_resolve/url_resolve.py` | Edited | M | Yes |
| `gridplayer/utils/video_errors.py` | Edited | `gridplayer/utils/errors/video_errors.py` |  |
| `gridplayer/utils/youtube_probe.py` | Added | - |  |
| `gridplayer/utils/ytdlp_checkup.py` | Edited | `gridplayer/utils/ytdlp/ytdlp_checkup.py` | Yes |
| `gridplayer/utils/ytdlp_trial.py` | Edited | `gridplayer/utils/ytdlp/ytdlp_trial.py` |  |
| `gridplayer/utils/ytdlp_update.py` | Edited | `gridplayer/utils/ytdlp/ytdlp_update.py` |  |
| `gridplayer/version.py` | Edited | - |  |
| `gridplayer/vlc_player/in_process.py` | Added | - |  |
| `gridplayer/vlc_player/instance.py` | Edited | M |  |
| `gridplayer/vlc_player/player_base.py` | Edited | M |  |
| `gridplayer/vlc_player/player_base_threaded.py` | Edited | M | Yes |
| `gridplayer/vlc_player/video_driver_base_threaded.py` | Edited | M | Yes |
| `gridplayer/widgets/custom_menu.py` | Edited | M | Yes |
| `gridplayer/widgets/resolver_patterns_list.py` | Edited | M | Yes |
| `gridplayer/widgets/shared_frame.py` | Added | - |  |
| `gridplayer/widgets/video_block.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_audio.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_buffering.py` | Edited | M |  |
| `gridplayer/widgets/video_block_recovery.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_screenshot.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_status.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_stream.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_subtitles.py` | Edited | M | Yes |
| `gridplayer/widgets/video_block_sync.py` | Edited | M |  |
| `gridplayer/widgets/video_driver_base.py` | Edited | `gridplayer/drivers/base.py` | Yes |
| `gridplayer/widgets/video_frame_mpv.py` | Edited | M | Yes |
| `gridplayer/widgets/video_frame_vlc_hw.py` | Edited | M | Yes |
| `gridplayer/widgets/video_frame_vlc_hw_sp.py` | Edited | M | Yes |
| `gridplayer/widgets/video_frame_vlc_sw.py` | Edited | M | Yes |
| `gridplayer/widgets/video_frame_vlc_sw_sp.py` | Edited | M | Yes |
| `gridplayer/widgets/video_overlay.py` | Edited | M | Yes |
| `gridplayer/widgets/video_overlay_elements.py` | Edited | D | Yes |
| `justfile` | Edited | M |  |
| `pyproject.toml` | Edited | M |  |
| `scripts/chocolatey/chocolateyInstall.portable.ps1` | Edited | - |  |
| `scripts/prerelease_notes.py` | Added | - |  |
| `scripts/pyinstaller/build_mac.sh` | Edited | - |  |
| `scripts/pyinstaller/build_win.sh` | Edited | - |  |
| `scripts/pyinstaller/pyinstaller_mac.spec` | Edited | M |  |
| `scripts/pyinstaller/pyinstaller_win.spec` | Edited | M |  |
| `scripts/windows/build_packages.sh` | Edited | - |  |
| `scripts/windows/ci_unpack_vlc.sh` | Edited | - |  |
| `scripts/windows/generate_file_associations.py` | Edited | - |  |
| `scripts/windows/installer.iss` | Edited | - |  |
| `tests/conftest.py` | Edited | M | Yes |
| `tests/real_app/bench/make_browser_hls.py` | Added | - |  |
| `tests/real_app/browser_alternates.py` | Added | - |  |
| `tests/real_app/browser_churn.py` | Added | - |  |
| `tests/real_app/browser_discovery.py` | Added | - |  |
| `tests/real_app/browser_grid.py` | Added | - |  |
| `tests/real_app/browser_interactive.py` | Added | - |  |
| `tests/real_app/browser_pressure.py` | Added | - |  |
| `tests/real_app/browser_recovery.py` | Added | - |  |
| `tests/real_app/browser_recovery_streamlink.py` | Added | - |  |
| `tests/real_app/browser_segments.py` | Added | - |  |
| `tests/real_app/driver.py` | Edited | M |  |
| `tests/real_app/dual_1440p.py` | Added | - |  |
| `tests/real_app/live_discontinuity.py` | Added | - |  |
| `tests/real_app/live_stall.py` | Added | - |  |
| `tests/real_app/performance.py` | Added | - |  |
| `tests/real_app/playback_statistics.py` | Added | - |  |
| `tests/real_app/scenarios/external_audio_jump.py` | Edited | M |  |
| `tests/real_app/scenarios/missing_files.py` | Added | - |  |
| `tests/real_app/scenarios/mpv_subtitles.py` | Edited | M |  |
| `tests/real_app/scenarios/tls_untrusted.py` | Edited | M |  |
| `tests/real_app/seek_renewal.py` | Added | - |  |
| `tests/real_app/startup_refusal.py` | Added | - |  |
| `tests/real_app/streamlink_plugin.py` | Added | - |  |
| `tests/real_app/test_scenarios.py` | Edited | M |  |
| `tests/test_browser_feed.py` | Added | - |  |
| `tests/test_browser_resolver.py` | Added | - |  |
| `tests/test_buffering_spinner.py` | Edited | M |  |
| `tests/test_cell_mime.py` | Edited | M | Yes |
| `tests/test_close_teardown.py` | Edited | M |  |
| `tests/test_cookies_applied.py` | Edited | M |  |
| `tests/test_cookies_store.py` | Edited | M |  |
| `tests/test_drag_n_drop.py` | Edited | M | Yes |
| `tests/test_driver_choices.py` | Edited | M | Yes |
| `tests/test_file_checks.py` | Edited | M | Yes |
| `tests/test_keepawake_windows.py` | Added | - |  |
| `tests/test_log_kept.py` | Added | - |  |
| `tests/test_managers_playlist.py` | Edited | M | Yes |
| `tests/test_media_list_dialog.py` | Edited | M |  |
| `tests/test_media_lists.py` | Edited | M | Yes |
| `tests/test_menu.py` | Edited | M | Yes |
| `tests/test_network_applied.py` | Edited | M |  |
| `tests/test_network_drive.py` | Added | - |  |
| `tests/test_next_file.py` | Edited | M |  |
| `tests/test_overlay_chapters.py` | Edited | M |  |
| `tests/test_performance.py` | Added | - |  |
| `tests/test_pictures.py` | Edited | M | Yes |
| `tests/test_playback_stats.py` | Added | - |  |
| `tests/test_player_let_go.py` | Added | - |  |
| `tests/test_playlist_file_names.py` | Added | - |  |
| `tests/test_prerelease_notes.py` | Added | - |  |
| `tests/test_process_crash.py` | Edited | M |  |
| `tests/test_recent_order.py` | Added | - |  |
| `tests/test_resolver_order.py` | Edited | M | Yes |
| `tests/test_resolver_streamlink.py` | Added | A | Yes |
| `tests/test_resolver_streamlink_fetching.py` | Added | - |  |
| `tests/test_resolver_streamlink_lookup.py` | Added | - |  |
| `tests/test_resolver_yt_dlp_offline.py` | Added | - |  |
| `tests/test_resolver_yt_dlp_playlists.py` | Edited | M |  |
| `tests/test_resolver_yt_dlp_streams.py` | Edited | M |  |
| `tests/test_safe_write.py` | Added | - |  |
| `tests/test_screenshots.py` | Edited | M | Yes |
| `tests/test_self_check.py` | Edited | M |  |
| `tests/test_settings.py` | Edited | M | Yes |
| `tests/test_settings_js_runtime.py` | Edited | M |  |
| `tests/test_settings_sections.py` | Edited | M | Yes |
| `tests/test_shared_frame.py` | Added | - |  |
| `tests/test_single_instance.py` | Added | A | Yes |
| `tests/test_stream_detect_hls_live.py` | Edited | M |  |
| `tests/test_stream_proxy_direct.py` | Edited | M | Yes |
| `tests/test_stream_proxy_lets_go.py` | Added | - |  |
| `tests/test_stream_proxy_pieces.py` | Edited | M | Yes |
| `tests/test_stream_proxy_playlists.py` | Edited | M |  |
| `tests/test_stream_proxy_refresh.py` | Edited | M | Yes |
| `tests/test_stream_site_cookies.py` | Added | - |  |
| `tests/test_streamlink_plugins.py` | Added | - |  |
| `tests/test_streams_fit_to_height.py` | Edited | M | Yes |
| `tests/test_subtitles_are_reachable.py` | Edited | M |  |
| `tests/test_sync_offset.py` | Edited | M |  |
| `tests/test_tray.py` | Edited | M | Yes |
| `tests/test_url_resolve_cleanup.py` | Edited | M |  |
| `tests/test_video_block_chapters.py` | Edited | M |  |
| `tests/test_video_block_external_audio.py` | Edited | M |  |
| `tests/test_video_block_network_retry.py` | Edited | M |  |
| `tests/test_video_block_quality_adapt.py` | Edited | M |  |
| `tests/test_video_block_stalls.py` | Edited | M | Yes |
| `tests/test_video_block_subtitles.py` | Edited | M |  |
| `tests/test_video_errors.py` | Edited | M | Yes |
| `tests/test_video_frame_vlc_hw_cleanup.py` | Edited | - |  |
| `tests/test_vlc_options.py` | Added | - |  |
| `tests/test_windows_package.py` | Added | - |  |
| `tests/test_working_folder.py` | Added | - |  |
| `tests/test_ytdl_js_runtimes.py` | Edited | M |  |
| `tests/test_ytdlp_checkup.py` | Edited | M |  |
| `tests/test_ytdlp_update.py` | Edited | M |  |
| `uv.lock` | Edited | M |  |
