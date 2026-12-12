# GaggiMate — Arbitrary Display Rotation

## Objective and scope

Implement fine-angle UI rotation for mechanical touchscreen misalignment, starting with the SDL2 simulator and subsequently validating on the developer's GaggiMate Classic (Standard) machine using OTA deployment.

- Repository: https://github.com/jniebuhr/gaggimate
- Feature request: https://github.com/jniebuhr/gaggimate/issues/1066
- Suggested branch: `feat/display-tilt-offset-1066`
- Prefer native LVGL 8.4 object transformations; avoid custom framebuffer rotation unless experiments establish a need.
- Proposed range: −180° to +180°, in 1° steps; default 0°; persistent setting and web UI control.
- Rotate around the physical display center; preserve touch accuracy, gestures, overlays and existing machine functionality.
- Keep controller firmware, thermal regulation, pump control and safety mechanisms unchanged.

All paths, commands, hardware assumptions and OTA capabilities below must be checked against the actual checkout and installed firmware. No hardware validation has yet been performed.

## 1. Repository inspection and simulator baseline

Inspect `AGENTS.md`, `platformio.ini`, `sim/README.md`, simulator drivers, `src/display/ui/`, `src/display/lv_conf.h`, physical display drivers and existing configuration infrastructure. Record the baseline commit and installed LVGL version (previously identified as 8.4.0).

Identify UI initialization, screen lifecycle, common containers, screen transitions, overlay layers, input callbacks, LVGL task synchronization and settings serialization.

Typical Linux setup (verify against repository documentation):

```bash
sudo apt install build-essential pkg-config libsdl2-dev
# Install PlatformIO and additional documented dependencies if necessary.
pio run -e display-sim
pio run -e display-sim -t run
```

Build and run the unmodified simulator first. Capture screenshots, startup behavior, CPU and memory consumption, rendering timings, interactions and pre-existing warnings. Do not proceed until baseline functionality is understood.

## 2. Minimal native LVGL proof of concept

LVGL 8.4 provides `lv_obj_set_style_transform_angle()` (tenths of a degree) and pivot style properties. Unlike display rotation APIs, these support arbitrary angles. A transformed parent can include its children in the rendered layer. Whether every GaggiMate widget and input path behaves correctly must be established experimentally.

Start with a hardcoded 5° rotation on an existing full-screen UI container. If necessary, introduce a dedicated parent. Do not assume the screen root itself supports the desired transformation.

Illustrative code, not a drop-in patch:

```cpp
static void applyDisplayRotation(lv_obj_t* root, int16_t angleDeg)
{
    lv_obj_update_layout(root);
    lv_obj_set_style_transform_pivot_x(root, lv_obj_get_width(root) / 2, LV_PART_MAIN);
    lv_obj_set_style_transform_pivot_y(root, lv_obj_get_height(root) / 2, LV_PART_MAIN);
    lv_obj_set_style_transform_angle(root, angleDeg * 10, LV_PART_MAIN);
    lv_obj_invalidate(root);
}
```

Run LVGL calls on the existing UI task or under its existing synchronization mechanism. Ensure the container covers the logical screen, has no unwanted padding, border or scrolling, and preserves background and layout. Confirm the rotation sign visually.

Inspect `LV_COLOR_SCREEN_TRANSP`, `LV_COLOR_DEPTH`, layer buffer size options and custom memory allocation. Do not automatically enable screen transparency: first test the current configuration and change only what the actual LVGL implementation requires.

Test 0°, ±1°, ±5°, ±15°, 45°, 90° and 180°. Optionally add simulator-only keyboard controls: arrows for ±1°, Shift+arrows for ±10°, R to reset. Keep these out of production input handling.

**Gate:** Demonstrate arbitrary-angle rendering and basic touch interaction in the simulator before proceeding. Commit the minimal experiment separately and record findings.

## 3. Integrate the entire UI

Prefer a small shared helper consistent with project conventions, for example `setAngle()`, `getAngle()` and `apply(root)`. Preserve the configured angle across screen creation, destruction and transitions. Use a zero-degree bypass that avoids unnecessary transformed-layer allocation.

