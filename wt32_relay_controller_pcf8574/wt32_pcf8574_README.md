# WT32-ETH01 — 8-Relay Controller (PCF8574)

A relay controller hosting an authenticated HTTP API, driving up to 8 relays through
a PCF8574 I²C GPIO expander. **Every relay supports the same four actions** — `toggle`
(500 ms pulse), `force` (default 5 s pulse, override with `?ms=`), `bottom` (latch OFF)
and `top` (latch ON) — so each relay can be wired as a momentary "power button" *or* a
latched on/off selector. Latched state is saved to NVS and restored on boot. The expander
shares the I²C bus with the OLED, so **no extra ESP32 GPIOs** are consumed beyond the two
I²C pins. Ethernet is preferred, with WiFi fallback. A 128×64 OLED shows live status.

---

## Components

| Component | Notes |
|-----------|-------|
| WT32-ETH01 | ESP32 + LAN8720 Ethernet module |
| USB-TTL adapter | For flashing only (CH340 or FTDI). Set to **5V** mode. |
| PCF8574 module | I²C GPIO expander, address `0x20` (PCF8574A = `0x38`) |
| 8-channel relay module | **Active-low** input (recommended for PCF8574) |
| SSD1306 OLED | 128×64, I²C, address `0x3C` |
| 5V power supply | Regulated, 2A+ recommended (8 relay coils draw real current) |
| Jumper wires | Dupont; keep I²C leads short (< ~20 cm) |

> **Why active-low:** the PCF8574 sinks current strongly but sources only weakly
> (via a weak internal pull-up). Active-low relay modules trigger reliably; active-high
> modules often won't.

---

## Wiring — Flashing

Used **only** while uploading firmware. Disconnect the OLED and the PCF8574 from the
I²C lines during this step so their pull-ups don't block download mode.

| USB-TTL | WT32-ETH01 |
|---------|------------|
| TX | RX0 |
| RX | TX0 |
| 5V | 5V |
| GND | GND |
| GND | IO0 *(jumper to enter flash mode)* |

**Procedure**

1. Jumper `IO0` → `GND` (keep connected).
2. Briefly tap `EN` → `GND`, then release.
3. Click **Upload** in the Arduino IDE.
4. Wait for "Hash of data verified".
5. Remove the `IO0` → `GND` jumper.
6. Tap `EN` → `GND` again to boot normally.

> Disconnect the OLED and PCF8574 from IO2/IO15 before flashing — their pull-ups on
> these strapping pins prevent the chip from entering download mode.

**Arduino IDE settings:** Board = *ESP32 Dev Module*, Flash Mode = *DIO*,
Upload Speed = *115200*.

**Libraries:** ESP Async WebServer + AsyncTCP (by **ESP32Async**), Adafruit SSD1306,
Adafruit GFX. (No PCF8574 library needed — the sketch talks to it directly over `Wire`.)

---

## Wiring — Usage

Normal operation. The USB-TTL adapter can be removed (or kept on TX0/RX0/GND just for
serial monitoring).

### Power

| Source | WT32-ETH01 |
|--------|------------|
| +5V | 5V |
| GND | GND |

### I²C bus (shared by OLED + PCF8574)

| Signal | WT32-ETH01 |
|--------|------------|
| SDA | IO2 |
| SCL | IO15 |

### OLED

| OLED | Connect to |
|------|------------|
| VCC | 5V |
| GND | GND |
| SDA | IO2 |
| SCL | IO15 |

### PCF8574

| PCF8574 | Connect to |
|---------|------------|
| VCC | 5V |
| GND | GND |
| SDA | IO2 |
| SCL | IO15 |
| A0 / A1 / A2 | GND *(sets address `0x20`)* |
| P0 … P7 | Relay inputs IN1 … IN8 |

### Relay module

| Relay | Connect to |
|-------|------------|
| VCC | 5V *(not 5V)* |
| GND | GND |
| IN1 … IN8 | PCF8574 P0 … P7 |

