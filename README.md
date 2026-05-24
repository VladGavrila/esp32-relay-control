# ESP32 Relay Control

This repo documents how to set up a macOS environment to flash the WT32-ETH01 ESP32 module to control relays over an API to support automated workflows that include hardware control.

![image](images/WT32-ETH01.jpg)

## Arduino IDE Setup — WT32-ETH01 Builds

Configuration and libraries needed to compile and flash any of the WT32-ETH01 relay
controller sketches (2-relay, 3-relay, 4-relay, and PCF8574 8-relay variants).

---

## 1. Install the Arduino IDE

Download from <https://www.arduino.cc/en/software> and install. Version 2.x is fine.

---

## 2. Add ESP32 board support

1. Open **Settings / Preferences**.
2. In **Additional boards manager URLs**, add:
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
3. Open **Tools → Board → Boards Manager**.
4. Search **esp32** and install **esp32 by Espressif Systems**.

> These sketches target ESP32 Arduino core **3.x**. The library choices below assume
> 3.x — see the note on the WebServer library.

---

## 3. macOS USB-TTL driver

If the USB-TTL adapter doesn't appear under **Tools → Port**, install the CH340 driver:

- <https://www.wch-ic.com/downloads/CH341SER_MAC_ZIP.html>

The port then appears as `/dev/cu.usbserial-XXXX`.

---

## 4. Board configuration

Select **Tools → Board → esp32 → ESP32 Dev Module** (there is no dedicated
WT32-ETH01 entry; Dev Module works). Then set:

| Setting | Value |
|---------|-------|
| Board | ESP32 Dev Module |
| Port | `/dev/cu.usbserial-XXXX` |
| Upload Speed | 115200 *(raise once stable)* |
| Flash Mode | DIO |
| Flash Frequency | 40 MHz |
| Partition Scheme | Default 4MB with spiffs |
| CPU Frequency | 240 MHz *(default)* |

> Start at **115200** upload speed. Long/cheap jumper wires can cause higher speeds
> to fail with "No serial data received".

---

## 5. Required libraries

Install via **Sketch → Include Library → Manage Libraries**.

| Library | Author | Used for |
|---------|--------|----------|
| ESP Async WebServer | **ESP32Async** | HTTP server / routing |
| AsyncTCP | **ESP32Async** | Dependency of the web server |
| Adafruit SSD1306 | Adafruit | OLED display driver |
| Adafruit GFX Library | Adafruit | Graphics primitives for the OLED |

When prompted to install dependencies, click **Install All**.

> **Critical — use the ESP32Async fork.** The older `me-no-dev/ESPAsyncWebServer`
> fails to compile on ESP32 core 3.x with errors like
> `mbedtls_md5_starts_ret was not declared`. In Library Manager, confirm the author
> shows **ESP32Async** (or `esp32async`), not me-no-dev or lacamera.

### Libraries NOT needed

- **WiFi / ETH / Wire / Preferences** — bundled with the ESP32 core.
- **PCF8574 library** — the PCF8574 sketch talks to the chip directly over `Wire`,
  so no separate library is required.

---

## 6. Verify before flashing

A clean compile (the checkmark "Verify" button) should succeed before you attempt an
upload. If you hit `redefinition of ...` errors, make sure there is only **one** `.ino`
file in the sketch folder — Arduino compiles every `.ino` in the folder together, so
backup copies must be moved elsewhere.

---

## 7. Flashing reminder

1. Disconnect the OLED (and PCF8574 / strapping-pin relays) from the I²C / strapping pins.
2. Jumper `IO0` → `GND`.
3. Tap `EN` → `GND`, release.
4. Click **Upload**.
5. Remove the `IO0` jumper, tap `EN` → `GND` to boot normally.
6. Reconnect the OLED / PCF8574.

Open **Tools → Serial Monitor** at **115200 baud** to watch boot output, including the
hostname and the I²C device scan.