Inspect `lv_layer_top()`, `lv_layer_sys()`, `lv_scr_act()`, `lv_scr_load()` and `lv_scr_load_anim()`. Ensure applicable overlays, dialogs, notifications and errors rotate around the same display center without double rotation. Do not indiscriminately transform debugging indicators or cursors.

Validate main screen, settings, profile selection, brew graphs, steam controls and standby. Check clipping near circular display boundaries, stale pixels, backgrounds and transition artifacts. The rectangular simulator framebuffer may expose pixels outside the physical circular visible area; distinguish these from actual defects.

## 4. Input validation

Test buttons, sliders, switches, long presses, dragging, scrolling, swipes, dropdowns, dialog dismissal and edge touch positions. LVGL supports transformed hit-testing, but gesture direction and widget-specific coordinate processing require verification.

Only introduce manual input correction if evidence establishes a need. For physical coordinates relative to the center, the inverse rotation is:

```cpp
correctedX = centerX + cosTheta * x + sinTheta * y;
correctedY = centerY - sinTheta * x + cosTheta * y;
```

Do not apply a global inverse transformation if LVGL already corrects those coordinates. Test nested objects and gestures independently.

## 5. Settings and web UI

Proposed setting: `displayRotationOffset`, signed integer degrees, default 0. Follow existing naming conventions and configuration endpoints. Validate range, support old settings, persist across reboot and apply during UI initialization. Prefer live updates via the existing thread-safe UI mechanism.

Web UI label: **Display rotation offset**. Description: Adjust the display orientation to compensate for touchscreen mounting misalignment. Provide 1° increments, numeric input or slider, reset to 0°, and live preview if supported. Keep frontend and firmware validation consistent. Test the complete web-to-settings-to-rendering path in the simulator where supported.

## 6. Simulator performance and regression testing

For a 466 × 466 display (verify actual model), illustrative full-screen buffer sizes are RGB565 424 KiB, RGB565 plus alpha 636 KiB, and ARGB8888 848 KiB. These are not measured LVGL allocations. Transformed layers may require a large contiguous intermediate buffer; check actual allocation behavior and PSRAM use.

Compare 0°, 1°, 5°, 15°, 45° and 90° for static and animated screens. Record refresh duration, FPS, CPU, memory, input responsiveness, allocation failures and repeated angle changes. Verify settings serialization, invalid input handling and persistence. Capture screenshots at 0°, +5°, −5° and 45°. Build relevant headless and hardware targets to detect regressions.

If performance is inadequate, investigate unnecessary transformed objects, PSRAM placement, opaque intermediate layers where supported, invalidation and animation behavior, then exact right-angle optimizations. Fallback order: existing common container, dedicated root, coordinated layers, LVGL snapshot/canvas, custom framebuffer rotation as last resort. Document why each rejected approach failed. Do not upgrade LVGL solely for this feature.

## 7. Physical hardware and OTA preparation

Target: developer's assembled GaggiMate Classic (Standard), Wi-Fi connected, with circular touchscreen. Verify actual display model, resolution, flash, PSRAM, firmware versions and communication protocol compatibility. Do not assume the installed firmware accepts custom OTA images.

Discover the device using its configured hostname/IP. The following hostname is a candidate, not confirmed for this machine:

```bash
getent hosts gaggimate.local
avahi-browse -art
curl --fail http://gaggimate.local/
```

Record the original display and controller versions and corresponding upstream commit/tag. Prefer developing against the same release. Export settings, profiles and shot history where supported; obtain known-good official firmware and establish USB recovery before experimental flashing. Confirm normal controller communication.

Inspect `platformio.ini` and build documentation for the correct display target; a likely command is:

```bash
pio run -e display-sim
pio run -e display
sha256sum .pio/build/display/firmware.bin
```

Verify the actual build environment, web UI bundling, application artifact and partition size. Record commit hash, build version, timestamp and SHA-256. Do not deploy bootloader, partition table or controller images for this feature.

## 8. Establish a supported OTA workflow