> **All grounds must be common:** board GND ↔ supply GND ↔ PCF8574 GND ↔ relay GND.

> On power-up the firmware drives all PCF pins HIGH (`0xFF`), so with an active-low
> module **all relays start OFF**, then any relay latched `top` in NVS is re-energized.
> With the default (all `bottom`) there are no spurious clicks at boot.

---

## API

Base URL: `http://<device-ip>/` or `http://espoc-xx-xx-xx.local/`
(the `xx-xx-xx` suffix is the last 3 bytes of the Ethernet MAC; shown on the OLED).

All endpoints require **HTTP Basic Auth**: user `AUTH_USER`, password `AUTH_PASS`.

`N` = relay number, **1–8**.

| Method | Endpoint | Action |
|--------|----------|--------|
| GET | `/` or `/status` | Network mode, IP, PCF status, per-relay `claim`/`latched`/`state`/`busy` |
| GET | `/diag` | Uptime, heap, RSSI, reset reason, request count, PCF address |
| POST | `/switch/relay{N}/toggle` | Pulse 500 ms |
| POST | `/switch/relay{N}/force` | Pulse, default 5 s; override with `?ms=` (1–30000) |
| POST | `/switch/relay{N}/bottom` | Latch OFF / de-energize (saved to NVS) |
| POST | `/switch/relay{N}/top` | Latch ON / energize (saved to NVS) |
| POST | `/switch/relay{N}/reset` | Clear claim, remove NVS key, de-energize, OLED `-` |

Each relay has an **independent busy lock**, so multiple relays can pulse at the same
time. Pulse endpoints (`toggle`/`force`) return immediately (`202 Accepted`); a second
pulse on a relay already pulsing returns `409 {"error":"busy"}`. `bottom`/`top` and `reset`
return `200`.

`toggle`/`force` depart from the relay's latched resting state and return to it — so a
default-`bottom` relay momentarily energizes (a button press), while `bottom`/`top` make
the same relay a latched selector.

**Mode lockout (claim).** The first family of actions called on a relay claims it — `latch`
(persistent, saved in NVS) for `bottom`/`top`, or `pulse` (in-memory, cleared on reboot) for
`toggle`/`force`. Calling the *other* family on a claimed relay returns
`409 {"error":"mode_conflict","claim":"latch|pulse",...}` — call `/reset` first to free the
relay. Same-family calls are always allowed. `/reset` itself returns `409 {"error":"busy"}` if
a pulse is currently in flight; wait for it to finish, then retry.

**force duration override:** pass `ms` as a query param or urlencoded form body —
`?ms=10000` or `-d "ms=10000"`. Absent → 5000 ms. A value outside **1–30000** or
non-numeric returns `400 {"error":"ms_out_of_range"}`. `toggle` is always 500 ms.

---

## curl Examples

```bash
# Replace with your device IP or hostname
HOST=192.168.1.11
AUTH='AUTH_USER:AUTH_PASS'

# Status — all relays (also the default page in a browser)
curl -u "$AUTH" http://$HOST/status

# Short pulse relay 1 (500 ms)
curl -u "$AUTH" -X POST http://$HOST/switch/relay1/toggle

# Force / long pulse relay 1 (default 5 s) — returns immediately, relay continues
curl -u "$AUTH" -X POST http://$HOST/switch/relay1/force

# Force with custom duration (10 s) — query param or form body
curl -u "$AUTH" -X POST "http://$HOST/switch/relay1/force?ms=10000"
curl -u "$AUTH" -X POST -d "ms=10000" http://$HOST/switch/relay1/force

# Latch a relay ON / OFF (persisted)
curl -u "$AUTH" -X POST http://$HOST/switch/relay3/top
curl -u "$AUTH" -X POST http://$HOST/switch/relay3/bottom

# Free a relay so the other family of actions is allowed again
curl -u "$AUTH" -X POST http://$HOST/switch/relay3/reset

# Any relay 1–8
curl -u "$AUTH" -X POST http://$HOST/switch/relay8/force

# Diagnostics (pipe through jq for readability)
curl -u "$AUTH" http://$HOST/diag | jq
```

