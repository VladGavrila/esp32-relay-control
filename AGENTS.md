# AGENTS.md

Guidance for AI agents working in this repo. Keep this file accurate when behavior or layout changes.

## What this is

Arduino firmware for the **WT32-ETH01** (ESP32 + LAN8720 Ethernet PHY) that exposes relays
over an authenticated HTTP API, for automating hardware control (e.g. pressing a power button
remotely). Two independent sketch variants share one architecture:

| Sketch | Relays | Driven via | Distinctive feature |
|--------|--------|-----------|---------------------|
| `wt32_relay_controller_2relay/` | 2 (`NUM_RELAYS`, `relayPins[]`) | direct GPIO (IO4, IO14) | few free GPIOs limit the count; active-high |
| `wt32_relay_controller_pcf8574/` | up to 8 | PCF8574 I²C expander | uses **no** extra ESP32 GPIOs beyond I²C; active-low |

Both variants now expose the **same uniform per-relay API** (`toggle`/`force`/`bottom`/`top`)
and the same model: each relay has a persistent latched resting state; you choose whether a
relay behaves as a momentary button or a latched selector purely by wiring. See "Relay model".

There is no shared library — each `.ino` is self-contained and the variants duplicate the
common helpers. A change to shared behavior usually needs editing **both** files.

## Layout

```
README.md                                  Arduino IDE setup + flashing (applies to all variants)
wt32_relay_controller_2relay/
  wt32_relay_controller_2relay.ino         firmware
  wt32_2relay_README.md                    wiring, API, curl, troubleshooting
wt32_relay_controller_pcf8574/
  wt32_relay_controller_pcf8574.ino        firmware
  wt32_pcf8574_README.md                   wiring, API, curl, troubleshooting
images/WT32-ETH01.jpg
```

Arduino requires the sketch folder name to match the `.ino` name, and compiles **every**
`.ino` in a folder together — keep exactly one `.ino` per folder (no backup copies alongside).

## Build, flash, test

There is **no CI and no automated tests**, but `arduino-cli` is installed so an agent **can
compile** both sketches headlessly to catch errors before a human flashes. Flashing itself is
still done by a human in the **Arduino IDE 2.x** (or `arduino-cli upload`) against physical
hardware — you cannot run/flash from here, so still call out anything needing on-device testing.

**Compile (verify-only):** each sketch folder has a `sketch.yaml` pinning the core and library
versions in a profile named `esp32` (set as `default_profile`). Build through the profile so
deps are the exact pinned versions, resolved into a profile-local cache independent of any
globally installed libraries:

```bash
arduino-cli compile -m esp32 wt32_relay_controller_2relay
arduino-cli compile -m esp32 wt32_relay_controller_pcf8574
```

A clean build prints sketch/global-memory usage and exits 0; both currently fit at ~84% flash.
`arduino-cli` builds to a temp dir, so this leaves no artifacts in the repo. Make a compile pass
your definition of "done" for any firmware edit.

**Pinned versions** live in each `sketch.yaml`; bump them there (not globally) and re-run the
profile compile to verify. To regenerate a profile after an intentional bump:
`arduino-cli compile --fqbn esp32:esp32:esp32 <sketch> --dump-profile`. Current pins:
core `esp32:esp32@3.3.8`; libs ESP Async WebServer `3.11.0`, Async TCP `3.4.10`,
Adafruit GFX `1.12.6`, Adafruit BusIO `1.17.4`, Adafruit SSD1306 `2.5.16`.

- Board: *ESP32 Dev Module* (ESP32 Arduino core **3.x**, currently `esp32:esp32@3.3.8`),
  Flash Mode *DIO*, Upload Speed *115200*.
- Libraries (already installed): **"ESP Async WebServer" + "Async TCP" by `ESP32Async`** (NOT the
  old `me-no-dev`/`lacamera` forks — they fail to compile on core 3.x), Adafruit SSD1306, Adafruit
  GFX (pulls Adafruit BusIO). `WiFi`/`ETH`/`Wire`/`Preferences` ship with the core; the PCF8574 is
  driven directly over `Wire` (no extra library).
- Flashing requires jumpering `IO0`→`GND` and disconnecting the OLED/PCF8574 from the I²C
  strapping pins (IO2/IO15). Full procedure is in `README.md` and each variant README.

**First-time `arduino-cli` setup** (macOS, Homebrew) — already done on this machine:

```bash
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls \
  https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
arduino-cli core update-index && arduino-cli core install esp32:esp32
arduino-cli lib install "ESP Async WebServer" "Adafruit SSD1306" "Adafruit GFX Library"
```

## Architecture (shared by both sketches)