Inspect the current OTA implementation, release scripts and CI (candidate locations: `lib/OTA/`, `scripts/release.sh`, `.github/workflows/`, `.github/actions/upload-firmware/`, display web UI plugin). Determine discovery channels, custom release support, manifest signatures, TLS, firmware integrity, hardware and protocol compatibility checks, partition selection, controller update coupling and rollback behavior.

Evaluate supported methods in order of suitability: authenticated custom upload through web UI, custom firmware URL, fork/release selection, existing development OTA endpoint or PlatformIO network upload. Do not assume ArduinoOTA is available. Do not invent endpoints.

Inspect `scripts/release.sh` before running it, including accepted arguments, Git remote, tag and publishing behavior. Use a personal fork and unique experimental tags such as `rotation-test-001`. A fork release alone may not be discoverable or trusted by the stock OTA client. Never disable TLS or signature verification or impersonate the official service.

If no supported custom OTA path exists, consider a separate development-only OTA configuration installed once through USB, then subsequent OTA-only iterations. Reuse existing updater logic and a dedicated trusted development signing key or supported authenticated update mechanism. Require explicit authentication, authenticity and integrity verification, target and size validation, version compatibility and inactive application partition use. Preserve production OTA, settings and controller firmware. Keep this infrastructure out of the rotation PR unless upstream explicitly wants it.

Optional helper scripts: `scripts/dev/build-display.sh`, `package-display.sh`, `deploy-display-ota.sh`, `collect-hardware-stats.sh`. Deployment should default to dry-run and print target, artifact, checksum and expected firmware version. Example **proposed**, not existing interface:

```bash
./scripts/dev/deploy-display-ota.sh --host gaggimate.local \
    --firmware .pio/build/display/firmware.bin --dry-run
```

## 9. Safe physical deployment

Before every OTA deployment, obtain developer approval. Ensure the machine is idle, cooled, not brewing, heating, steaming or pumping; temporarily disable automatic wake schedules. Verify stable Wi-Fi, correct image and compatibility, sufficient space and a documented recovery path. Maintain physical access to the power switch and supervise the machine.

Deploy only the display application through the verified OTA mechanism. Do not trigger a combined controller update. Do not interrupt power during flashing. After reboot, verify the expected experimental version, controller connection, temperature telemetry, preserved settings and web UI availability. On the first experimental installation, rotation should default to 0° if no saved rotation exists. Verify no unintended heating or pump activation. Stop testing and power off immediately if unexpected actuator behavior occurs.

## 10. Embedded instrumentation and benchmark

Reuse existing diagnostic APIs or add development-only aggregated metrics: firmware version, rotation angle, refresh and LVGL handler timings, FPS, free/minimum heap, free PSRAM, largest PSRAM block, controller connection and heartbeat age, protocol version, uptime and reset reason. Avoid per-pixel logging. Keep LVGL thread safety and watchdog behavior intact.

Use the official firmware and the experimental build at 0° as baselines. Compare 0°, ±1°, ±5°, 10°, 15°, 45°, 90°, 180° using equivalent static and animated workloads. Record median, mean, p95, p99 and maximum refresh times, memory, controller communication latency and resets. Proposed test durations: 60 seconds per representative static/animated workload, 100 screen transitions, 100 angle changes, 30-minute standby endurance. Use simulated or non-actuating workloads for automated repetitions wherever possible.

Define performance acceptance thresholds from the measured baseline before evaluating the experimental results. Simulator performance does not establish ESP32 suitability.

## 11. Physical touchscreen and Classic functional regression

Manually test transformed hitboxes at center and edge, menu navigation, profile selection, back navigation, sliders, long presses, swipes, scrolling, dialogs and overlays. Verify gesture directions and absence of double input correction.

Only after idle rendering, memory, input and communication tests pass, perform supervised normal machine operation, starting with water-only tests. Validate the features actually available on the Standard hardware:

| Test | Expected result |
|---|---|
| Standby | No unintended heating or pumping |
| Controller connection and telemetry | Stable, plausible readings |
| Normal heat-up | Original temperature regulation |
| Brew start/stop and timer | Original behavior |
| Brewing graph | Responsive, no artifacts |
| Flush, steam, hot water (as supported) | Normal operation |
| Bluetooth scale / brew by weight (if configured) | Normal updates and termination |
| Physical switches | Original behavior |
| Web UI | Responsive |
| Rotation change and reset | Correct live orientation |
| Reboot | Saved rotation and settings retained |