### Sample responses

```jsonc
// GET /status
{
  "hostname": "espoc-XX-XX-XX",
  "mode": "wifi",
  "ip": "192.168.1.11",
  "pcf_ok": true,
  "relays": [
    { "relay": 1, "claim": "pulse", "latched": "unset", "state": "idle", "busy": false },
    { "relay": 2, "claim": "latch", "latched": "top",   "state": "idle", "busy": false }
    // … through relay 8
  ]
}
// claim:   "none" | "latch" | "pulse"   — which family has locked the relay; clear with /reset
// latched: "unset" | "bottom" | "top"   — persistent (top/bottom only), survives reboot
// state:   "idle" | "toggle" | "force"  — transient, only while a pulse runs

// POST /switch/relay1/force?ms=10000
{ "relay": 1, "pulse_ms": 10000, "status": "started" }

// POST /switch/relay1/toggle while that relay is already pulsing
{ "error": "busy", "message": "relay pulse already in progress" }

// POST /switch/relay1/force?ms=99999  (out of range)
{ "error": "ms_out_of_range", "message": "ms must be an integer 1..30000" }

// POST /switch/relay3/top
{ "relay": 3, "latched": "top" }

// POST /switch/relay1/top on a pulse-claimed relay (call /reset first)
{ "error": "mode_conflict", "claim": "pulse",
  "message": "relay is in pulse mode; call /reset first to use bottom/top" }

// POST /switch/relay2/toggle on a latch-claimed relay
{ "error": "mode_conflict", "claim": "latch",
  "message": "relay is in latch mode; call /reset first to use toggle/force" }

// POST /switch/relay3/reset
{ "relay": 3, "status": "reset" }
```

---

## OLED labels

The status screen shows the 8 relays in a 2-column grid, one label each, matching `/status`:

| Label | Meaning |
|-------|---------|
| `-` | unset — `bottom`/`top` never called (rests OFF) |
| `bot` / `top` | latched OFF / ON (persists across reboot) |
| `tog` / `frc` | a `toggle` / `force` pulse is in progress |

`tog`/`frc` show only during a pulse, then the label reverts to `-` or the latched
`bot`/`top`. Relays latched via `bottom`/`top` restore their `bot`/`top` label on reboot.
A pulse-claimed relay (lockout from `toggle`/`force`) still shows `-` between pulses — the
claim is invisible on the OLED but visible as `"claim":"pulse"` in `/status`. Call `/reset`
to fully clear a relay (label → `-`, claim → `none`, NVS key removed).

---

## Quick Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| API returns 202 but relay doesn't trigger | Active-low/high mismatch (`RELAY_ACTIVE_LOW`) or relay VCC on 5V instead of 5V |
| `pcf_ok: false` | PCF8574 not detected — check I²C wiring or address (try `0x38`) |
| Relay module clicks at boot | Active-high module — set `RELAY_ACTIVE_LOW 0`, or use an active-low module |
| OLED dark or gibberish | Wrong address (try `0x3D`) or SDA/SCL swapped |
| Upload "No serial data received" | IO0 not grounded, TX/RX swapped, or under-powered |
| Stuck in "waiting for download" | IO0 jumper still attached after flashing |
| WiFi `status=6` | Wrong SSID/password (case-sensitive) or 5 GHz network |
| No Ethernet link lights | `ETH.begin()` PHY parameters must match the WT32-ETH01 |

> Confirm both I²C addresses at boot: the serial log prints an I²C scan listing every
> device found (expect `0x3C` for the OLED and `0x20` for the PCF8574).
