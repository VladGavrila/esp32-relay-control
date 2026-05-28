# WT32-ETH01 — 2-Relay Controller

A relay controller hosting an authenticated HTTP API. **Every relay supports the same
four actions** — `toggle`, `force`, `bottom`, `top` — and you decide how to *use* each
relay purely by how you wire it:

- as a **momentary "power button"** — call `toggle` (500 ms) / `force` (default 5 s);
- as a **latched SPDT selector** — call `bottom` / `top` to hold a persistent position.

Both uses drive one physical coil, so a relay is normally wired for one or the other.
Each relay has a persistent resting state (`bottom` = de-energized, default) saved to NVS
and restored on boot; `toggle`/`force` briefly depart from that state and return to it.
Ethernet is preferred, with WiFi fallback. A 128×64 OLED shows live status.

---

## Components

| Component | Notes |
|-----------|-------|
| WT32-ETH01 | ESP32 + LAN8720 Ethernet module |
| USB-TTL adapter | For flashing only (CH340 or FTDI). Set to **5V** mode. |
| 2-channel relay module | **Active-high** input; one channel must expose COM/NO/NC (SPDT) |
| SSD1306 OLED | 128×64, I²C, address `0x3C` |
| 5V power supply | Regulated, 2A+ recommended for normal operation |
| Jumper wires | Dupont; keep I²C leads short (< ~20 cm) |

---

## Wiring — Flashing

Used **only** while uploading firmware. Disconnect the OLED and any relay wires on
strapping pins during this step.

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

> Disconnect the OLED (IO2/IO15) before flashing — its pull-ups prevent the chip
> from entering download mode.

**Arduino IDE settings:** Board = *ESP32 Dev Module*, Flash Mode = *DIO*,
Upload Speed = *115200*.

**Libraries:** ESP Async WebServer + AsyncTCP (by **ESP32Async**), Adafruit SSD1306,
Adafruit GFX.

---

## Wiring — Usage

Normal operation. The USB-TTL adapter can be removed (or kept on TX0/RX0/GND just
for serial monitoring).

### Power

| Source | WT32-ETH01 |
|--------|------------|
| +5V | 5V |
| GND | GND |

### OLED (I²C)

| OLED | WT32-ETH01 |
|------|------------|
| VCC | 5V |
| GND | GND |
| SDA | IO2 |
| SCL | IO15 |

### Relays

| Relay | WT32-ETH01 | Endpoint prefix |
|-------|------------|-----------------|
| Relay 1 input | IO4 | `/switch/relay1/...` |
| Relay 2 input | IO14 | `/switch/relay2/...` |
| Relay VCC | 5V | Coil/logic power |
| Relay GND | GND | Common ground |

Both relays are identical in firmware (driven from `relayPins[]`). Wire each one for the
job you need:

**As a power button** — wire COM/NO in series with the target's power button, leave the
relay at its default `bottom` (de-energized) resting state, and call `toggle`/`force`.
The pulse briefly energizes the relay (closes the contact) then returns to `bottom`.

**As a latched SPDT selector** — use the COM/NO/NC contacts to route one common line to
one of two destinations, and call `bottom`/`top`:

| Resting state | Contact | Action | Notes |
|---------------|---------|--------|-------|
| De-energized | COM–NC | `bottom` | Default / power-on / safe state (hardware guaranteed) |
| Energized | COM–NO | `top` | Set via API; persisted to NVS, restored on boot |

> Because `bottom` is the de-energized state, it's restored automatically on power
> loss with no software involved. Wire your safe/default position to **NC**.

> Mixing on one relay: a `toggle`/`force` always returns to the relay's resting state,
> so pulsing a relay you've latched `top` momentarily *de*-energizes it, then restores
> `top`. Changing `bottom`/`top` during an in-flight pulse just changes where the pulse
> settles when it finishes.

---

## API

Base URL: `http://<device-ip>/` or `http://espoc-xx-xx-xx.local/`
(the `xx-xx-xx` suffix is the last 3 bytes of the Ethernet MAC; shown on the OLED).

All endpoints require **HTTP Basic Auth**: user `AUTH_USER`, password `AUTH_PASS`.
`N` = relay number, **1 or 2**.

| Method | Endpoint | Action |
|--------|----------|--------|
| GET | `/` or `/status` | Network mode, IP, per-relay `claim`/`latched`/`state`/`busy` |
| GET | `/diag` | Uptime, heap, RSSI, reset reason, request count, relays |
| POST | `/switch/relay{N}/toggle` | Pulse 500 ms (short press) |
| POST | `/switch/relay{N}/force` | Pulse, default 5 s; override with `?ms=` (1–30000) |
| POST | `/switch/relay{N}/bottom` | Latch de-energize → COM-NC (saved to NVS) |
| POST | `/switch/relay{N}/top` | Latch energize → COM-NO (saved to NVS) |
| POST | `/switch/relay{N}/reset` | Clear claim, remove NVS key, de-energize, OLED `-` |