Do not deliberately trigger hazardous electrical or thermal faults. Use simulator/unit tests or an isolated bench for fault injection. Real espresso extraction is optional after successful water-only testing.

## 12. OTA regression and recovery

Demonstrate experimental installation, correct version after reboot, settings/profile preservation, a second OTA iteration and restoration of official firmware. Verify controller reconnection after restoration. Test bad manifests, corrupt images and interrupted downloads in simulation or on a spare board first; never deliberately interrupt power during flashing of the operational machine.

Do not assume automatic ESP32 rollback is enabled. Verify the bootloader and OTA implementation. Recovery preference: supported official OTA restoration; supported application rollback; USB flashing of known-good official firmware. Preserve settings storage where possible. If internal access is required, disconnect mains and follow installation/service precautions.

Candidate official recovery resources (verify current instructions):
- https://ota.gaggimate.eu/
- https://docs.gaggimate.eu/docs/flashing/

## 13. Acceptance criteria

- Default 0° behavior unchanged, no material performance regression.
- Arbitrary positive/negative angles rotate around the correct center; no clipping or stale pixels within the visible circle.
- All applicable screens and overlays rotate correctly; touch, drag and gestures remain accurate.
- Settings persist across reboot; invalid inputs are handled safely.
- No memory leaks, allocation failures, watchdog resets or unacceptable latency.
- Relevant simulator, display and headless builds pass.
- Classic functions and controller communication remain normal; safety mechanisms unchanged.
- Custom display OTA is reproducible and official firmware restoration is demonstrated.
- Every acceptance item has pass/fail/not-tested status and evidence. Never claim hardware validation from simulator results alone.

## 14. Deliverables and agent policy

Maintain `DISPLAY_ROTATION_DEVELOPMENT.md` with baseline, architecture findings, experimental decisions, build commands, test results and limitations. Produce `HARDWARE_VALIDATION.md` and `OTA_DEPLOYMENT.md` with actual hardware, versions, checksum, procedures, measurements, recovery instructions and acceptance matrix. Save screenshots and logs under `test-results/simulator/`, `test-results/hardware/` and `test-results/performance/`. Prepare a concise upstream PR referencing issue #1066, with small reviewable commits and no unrelated refactoring.

The agent may inspect and modify code, build, run simulator tests, prepare artifacts and scripts, analyze logs and perform authorized read-only device diagnostics. Explicit developer approval is required before flashing, rebooting, changing persistent physical-machine settings, activating heaters or pumps, updating controller firmware, publishing releases or destructive recovery. Physical touchscreen and operational tests require the developer's participation.

Preliminary engineering estimates: 6–10 hours for feature development and simulator integration (including some embedded validation), with roughly 4.5–9.5 hours of additional OTA/instrumentation/hardware work depending on existing support; these estimates overlap and are not measured or a guaranteed schedule.

## References

- https://github.com/jniebuhr/gaggimate
- https://github.com/jniebuhr/gaggimate/issues/1066
- https://github.com/jniebuhr/gaggimate/blob/master/platformio.ini
- https://github.com/jniebuhr/gaggimate/blob/master/sim/README.md
- https://github.com/jniebuhr/gaggimate/blob/master/scripts/release.sh
- https://github.com/lvgl/lvgl/tree/v8.4.0
- https://docs.lvgl.io/8.4/overview/style.html
- https://docs.lvgl.io/8.4/overview/style-props.html
- https://docs.lvgl.io/8.4/porting/display.html

## Initial instruction to the coding agent

Read this entire GOALS.md and inspect the repository. Start with the unmodified SDL2 simulator, establish the baseline, and implement the smallest LVGL-native rotation experiment. Validate rendering and input before integrating settings, web UI or OTA changes. Maintain the development log. Once simulator acceptance passes, build the matching display firmware and establish a verified OTA and rollback procedure for the developer's Classic setup. Do not flash or operate the physical machine without explicit approval. Prefer the least invasive implementation and document evidence for any fallback.