- **Networking**: `ETH.begin(ETH_PHY_LAN8720, 1, 23, 18, 16, ETH_CLOCK_GPIO0_IN)` — these PHY
  params are WT32-ETH01-specific, don't change them casually. Ethernet is preferred; after a
  60 s wait with no IP, falls back to WiFi STA (`tryWifi`). State tracked in `netMode`
  (`NET_NONE`/`NET_ETH`/`NET_WIFI`) and updated from `onEvent` ETH callbacks.
- **Hostname / identity**: derived from the Ethernet MAC. `macHostname()` → `espoc-xx-xx-xx`
  (last 3 MAC bytes), advertised via mDNS-style hostname and shown on the OLED.
- **HTTP server**: `AsyncWebServer` on port 80, routes registered in `setupRoutes()`. Every
  handler calls `checkAuth()` first (HTTP Basic Auth against `AUTH_USER`/`AUTH_PASS`);
  `checkAuth` also increments `requestCount`. Responses are hand-built JSON strings (no JSON lib).
- **Relay model (both sketches)**: each relay has a persistent **latched resting state**
  `relayLatched[i]` (`true`=top/energized, `false`=bottom/de-energized) plus a `relayLatchSet[i]`
  flag = "has `bottom`/`top` ever been called". **NVS key presence encodes set-ness**: keys
  `"r0".."rN"` in `Preferences` namespace `"relays"`; `loadState()` does *not* write defaults, so
  an absent key means unset (resting de-energized, displayed/reported as `unset`/`-`). `bottom`/
  `top` (`setLatched`) set `relayLatched`+`relayLatchSet`, `saveLatched()` writes the key, and the
  state is applied immediately *unless* a pulse is in flight (then the pulse restores to it when
  it ends). `applyAllLatched()` re-applies on boot. `toggle`/`force` run a pulse that **departs
  from the resting state and returns to it** — `relaySet(i, !latched)` → `vTaskDelay(ms)` →
  `relaySet(i, latched)`. So a default (unset) relay momentarily energizes (a button press); the
  same relay used with `bottom`/`top` is a latched selector. The two uses share one physical coil.
