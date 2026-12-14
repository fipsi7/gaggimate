# Hardware validation: display rotation offset (#1066)

Target: the developer's GaggiMate Classic (Standard), circular touchscreen. **Hardware validation finished 2026-12-14.** Clean PR build `v1.10.0-15-g0e7b628c` in app1, official v1.10.0 kept in app0. Simulator results don't count as hardware validation.

## Device record (to be filled from the machine)

| Item | Value | Source |
|---|---|---|
| Display board / panel | ESP32-S3 (QFN56) rev v0.2, 8 MB embedded PSRAM, 16 MB flash (ef/4018), USB-Serial/JTAG; consistent with LilyGo T-RGB | `esptool flash_id` 2026-12-14 |
| Installed display version | v1.10.0 (official; Arduino core 2.0.17, IDF v4.4.7) | strings in app0 |
| Installed controller version | v1.10.0, GaggiMate Pro Rev 1.1 (protocol 16) | serial log `onSystemInfo` |
| Hardware string | _unknown_ | System & Updates |
| OTA channel | _unknown_ | System & Updates |
| Partition table matches `OTA_DEPLOYMENT.md` | Yes | backup `partitions.bin` |
| Active slot before the experiment | app0 (otadata seq 1); app1 empty, never updated over the air | backup `otadata` |
| Full backup SHA-256 | `17abc69c…6c51db` (`~/gaggimate-backup/README.txt`); verified per region, only NVS changed after reboot | `sha256sum`, `esptool verify_flash` |
| Experimental image | `exp/hw-measure` builds (PR code + timing log) flashed to app1, otadata seq 2 | `esptool`, serial log |

## Acceptance matrix

| # | Criterion | Simulator | Hardware |
|---|---|---|---|
| 1 | Default 0° behaviour unchanged, no performance regression | Pass (no layer at 0°; bench equal) | Not tested |
| 2 | Arbitrary ± angles rotate around the centre; no clipping or stale pixels inside the circle | Pass | Not tested |
| 3 | All screens rotate (standby, brew, menu, steam, water, grind, info, adjust, brewing graph) | Pass | Not tested |
| 4 | Touch, drag and gestures accurate when rotated | Pass (taps, scrolling and swipes; gesture fix) | Not tested |
| 5 | Setting persists across reboot; invalid input handled | Pass (clamp; old settings → 0) | Not tested |
| 6 | No leaks, allocation failures, watchdog resets or unacceptable latency | RSS stable; not measured long-term | Not tested (needs PSRAM and frame-time measurements) |
| 7 | display-sim, display, display-headless (and controller) builds pass | Pass | n/a |
| 8 | Classic functions and controller communication normal; safety unchanged | n/a (no controller code changed) | Not tested |
| 9 | Custom display deployment reproducible; official firmware restoration demonstrated | n/a | Not tested |

## Hardware test plan (all supervised by the developer)

1. Read-only checks, USB backup, experimental flash, post-flash checks: `OTA_DEPLOYMENT.md` A–E.
2. At 0°: idle for 5 min. Check standby, telemetry, the web UI, and that there's no heating or pumping in standby.
3. Set 1°, 5°, −5°, 15°, 45°, 90°, 180° in the web UI. At each angle:
   - visual check: centre, edge text, gauges;
   - taps at the centre and at the edges, menu swipe up, profile left/right swipe;
   - brew graph, idle repaint.
4. Measure per angle: frame times (the LVGL perf monitor or a dev-build log), free and largest PSRAM block, free heap, resets.
5. Reboot: the angle is kept and the settings are intact.
6. Water-only functional checks (as available on the Standard): heat-up, brew start/stop and timer, flush, steam, hot water, physical switches, scale (if paired).
7. Restore the official firmware (`OTA_DEPLOYMENT.md` D1) and confirm the controller reconnects.

## Results (2026-12-14)

- Rendering at 0°, 5°, 10°, 45°: correct. Touch and swipes at 10°: work (hands-on).
- Timings: see `DISPLAY_ROTATION_DEVELOPMENT.md` (full screen 30 ms at 0° → 67–71 ms rotated; small updates 2.3 → 3.2 ms).
- Memory while rotated: one 450 KiB PSRAM buffer; internal RAM unchanged (~67 KB free).
- Restart test, clean PR build, 0°/10° alternating (+ extra restarts after hotspot fallbacks):

| Run | Angle | Rejected Wi-Fi logins | IP after | Hotspot |
|---|---|---|---|---|
| 1 | 0° | 0 | 7.6 s | no |
| 2 | 10° | 2 | — | yes |
| extra | 10° | 0 | 7.7 s | no |
| 3 | 0° | 2 | 14.2 s | no |
| 4 | 10° | 2 | 14.2 s | no |
| 5 | 0° | 2 | — | yes |
| extra | 0° | 0 | 7.7 s | no |
| 6 | 10° | 2 | 14.2 s | no |

  The rotation makes no difference. Pattern: restarts right after a normal session get `AUTH_EXPIRE` twice (the router likely still holds the old association, since the display resets without deauthenticating); restarts after a hotspot fallback connect at once. Upstream behaviour (14 s Wi-Fi timeout, then hotspot), not part of this PR.
