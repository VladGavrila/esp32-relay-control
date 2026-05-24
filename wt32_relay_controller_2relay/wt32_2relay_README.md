# WT32-ETH01 — 2-Relay Controller

A relay controller hosting an authenticated HTTP API. One relay acts as a momentary
"power button" (short/long press); a second SPDT relay selects between two modes
using its NO/NC contacts. Ethernet is preferred, with WiFi fallback. A 128×64 OLED
shows live status.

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

| Relay | WT32-ETH01 | Role |
|-------|------------|------|
| R1 input | IO4 | Power pulse (momentary) |
| R2 input | IO14 | Mode select (SPDT) |
| Relay VCC | 5V | Coil/logic power |
| Relay GND | GND | Common ground |

**R1 — power button.** Wire COM/NO in series with the target's power button (a pulse
briefly closes the contact).

**R2 — mode select (SPDT).** Use the COM/NO/NC contacts to route one common line to
one of two destinations:

| Relay state | Contact | Mode | Notes |
|-------------|---------|------|-------|
| De-energized | COM–NC | **bottom** | Default / power-on / safe state (hardware guaranteed) |
| Energized | COM–NO | **top** | Set via API; persisted to NVS |

> Because "bottom" is the de-energized state, it's restored automatically on power
> loss with no software involved. Wire your safe/default mode to **NC**.

---

## API

Base URL: `http://<device-ip>/` or `http://espoc-xx-xx-xx.local/`
(the `xx-xx-xx` suffix is the last 3 bytes of the Ethernet MAC; shown on the OLED).

All endpoints require **HTTP Basic Auth**: user `AUTH_USER`, password `AUTH_PASS`.

| Method | Endpoint | Action |
|--------|----------|--------|
| GET | `/` or `/status` | Network mode, IP, current mode |
| GET | `/diag` | Uptime, heap, RSSI, reset reason, request count, R1 busy |
| POST | `/switch/power/toggle` | R1 pulse 500 ms (short press) |
| POST | `/switch/power/force` | R1 pulse 5 s (long press / force) |
| POST | `/switch/mode/bottom` | R2 de-energize → COM-NC |
| POST | `/switch/mode/top` | R2 energize → COM-NO |

R1 endpoints return immediately (`202 Accepted`) while the pulse runs in the
background. A second R1 request during an active pulse returns `409 Conflict`.

---

## curl Examples

```bash
# Replace with your device IP or hostname
HOST=192.168.1.11
AUTH='AUTH_USER:AUTH_PASS'

# Status (also the default page in a browser)
curl -u "$AUTH" http://$HOST/status

# Short power press (500 ms)
curl -u "$AUTH" -X POST http://$HOST/switch/power/toggle

# Force / long press (5 s) — returns immediately, relay continues
curl -u "$AUTH" -X POST http://$HOST/switch/power/force

# Switch mode
curl -u "$AUTH" -X POST http://$HOST/switch/mode/top
curl -u "$AUTH" -X POST http://$HOST/switch/mode/bottom

# Diagnostics (pipe through jq for readability)
curl -u "$AUTH" http://$HOST/diag | jq
```

### Sample responses

```jsonc
// GET /status
{ "hostname": "espoc-XX-XX-XX", "net": "ethernet", "ip": "192.168.1.11", "mode": "bottom" }

// POST /switch/power/toggle
{ "relay": "R1", "pulse_ms": 500, "status": "started" }

// POST /switch/power/toggle while already pulsing
{ "error": "busy", "message": "R1 pulse already in progress" }

// POST /switch/mode/top
{ "mode": "top" }
```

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
