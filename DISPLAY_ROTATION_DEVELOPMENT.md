# Display rotation offset (#1066): development log

Status as of 2026-12-12: the simulator is done, and the device firmware builds. **No hardware validation yet.**

## Baseline

| Item | Value |
|---|---|
| Baseline commit | `27fe64d9` (upstream `jniebuhr/gaggimate` master, `v1.10.0-13-g27fe64d9`) |
| Branch | `feat/display-tilt-offset-1066` |
| LVGL | 8.4.0 (`lvgl/lvgl @ 8.4.0` in `display` and `display-sim`) |
| Display target | `env:display`, board `LilyGo-T-RGB`, 480×480 round panel, 16 MB flash, PSRAM, `espressif32@6.12.0` |
| `lv_conf.h` | `LV_COLOR_DEPTH 16`, `LV_COLOR_SCREEN_TRANSP 0`, `LV_MEM_CUSTOM 1` (`ps_malloc`), `LV_LAYER_SIMPLE_BUF_SIZE 24 KiB`, default theme on |
| Device draw buffers | Full screen (480×480×2 B) in PSRAM; `direct_mode` where the panel supports it, otherwise two buffers (`drivers/common/LV_Helper.cpp`) |

Baseline simulator: builds in about 9 s from clean. The only warnings are pre-existing `-Wformat` ones in `sim/platform/esp_log.h`. A first boot shows the welcome screen. A 4 s screenshot run uses about 92 MB RSS.

## How the UI is put together (relevant parts)

- The screens are EEZ-generated (`ui/default/eez/screens.c`). `ui_init()` → `create_screens()` installs LVGL's default theme, then creates the screens with `lv_obj_create(NULL)`. Some screens are created on demand later (`eez_flow_set_create_screen_func`).
- `DefaultUI::setupPanel()` initialises the UI. `DefaultUI::loop()` runs on the LVGL task: the rerender path runs every 2.5 s idle (or sooner when flagged), and `lv_task_handler()` runs every pass.
- Screens change through `eez_flow_set_screen` / `lv_scr_load_anim`. Nothing uses `lv_layer_top()`/`lv_layer_sys()`; there are no msgboxes, dropdowns or keyboards. Widgets used: label, img, imgbtn, btn, bar, chart, meter, qrcode, obj.
- Input: one pointer indev. Gestures come only through `action_on_screen_swipe` (`eez/actions.cpp`): swipe up opens the menu, left/right switches profiles.
- Settings: `Property<T>` in `core/Settings.h` (NVS), exposed through `WebUIPlugin` GET/POST `/api/settings` and edited in `web/src/pages/Settings/tabs/GeneralTab.jsx`.

## Design decisions

1. **Rotate each screen, not the display.** All screens share one `lv_style_t` with `transform_angle` and a 50 % pivot. LVGL 8.4 then rotates natively:
   - Rendering: `refr_obj` renders a transform layer.
   - Invalidation: `lv_obj_invalidate_area` transforms through all ancestors.
   - Hit-testing: `lv_indev_search_obj` inverse-transforms the point.
   - Scrolling: `lv_indev_scroll` inverse-transforms the drag vector.

   No custom framebuffer rotation, and no LVGL upgrade.
2. **A child theme reaches every screen.** `DisplayRotation::init()` runs after `ui_init()`. It styles every existing screen and wraps the active theme, so screens created later (parentless objects) get the style in the theme's apply callback. It must run after `ui_init()`, because the generated `create_screens()` installs its own theme. The first attempt failed for exactly that reason. Generated EEZ code is untouched.
3. **The 0° bypass is native.** At angle 0, `calculate_layer_type()` returns `LV_LAYER_TYPE_NONE`, so there's no layer and no allocation. The bench shows identical 0° timings.
4. **No clipping on the round panel.** Rotating about the centre keeps every pixel's distance from the centre, so the visible 480 px circle maps onto itself at any angle. The only uncovered areas are the square's corners, which are outside the visible circle.
5. **Gesture fix, backed by evidence.** LVGL classifies gestures from the raw panel motion (`indev_gesture`, `lv_indev.c`). Measured direction for a swipe "up" relative to the UI: correct (TOP) at 0/10/30°; wrong at 60° and 90° (RIGHT), at 180° (BOTTOM) and at −90° (LEFT). `DisplayRotation::gestureDir()` inverse-rotates LVGL's `gesture_sum` and classifies it the same way LVGL does. After the fix the menu opens at 0, 30, 60, 90, 180, −90 and −135°. Negative control: at 90° a UI-left swipe doesn't open the menu, so there's no double correction. Taps, scrolling and hit-testing needed no correction.
6. **The setting is the source of truth.** `displayRotationOffset` is stored as NVS key `disp_rot`, an int with default 0, clamped to −180…180 in `Settings::setDisplayRotationOffset`. `DefaultUI::applyTheme()` (LVGL task) calls `DisplayRotation::setAngle()`, which does nothing if the angle hasn't changed. `settings:changed` flags a rerender, so a web save applies immediately. Older settings without the key read as 0.
7. **Simulator tooling (sim-only).**
   - Arrow keys change the angle by ±1°, Shift+arrows by ±10°, and `r` resets it. All of them change the setting.
   - `--script <file>`: `wait`, `down`, `move`, `up`, `tap`, `angle`, `shot`, `bench`, `quit`. This makes UI tests repeatable.