- **Mode claim / lockout (both sketches)**: once a relay is used with one family of actions, the
  other family is locked out with **`409 mode_conflict`** until `/reset` is called. Tracked by
  `relayLatchSet[i]` (latch claim, persisted via NVS) and `relayPulseClaim[i]` (pulse claim,
  **in-memory only — clears on reboot**). `claim` ∈ `none`/`latch`/`pulse` is mutually exclusive
  and reported in `/status`. `setLatched` 409s if `relayPulseClaim`; `pulseRelay` 409s if
  `relayLatchSet` *and* sets `relayPulseClaim=true` before taking the busy semaphore (so a
  concurrent `bottom`/`top` can't slip past the check). `resetRelay` clears both flags, removes
  the NVS key, and de-energizes — but **refuses with 409 `busy` if a pulse is in flight** (no
  mid-pulse cancellation).
- **Relay pulses**: a pulse runs in its own short-lived FreeRTOS task (`relayPulseTask`) so the
  HTTP handler returns immediately with **202 Accepted**. A per-relay binary semaphore
  (`relayBusy[i]`) is the busy lock; a second pulse on that relay while busy returns **409
  Conflict**. The task restores the relay to its latched state, gives the semaphore back, and
  deletes itself. `PULSE_TOGGLE_MS` = 500 ms; `force` defaults to `PULSE_FORCE_MS` = 5 s but is
  overridable via the `ms` param (`parseForceMs`, valid 1..`FORCE_MS_MAX`=30000, else **400**).
- **Display**: 128×64 SSD1306 over I²C (IO2=SDA, IO15=SCL, addr `0x3C`). `loop()` alternates a
  status screen and a diagnostics screen on a timer (`DIAG_INTERVAL_MS`/`DIAG_DURATION_MS`). The
  status screen shows each relay's label from `relayDisp(i)`: `-` (unset) / `bot` / `top` /
  `tog` / `frc` (the in-flight pulse wins over the latched mode). All draws are mirrored to
  `Serial` at 115200, so the device works headless. OLED-absent is non-fatal (`oledOk` guards
  every draw). The PCF8574 status screen lays 8 relays out in a 2-column grid.
- **2-relay specifics**: relays are direct GPIOs in `relayPins[]` (active-high, `RELAY_ON`=HIGH);
  `relaySet(i, energized)` is a plain `digitalWrite`. Bottom (COM-NC, de-energized) is the
  hardware-guaranteed safe state on power loss — wire safe modes to NC.
- **PCF8574 specifics**: `pcfShadow` byte mirrors the expander's 8 output pins, protected by
  `pcfMutex` because concurrent relay tasks write it. `relaySet()` applies active-low/high logic
  (`RELAY_ACTIVE_LOW`, default 1). At boot all pins are driven OFF (0xFF for active-low), then
  `applyAllLatched()` re-energizes any relay latched `top`. An I²C scan is printed at boot.

## Configuration

All config is `#define`s at the top of each `.ino`. **The secrets are committed as the
placeholder `"UPDATE"`** and must be set before flashing — never commit real credentials:

- `WIFI_SSID`, `WIFI_PASS`, `AUTH_USER`, `AUTH_PASS`
- Relays: 2-relay `NUM_RELAYS` + `relayPins[]` (one GPIO per relay); PCF8574 `NUM_RELAYS` (1–8),
  `PCF_ADDR` (`0x20`, or `0x38` for PCF8574A), `RELAY_ACTIVE_LOW`
- OLED: `OLED_SDA`/`OLED_SCL`/`OLED_ADDR`
- Timing: `PULSE_TOGGLE_MS`, `PULSE_FORCE_MS`, `FORCE_MS_MAX`, `DIAG_INTERVAL_MS`, `DIAG_DURATION_MS`

## HTTP API

All endpoints require HTTP Basic Auth. Base URL `http://<ip>/` or `http://espoc-xx-xx-xx.local/`.
**Both sketches share the same per-relay API** (`N` = 1..`NUM_RELAYS`):

- `GET /` `GET /status` `GET /diag` — status reports per-relay
  `{relay, claim, latched, state, busy}`: `claim` ∈ `none`/`latch`/`pulse` (lockout),
  `latched` ∈ `unset`/`bottom`/`top` (persistent), `state` ∈ `idle`/`toggle`/`force` (transient).
- `POST /switch/relay{N}/toggle` — pulse 500 ms. 409 `mode_conflict` if `claim=latch`.
- `POST /switch/relay{N}/force` — pulse, default 5 s, override `?ms=` or form `ms=` (1–30000).
  409 `mode_conflict` if `claim=latch`.
- `POST /switch/relay{N}/bottom` — latch de-energized (saved to NVS). 409 `mode_conflict` if `claim=pulse`.
- `POST /switch/relay{N}/top` — latch energized (saved to NVS). 409 `mode_conflict` if `claim=pulse`.
- `POST /switch/relay{N}/reset` — clear claims, remove NVS key, de-energize, OLED `-`. 409
  `busy` if a pulse is in flight.

Status codes: `202` pulse started, `200` latch set / reset done, `409` busy (`{"error":"busy"}`)
or family lockout (`{"error":"mode_conflict","claim":"latch|pulse",…}`), `400` `ms` out of
range/non-numeric, `404` unknown route/relay, `401` failed auth, `500` task/alloc failure. See
each variant README for sample JSON.

## How to extend (common tasks)

- **Add an endpoint**: register it in `setupRoutes()`, call `checkAuth(request)` first, and
  `request->send(...)` JSON built by hand to match the existing style.
- **Add a long-running/relay action**: don't block the handler — follow the pulse-task pattern
  (take a busy semaphore, spawn a FreeRTOS task, return 202; give the semaphore back and
  `vTaskDelete(NULL)` in the task). Per-relay semaphores allow concurrency.
- **Change relay count**: PCF8574 — adjust `NUM_RELAYS` (≤8); routes, status JSON, NVS keys, and
  the OLED grid are all loop-driven. 2-relay — adjust `NUM_RELAYS` *and* add a free GPIO to
  `relayPins[]` (mind the WT32-ETH01's scarce/strapping pins; the OLED-row display layout may
  need tweaking past ~4).
- **Add a status field**: extend the `statusHandler` / `/diag` JSON string and, if useful on the
  device, the `drawStatusScreen`/`drawDiagScreen` functions (and their Serial mirrors).
- **Touch shared behavior** (auth, networking, display, helpers like `uptimeString`,
  `resetReasonString`, `macHostname`): the two `.ino` files duplicate these — update both and
  keep them in sync.
- **Update docs**: API/wiring/troubleshooting live in the per-variant README; IDE/library/flash
  setup lives in the top-level `README.md`. Keep them and this file consistent with the code.

## Gotchas

- IO2/IO15 are I²C **and** strapping pins — the OLED/PCF8574 pull-ups block flash download mode.
  Disconnect them (and jumper IO0→GND) before uploading.
- PCF8574 sources current weakly; use **active-low** relay modules (`RELAY_ACTIVE_LOW 1`) or
  active-high ones may not trigger.
- Mode/SPDT "bottom" (de-energized, COM-NC) is the safe power-loss default — wire accordingly.
- All grounds must be common: board ↔ supply ↔ expander ↔ relay module.
