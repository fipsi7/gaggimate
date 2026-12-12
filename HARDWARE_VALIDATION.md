# Hardware validation: display rotation offset (#1066)

Target: the developer's GaggiMate Classic (Standard), circular touchscreen. **No hardware tests have been run yet.** Simulator results don't count as hardware validation.

## Device record (to be filled from the machine)

| Item | Value | Source |
|---|---|---|
| Display board / panel | _not yet verified_ (expected LilyGo T-RGB, 480×480, ESP32-S3, 16 MB flash, 8 MB PSRAM) | System & Updates, `esptool flash_id` |
| Installed display version | _unknown_ | System & Updates |
| Installed controller version | _unknown_ | System & Updates |
| Hardware string | _unknown_ | System & Updates |
| OTA channel | _unknown_ | System & Updates |
| Partition table matches `OTA_DEPLOYMENT.md` | _unknown_ | backup `partitions.bin` |
| Active slot before the experiment | _unknown_ | backup `otadata` |
| Full backup SHA-256 | _n/a_ | `sha256sum` |
| Experimental image | version, commit, build time, SHA-256: _n/a_ | `git describe`, `sha256sum` |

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
