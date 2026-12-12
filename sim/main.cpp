// Desktop simulator entry point. Runs the real display Controller on a single
// cooperative loop on the main thread (LVGL/SDL must stay on the main thread on
// macOS), driving the firmware's loop methods directly since the FreeRTOS tasks
// are no-ops in the simulator.
#include "ESPAsyncWebServer.h"
#include "SdlDriver.h"
#include <Arduino.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <display/core/Controller.h>
#include <display/plugins/ShotHistoryPlugin.h>
#include <display/ui/default/DefaultUI.h>
#include <display/ui/utils/DisplayRotation.h>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

// The generated UI event handlers reference this global (see main.h on device).
Controller controller;

// Redraws the whole active screen n times and prints the redraw time statistics.
static void benchRedraw(int n) {
    if (n <= 0)
        return;
    std::vector<double> ms;
    ms.reserve(n);
    for (int i = 0; i < n; i++) {
        const auto t0 = std::chrono::steady_clock::now();
        lv_obj_invalidate(lv_scr_act());
        lv_refr_now(nullptr);
        ms.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count());
    }
    std::sort(ms.begin(), ms.end());
    printf("bench angle=%d n=%d median=%.2fms p95=%.2fms max=%.2fms\n", DisplayRotation::getAngle(), n, ms[ms.size() / 2],
           ms[ms.size() * 95 / 100], ms.back());
}

// `--script <file>`: one command per line, run in order from the main loop, so UI tests are repeatable.
//   wait <ms> | down <x> <y> | move <x> <y> | up | tap <x> <y> | angle <deg> | shot <file.bmp> | bench <n> | quit
// Coordinates are physical panel pixels, i.e. what the touch controller reports. '#' starts a comment.
class SimScript {
  public:
    bool load(const char *path) {
        std::ifstream in(path);
        std::string line;
        while (std::getline(in, line)) {
            if (line.empty() || line[0] == '#')
                continue;
            std::istringstream ss(line);
            std::string cmd, pos;
            ss >> cmd;
            if (cmd == "tap") { // a short press: down, hold, up
                std::getline(ss, pos);
                lines.push_back("down" + pos);
                lines.push_back("wait " + std::to_string(TAP_HOLD_MS));
                lines.push_back("up");
            } else {
                lines.push_back(line);
            }
        }
        return in.eof();
    }

    // Runs every command that is due. Returns false once the script asked to quit or has run out.
    bool step(SdlDriver *drv) {
        while (!quit && next < lines.size() && millis() >= waitUntil)
            execute(lines[next++], drv);
        return !quit && (next < lines.size() || millis() < waitUntil);
    }

  private:
    static constexpr unsigned long TAP_HOLD_MS = 120;

    void execute(const std::string &line, SdlDriver *drv) {
        std::istringstream ss(line);
        std::string cmd;
        ss >> cmd;
        if (cmd == "wait") {
            unsigned long ms = 0;
            ss >> ms;
            waitUntil = millis() + ms;
        } else if (cmd == "down" || cmd == "move") {
            ss >> x >> y;
            pressed = pressed || cmd == "down";
            drv->setPointer(x, y, pressed);
        } else if (cmd == "up") {
            pressed = false;
            drv->setPointer(x, y, false);
        } else if (cmd == "angle") {
            int degrees = 0;
            ss >> degrees;
            simSetDisplayRotation(degrees);
        } else if (cmd == "shot") {
            std::string path;
            ss >> path;
            drv->screenshot(path.c_str());
        } else if (cmd == "bench") {
            int n = 0;
            ss >> n;
            benchRedraw(n);
        } else if (cmd == "quit") {
            quit = true;
        } else {
            fprintf(stderr, "sim script: unknown command '%s'\n", line.c_str());
        }
    }

    std::vector<std::string> lines;
    size_t next = 0;
    unsigned long waitUntil = 0;
    int x = 0;
    int y = 0;
    bool pressed = false;
    bool quit = false;
};

