# WT32-ETH01 — 8-Relay Controller (PCF8574)

A relay controller hosting an authenticated HTTP API, driving up to 8 relays through
a PCF8574 I²C GPIO expander. Each relay behaves as a momentary "power button" with a
short (toggle) and long (force) press. The expander shares the I²C bus with the OLED,
so **no extra ESP32 GPIOs** are consumed beyond the two I²C pins. Ethernet is preferred,
with WiFi fallback. A 128×64 OLED shows live status.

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
> module **all relays start OFF**. No spurious clicks at boot.

---

## API

Base URL: `http://<device-ip>/` or `http://espoc-xx-xx-xx.local/`
(the `xx-xx-xx` suffix is the last 3 bytes of the Ethernet MAC; shown on the OLED).

All endpoints require **HTTP Basic Auth**: user `AUTH_USER`, password `AUTH_PASS`.

| Method | Endpoint | Action |
|--------|----------|--------|
| GET | `/` or `/status` | Network mode, IP, PCF status, all 8 relay states |
| GET | `/diag` | Uptime, heap, RSSI, reset reason, request count, PCF address |
| POST | `/switch/relay{N}/toggle` | Relay N pulse 500 ms (N = 1–8) |
| POST | `/switch/relay{N}/force` | Relay N pulse 5 s (N = 1–8) |

Each relay has an **independent busy lock**, so multiple relays can pulse at the same
time. Pulse endpoints return immediately (`202 Accepted`); a second request to a relay
already pulsing returns `409 Conflict`.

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

# Force / long pulse relay 1 (5 s) — returns immediately, relay continues
curl -u "$AUTH" -X POST http://$HOST/switch/relay1/force

# Any relay 1–8
curl -u "$AUTH" -X POST http://$HOST/switch/relay5/toggle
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
    { "relay": 1, "state": "idle", "busy": false },
    { "relay": 2, "state": "idle", "busy": false }
    // … through relay 8
  ]
}

// POST /switch/relay1/toggle
{ "relay": 1, "pulse_ms": 500, "status": "started" }

// POST /switch/relay1/toggle while already pulsing
{ "error": "busy", "message": "relay pulse already in progress" }
```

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