Rejected or unnecessary, in fallback order: a dedicated root container (screens already cover the full display with no padding, and the screen root transforms fine), coordinated layers (no overlays), snapshot/canvas and custom framebuffer rotation (native transforms work).

## Commits

```
5445fbc8 feat(display): Rotate the UI by a configurable offset (#1066)
5763d0a7 fix(display): Read swipe directions in the rotated UI's frame (#1066)
63447f0f feat(sim): Arrow keys change the display rotation offset (#1066)
```

Pushed to `origin` (github.com/fipsi7/gaggimate) as `feat/display-tilt-offset-1066`, the future PR branch. The proof of concept (hardcoded 5°), the fixes to it and a later cleanup were folded into these three commits. Each one builds. The simulator's `--script` mode and `bench` command, GOALS.md, these logs and `scripts/dev/sim-rotation-check.py` are dev-only commits on the local `dev/display-rotation-1066` branch. Screenshots and other test output aren't kept in git.

## Build and test commands

```bash
export PATH=$HOME/.platformio/penv/bin:$PATH
source ~/.nvm/nvm.sh && nvm use            # Node from .nvmrc for the web UI
scripts/build_webui.sh                     # embeds the web UI (needed for the sim and device web UI)
git fetch --no-write-fetch-head https://github.com/jniebuhr/gaggimate 'refs/tags/v*:refs/tags/v*'  # else the version string is empty
pio run -e display-sim && pio run -e display && pio run -e display-headless && pio run -e controller
pio test -e native
# Rotation regression in the simulator (~8 min; exit code 1 on failure; system python3 with Pillow):
/usr/bin/python3 scripts/dev/sim-rotation-check.py --out /tmp/gm-rotation   # --only taps,gestures,setting,tour
# Ad-hoc simulator UI tests: run from an empty directory for fresh state (sim_data/ is relative to the cwd)
.pio/build/display-sim/program --script my-test.txt     # commands: see the comment above SimScript in sim/main.cpp
```

`sim-rotation-check.py` checks taps at 45°, swipes at seven angles (including a negative check), the API clamp and persistence, and writes a screen tour for review. Mutation check: with the swipe fix disabled it fails at 60, 90, 180, −90 and −135°, as measured by hand. To skip the welcome screen in a test state, set `"setup_ok":"1"` in `sim_data/nvs/controller.json`.

## Results (simulator)

| Check | Result |
|---|---|
| Arbitrary angles render around the centre (5, 45, −15, 1, 15, 90, 180, −5, −135) | Pass |
| Tap at the rotated position hits the widget, tap at the unrotated position misses (45°) | Pass |
| Screen tour at 0, +5, −5, 45°: standby, brew, menu, steam, water, grind, info, adjust profile, brewing with live chart (navigated by rotated taps) | Pass. 36 screenshots, no stale pixels or clipping inside the circle |
| Swipe gestures in the UI frame at 0…±180° | Pass after the fix (see decision 5) |
| Live angle changes (0→45→−15, keys, web save) | Pass, clean repaint |
| Web → setting → rendering: POST 7, 999→180, −500→−180, `abc`→0, 12; persists across restart; old settings read as 0 | Pass |
| Web form: loads the stored value, Save −7 rotates the display, Reset + Save → 0 | Pass (Playwright + system Chrome) |
| `pio test -e native` | 76 passed, 7 skipped (unchanged) |
| Builds: display-sim, display, display-headless, controller | Pass |
| Flash/RAM vs master with identical web assets | +684 B flash, +64 B static RAM |

Full-screen redraw benchmark (`bench 200` script command, x86-64, median):

| Angle | 0 | 1 | 5 | 15 | 45 | 90 | 180 | −5 |
|---|---|---|---|---|---|---|---|---|
| Standby (ms) | 1.00 | 2.9 | 2.8 | 2.8 | 2.7 | 2.6 | 2.7 | 2.7 |
| Brewing (ms) | 1.4 | 3.2 | 3.2 | 3.3 | 3.2 | 3.3 | 3.1 | 3.4 |

Any non-zero angle costs about 2.4–2.8× the 0° redraw, independent of the angle, with no RSS growth. **This doesn't predict ESP32 performance.**

## Known limits and open points