int main(int argc, char **argv) {
    // Optional: `--screenshot <path> [delayMs]` renders for a bit, saves a BMP, exits.
    const char *shotPath = nullptr;
    unsigned long shotDelayMs = 4000;
    bool apMode = false; // `--ap`: no Wi-Fi credentials, so setupWifi() falls back to the access point
    SimScript script;
    bool scripted = false;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--ap") == 0)
            apMode = true;
        if (strcmp(argv[i], "--script") == 0 && i + 1 < argc) {
            scripted = true;
            if (!script.load(argv[++i])) {
                fprintf(stderr, "cannot read script %s\n", argv[i]);
                return 1;
            }
        }
        if (strcmp(argv[i], "--screenshot") == 0 && i + 1 < argc) {
            shotPath = argv[++i];
            if (i + 1 < argc)
                shotDelayMs = strtoul(argv[i + 1], nullptr, 10);
        }
    }

    controller.setup(); // builds the UI, installs the SDL driver, marks screen ready

    // The sim has a real network (the WebUI is reachable), so present as Wi-Fi
    // connected: seeding credentials sends setupWifi() down the STA path, and the
    // WiFi shim's begin() reports WL_CONNECTED. This makes the standby screen show
    // the clock and Wi-Fi icon (and avoids captive-portal AP mode). Seed only once.
    Settings &settings = controller.getSettings();
    if (apMode) {
        settings.setWifiSsid(""); // also drops credentials saved by an earlier run; the next normal run re-seeds
        settings.setWifiPassword("");
    } else {
        if (settings.getWifiSsid().isEmpty())
            settings.setWifiSsid("GaggiMate-Sim");
        if (settings.getWifiPassword().isEmpty())
            settings.setWifiPassword("simulator");
    }

    SdlDriver *drv = SdlDriver::getInstance();
    DefaultUI *ui = controller.getUI();
    const unsigned long start = millis();
    bool shotTaken = false;

    while (!drv->shouldQuit()) {
        controller.loop();      // connection lifecycle, comms pump, plugins
        controller.loopLogic(); // process + control logic (normally a FreeRTOS task)

        // Shot history sampling normally runs in its own FreeRTOS task (a no-op in
        // the sim), so drive record() here at its native cadence.
        {
            static unsigned long lastShotSample = 0;
            if (millis() - lastShotSample >= SHOT_LOG_SAMPLE_INTERVAL_MS) {
                lastShotSample = millis();
                ShotHistory.record();
            }
        }

        if (ui) {
            ui->loop();
            ui->loopProfiles();
        }
        gm_web_pump(); // service the embedded WebUI HTTP/WS server

        // Delete-all runs on its own task on the device (a no-op in the sim), so run it here
        if (ShotHistory.isDeleteAllInProgress()) {
            ShotHistory.runDeleteAll();
        }

        // Settings persistence normally runs in a deferred save task (a no-op in the
        // sim), so flush dirty settings to NVS periodically. save(true) is a cheap
        // no-op when nothing changed.
        {
            static unsigned long lastSave = 0;
            if (millis() - lastSave >= 2000) {
                lastSave = millis();
                controller.getSettings().save(true);
            }
        }

        // Simulated Bluetooth scale: feed the weight chosen with keys 0/3/4/5/6 into the controller like a
        // real scale would, settling over a few readings.
        {
            static unsigned long lastScale = 0;
            static float scaleWeight = 0.0f;
            if (g_simScaleTarget >= 0.0f && millis() - lastScale >= 100) {
                lastScale = millis();
                const float net = g_simScaleTarget - g_simScaleOffset; // what the scale displays after its last tare
                scaleWeight += (net - scaleWeight) * 0.35f;
                if (fabsf(net - scaleWeight) < 0.05f)
                    scaleWeight = net;
                controller.onVolumetricMeasurement(scaleWeight, VolumetricMeasurementSource::BLUETOOTH);
            }
        }

        drv->pumpAndRender();
        if (scripted && !script.step(drv))
            break;

        if (shotPath && !shotTaken && millis() - start >= shotDelayMs) {
            drv->screenshot(shotPath);
            shotTaken = true;
            break;
        }
        delay(5);
    }
    return 0;
}
