# Display firmware deployment and recovery: GaggiMate Classic (Standard)

Status: **procedure prepared, nothing has been run on the machine yet.** Every step marked 🔒 needs the developer's explicit approval and presence.

## What the installed firmware supports (from the code at `27fe64d9` and later)

| Question | Finding |
|---|---|
| Custom firmware upload in the web UI | **None.** `WebUIPlugin` has no firmware upload endpoint. The only upload is profile images to SD. |
| Custom OTA URL | **None.** `RELEASE_URL` is a compile-time constant, `https://github.com/jniebuhr/gaggimate/releases/`. The only choice is the channel: `latest` (redirect to the newest `v*` release) or `nightly` (`tag/nightly` + `version.txt`). |
| ArduinoOTA / espota (`pio -t upload` over the network) | **Not present** in the firmware. |
| Transport and integrity | HTTPS only, pinned CA bundle (`lib/OTA/certs/ca_roots.pem`), redirect downgrade refused. `esp_ota_end()` verifies the image checksum and appended SHA-256 before switching the boot slot. No vendor signature. |
| Partitions (16 MB) | `nvs 0x9000`, `otadata 0xe000`, `app0 0x10000` (6.25 MB), `app1 0x650000` (6.25 MB), `spiffs/LittleFS 0xc90000`, `coredump 0xff0000`. The OTA writes the inactive app slot. Settings (NVS) and profiles/history (LittleFS) are not touched. |
| Rollback | No automatic app rollback was found (`esp_ota_mark_app_valid_cancel_rollback` isn't used). The previous image stays in the other slot until the next OTA overwrites it. |
| Version comparison | Semver, newer only. An experimental build reports `v1.10.0-N-g<hash>`, a pre-release, which sorts **below** `v1.10.0`. So the stock updater keeps offering official v1.10.0, and that's a valid way to restore. |
| Controller coupling | The update can be started per component (`display` / `controller`). A display-only update doesn't flash the controller. |

**Consequence:** the first experimental display image must be flashed over **USB**. A fork release alone isn't reachable by the stock OTA client.

## Options for iterations after the first USB flash

1. **USB app-only flash for each iteration (recommended to start).** It's simple, needs no new infrastructure and uses nothing untrusted. It does need USB access to the display board every time.
2. **A development OTA through your fork's releases.** A dev-only build flag would point `RELEASE_URL` at `https://github.com/fipsi7/gaggimate/releases/`. It reuses the existing HTTPS, CA-pinned, image-verified updater, and needs no TLS or signature changes. Each iteration means publishing a fork release with a semver higher than the installed one (🔒 publishing). Restoring the official firmware then goes over USB, or through a fork release that carries the official binaries. It stays out of the rotation PR. **Not implemented yet**; worth doing only if USB access is awkward on your machine.

## Prerequisites

- PlatformIO esptool: `~/.platformio/packages/tool-esptoolpy/esptool.py` (chip `esp32s3`, 921600 baud).
- The display board's USB-C port reachable (on the T-RGB it's on the back of the board; access depends on how your enclosure is built).
- A data-capable USB-C cable. The port shows up as `/dev/ttyACM*` (native USB) or `/dev/ttyUSB*`.

## Procedure

### A. Read-only checks (needs the machine on the network; IP or hostname from you)

1. `curl -s http://<host>/api/settings | jq '{hostname: .hostname, otaChannel: .otaChannel}'`: the web UI responds.
2. Web UI → Settings → System & Updates: note the **display version, controller version, hardware** and the update channel → `HARDWARE_VALIDATION.md`.
3. Web UI: export settings and profiles (where offered) → `~/gaggimate-backup/`.
4. Make sure the machine is idle and cool, with no auto-wake schedule due.

### B. 🔒 Full flash backup over USB (read-only on the device, needs physical access)

The backup holds Wi-Fi credentials and settings: keep it outside the repository.

```bash
mkdir -p ~/gaggimate-backup
ESPTOOL=~/.platformio/packages/tool-esptoolpy/esptool.py
PORT=/dev/ttyACM0
python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 flash_id                       # chip, flash size
python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 read_flash 0 0x1000000 ~/gaggimate-backup/display-full-16MB.bin
python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 read_flash 0x8000 0xc00 ~/gaggimate-backup/partitions.bin
sha256sum ~/gaggimate-backup/*.bin
```

The full image covers bootloader, partition table, NVS (settings, Wi-Fi), otadata, both app slots and LittleFS. It allows a **byte-exact restore**. Check that the dumped partition table matches the layout above before going further.

### C. 🔒 Flash the experimental display firmware (app only)

```bash
git describe --tags --match 'v*'      # record the version
pio run -e display                    # after scripts/build_webui.sh
sha256sum .pio/build/display/firmware.bin
python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 write_flash 0xe000 ~/.platformio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin 0x10000 .pio/build/display/firmware.bin
```

- This writes only `otadata` (boot `app0`) and `app0`. It does **not** write the bootloader, the partition table, NVS, LittleFS or the controller.
- If the official firmware was running from `app1`, it stays there as an instant fallback (see D2).
- Don't use `pio run -t upload` here: it also rewrites the bootloader and the partition table.

### D. Recovery, in order of preference

1. **Official OTA:** Web UI → System & Updates → update the **display** to the official release (offered because `1.10.0 > 1.10.0-N-g…`). Display only, no controller update.
2. **Restore the original boot slot selection.** If the official image was running from `app1` before step C, it's still there untouched. Restoring the backed-up `otadata` makes it boot again:
   ```bash
   dd if=~/gaggimate-backup/display-full-16MB.bin of=~/gaggimate-backup/otadata.bin bs=4096 skip=14 count=2   # 0xe000, 8 KiB
   python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 write_flash 0xe000 ~/gaggimate-backup/otadata.bin
   ```
   (If the official image was in `app0`, step C overwrote it: use option 1 or 3.)
3. **Byte-exact restore of the full backup:** `python3 $ESPTOOL --chip esp32s3 -p $PORT -b 921600 write_flash 0 ~/gaggimate-backup/display-full-16MB.bin`.
4. **Official web flasher or flashing docs:** https://ota.gaggimate.eu/ and https://docs.gaggimate.eu/docs/flashing/ (verify the current instructions before use).

If the display doesn't enumerate over USB: hold BOOT while plugging in or pressing RST to enter the ROM bootloader, then repeat. The ROM bootloader can't be overwritten by any of the steps above.

### E. After each flash

Check, in this order:
1. The display boots and shows the expected version (System & Updates).
2. The controller connects, temperature telemetry is plausible, and there's no heating or pump activity in standby.
3. Settings and profiles are intact, and the web UI responds.
4. The rotation is 0° on the first install (no `disp_rot` key yet).

Record the results in `HARDWARE_VALIDATION.md`.