- **Memory:** each refresh of a rotated screen allocates a transform layer the size of the dirty area. For the opaque screen that's 2 B/px, up to 480×480×2 = 460,800 B for a full-screen refresh. It's allocated from PSRAM with `ps_malloc`, zero-filled and freed again. If an allocation fails, LVGL skips drawing that screen for the frame. Must be measured on the device (free and largest PSRAM block).
- **Performance:** on the ESP32-S3 the software rotation of a full 480×480 layer may be noticeably slow. Brew graph and gauge animations need on-device frame-time measurements before this can ship.
- Text and images are resampled when rotated. That's slightly softer than at 0° and expected.
- Simulator-only: the corners outside the circle show the display background behind the rotated square. They're masked like the bezel, so not a defect.

## Experiment: rotation at the display flush (`exp/display-rotation-flush`)

Prompted by `ROTATION_OPTIMIZATION.md` (reported lag with LVGL object transforms). Replaces decisions 1, 2, 3 and 5:

- LVGL renders the UI unrotated, exactly as at 0°. `DisplayRotation::flush()` sits in the display's flush callback (`LV_Helper.cpp`, sim `SdlDriver.cpp`). It copies each flushed area into a persistent unrotated frame. On the last flush of a refresh it maps the rotated outline of each redrawn area (`inv_areas` of `_lv_refr_get_disp_refreshing()`) back to that frame, nearest neighbour in Q16 fixed point, and pushes the result. Direct-mode drivers (AMOLED) already hold the whole frame in LVGL's buffer and get the full rotated frame.
- `DisplayRotation::toLogical()` rotates touch points back in the touch read callback, so LVGL's hit-testing, scrolling and gestures all work in the UI frame. `gestureDir()`, the theme hook and `init()` are gone, `actions.cpp` is back to upstream.
- Memory: two 450 KiB PSRAM buffers (frame and output), allocated when the angle becomes non-zero, freed at 0°. No per-frame allocation. If allocation fails, the UI stays unrotated (LV_LOG_WARN).
- Angle change: full redraw, since rotating needs a complete frame.

Results (simulator): `sim-rotation-check.py` passes (taps, gestures 0…±180°, setting, tour at 0/±5/45° visually correct). A/B full-redraw bench, same machine, median ms:

| Screen | 0° old/new | 1° old/new | 5° old/new | 45° old/new | 90° old/new |
|---|---|---|---|---|---|
| Standby | 1.02 / 1.06 | 2.66 / 1.42 | 2.70 / 1.43 | 2.70 / 1.43 | 2.64 / 1.41 |
| Brewing | 1.34 / 1.34 | 3.17 / 2.23 | 3.20 / 2.00 | 3.15 / 1.93 | 3.08 / 1.77 |

Rotation overhead drops from about +1.7 ms to +0.4–0.9 ms. Builds display, display-headless, display-sim pass; `pio test -e native` 76 passed, 7 skipped. Nearest neighbour: text edges are slightly jagged at odd angles, readable. On the ESP32 the hot loop reads PSRAM at scattered addresses; device frame times are still open.

## Hardware measurements and the direct-mode backend (2026-12-14)

Device: T-RGB display (ESP32-S3 rev v0.2, 240 MHz, 8 MB PSRAM), GaggiMate Pro Rev 1.1 controller v1.10.0. Test firmware in app1, official v1.10.0 kept in app0 (`OTA_DEPLOYMENT.md`, backup in `~/gaggimate-backup/`). Measurement code: branch `exp/hw-measure` (LVGL `monitor_cb` + flush timing + heap, logged over USB serial every 10 s; on-device loop benchmark `DisplayRotationBench.cpp`).

| Full-screen redraw, time to send to the panel | 0° | 5° | 45° |
|---|---|---|---|
| Separate frame copy + full output buffer | ~30 ms | 91 ms | ~90 ms |
| 16-row stripes in internal RAM (rejected) | 25–34 ms | 83–85 ms | 86–87 ms |
| Direct mode + -O2 loop (PR) | 30 ms | 69–71 ms | 71 ms |

- On-device loop benchmark, full 480×480 frame PSRAM → PSRAM: `memcpy` 23.1 ms; current loop 33 ms; -O2 28–29 ms; -O2 without range check: same; row runs 27–29 ms but 42 ms at 45°. All variants pixel-identical. **The rotation is PSRAM-bandwidth bound**, so the lever is removing passes, not tuning the loop.
- Rejected: stripes (−6 %, but 15 KB internal RAM; the largest internal block fell to 24.5 KB). Row runs (worse at steep angles).
- Kept: direct mode while rotated removes the frame copy (one PSRAM pass, 450 KiB) and -O2 on the loop. Overhead per full screen ~60 → ~40 ms; small updates ~370 → ~200 ns per changed pixel. Hands-on at 10°: "feels better".
- Possible next step, not in the PR: render straight into the panel framebuffer (removes the driver's copy, ~23 ms per full screen). IDF 4.4 has no API for the RGB panel's framebuffer address.
- Side notes: opening the USB serial port resets the board (USB-Serial/JTAG). One boot fell back to the setup hotspot after the router needed two auth attempts (STA connected 0.8 s after the 14 s setup timeout); unrelated to the rotation, the next boot at the same angle joined normally.