Pulse endpoints (`toggle`/`force`) return immediately (`202 Accepted`) while the pulse
runs in the background; a second pulse on the *same* relay while busy returns `409
{"error":"busy"}` (each relay has an independent lock). `bottom`/`top` and `reset` return `200`.

**Mode lockout (claim).** The first family of actions called on a relay claims it — `latch`
(persistent, saved in NVS) for `bottom`/`top`, or `pulse` (in-memory, cleared on reboot) for
`toggle`/`force`. Calling the *other* family on a claimed relay returns
`409 {"error":"mode_conflict","claim":"latch|pulse",...}` — call `/reset` first to free the
relay. Same-family calls are always allowed (e.g. `top` after `bottom`, `force` after `toggle`).
`/reset` itself returns `409 {"error":"busy"}` if a pulse is currently in flight; wait for it
to finish, then retry.

**force duration override:** pass `ms` as a query param or urlencoded form body —
`?ms=10000` or `-d "ms=10000"`. Absent → 5000 ms. A value outside **1–30000** or
non-numeric returns `400 {"error":"ms_out_of_range"}`. `toggle` is always 500 ms.

---

## curl Examples

```bash
# Replace with your device IP or hostname
HOST=192.168.1.11
AUTH='AUTH_USER:AUTH_PASS'

# Status (also the default page in a browser)
curl -u "$AUTH" http://$HOST/status

# Short press relay 1 (500 ms)
curl -u "$AUTH" -X POST http://$HOST/switch/relay1/toggle

# Force / long press relay 1 (default 5 s) — returns immediately, relay continues
curl -u "$AUTH" -X POST http://$HOST/switch/relay1/force

# Force with custom duration (10 s) — query param or form body
curl -u "$AUTH" -X POST "http://$HOST/switch/relay1/force?ms=10000"
curl -u "$AUTH" -X POST -d "ms=10000" http://$HOST/switch/relay1/force

# Latch relay 2 as an SPDT selector
curl -u "$AUTH" -X POST http://$HOST/switch/relay2/top
curl -u "$AUTH" -X POST http://$HOST/switch/relay2/bottom

# Free a relay so the other family of actions is allowed again
curl -u "$AUTH" -X POST http://$HOST/switch/relay2/reset

# Diagnostics (pipe through jq for readability)
curl -u "$AUTH" http://$HOST/diag | jq
```

### Sample responses

```jsonc
// GET /status  (relay1 latched as a selector; relay2 used only as a button)
{
  "hostname": "espoc-XX-XX-XX",
  "net": "ethernet",
  "ip": "192.168.1.11",
  "relays": [
    { "relay": 1, "claim": "latch", "latched": "bottom", "state": "idle", "busy": false },
    { "relay": 2, "claim": "pulse", "latched": "unset",  "state": "idle", "busy": false }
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

// POST /switch/relay2/top
{ "relay": 2, "latched": "top" }

// POST /switch/relay1/toggle on a latch-claimed relay (call /reset first)
{ "error": "mode_conflict", "claim": "latch",
  "message": "relay is in latch mode; call /reset first to use toggle/force" }

// POST /switch/relay2/bottom on a pulse-claimed relay
{ "error": "mode_conflict", "claim": "pulse",
  "message": "relay is in pulse mode; call /reset first to use bottom/top" }

// POST /switch/relay2/reset
{ "relay": 2, "status": "reset" }
```

---

## OLED labels

The status screen shows one label per relay, reflecting the same state as `/status`:

| Label | Meaning |
|-------|---------|
| `-` | unset — `bottom`/`top` never called (rests de-energized) |
| `bot` / `top` | latched de-energized / energized (persists across reboot) |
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
| `flash read err` / `boot:0xb` | Strapping pin held high — disconnect OLED/relays, retry |
| Upload "No serial data received" | IO0 not grounded, TX/RX swapped, or under-powered |
| Stuck in "waiting for download" | IO0 jumper still attached after flashing |
| OLED dark or gibberish | Wrong address (try `0x3D`) or SDA/SCL swapped |
| WiFi `status=6` | Wrong SSID/password (case-sensitive) or 5 GHz network |
| No Ethernet link lights | `ETH.begin()` PHY parameters — must match WT32-ETH01 |
