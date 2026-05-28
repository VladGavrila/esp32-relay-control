# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
This project is not versioned; entries are grouped by date.

## 2026-05-27

Baseline = initial commit. At that point the firmware had **fixed-role** endpoints:
the 2-relay sketch exposed `/switch/power/{toggle,force}` (R1) and `/switch/mode/{bottom,top}`
(R2, persisted to NVS key `modeTop`); the PCF8574 sketch exposed `/switch/relay{1..8}/{toggle,force}`
as momentary pulses with no persistence. This release generalizes both to a uniform per-relay
API, adds latching + persistence to the PCF8574, makes `force` duration configurable, reworks
the OLED/`/status` reporting, and adds agent docs and a reproducible build.

### Added

- **`AGENTS.md`** — guidance for AI agents (architecture, build/flash, relay model, API, how to
  extend, gotchas). **`CLAUDE.md`** is a relative symlink to it.
- **Reproducible `arduino-cli` build** — pinned `sketch.yaml` profiles (`default_profile: esp32`)
  in both sketch folders. Pins: core `esp32:esp32@3.3.8`; libs ESP Async WebServer `3.11.0`,
  Async TCP `3.4.10`, Adafruit GFX `1.12.6`, Adafruit BusIO `1.17.4`, Adafruit SSD1306 `2.5.16`.
  Compile with `arduino-cli compile -m esp32 <sketch>`.
- **Uniform per-relay API on both sketches** — every relay exposes
  `POST /switch/relay{N}/{toggle,force,bottom,top}`. `bottom`/`top` are new on the PCF8574 sketch
  and replace the role-specific endpoints on the 2-relay sketch.
- **`force` duration override** — `POST .../force` accepts an `ms` value via query string
  (`?ms=10000`) or urlencoded form body (`-d "ms=10000"`). Absent → 5000 ms (`PULSE_FORCE_MS`).
  Out of range or non-numeric → `400 {"error":"ms_out_of_range"}`. Valid range 1–`FORCE_MS_MAX`
  (30000). `toggle` remains fixed at 500 ms.
- **Persistent per-relay latched state on the PCF8574 sketch** — `bottom`/`top` are saved to NVS
  and restored (and re-applied) on boot. Pulls in `<Preferences.h>`.
- **Tri-state `latched` in `/status` and on the OLED** — relays report `unset` / `bottom` / `top`,
  distinguishing "never set via the API" from an explicit `bottom`.
- **`POST /switch/relay{N}/reset`** — clears the relay's claim, removes its NVS key, de-energizes
  it, and reverts the OLED label to `-`. Returns `409 {"error":"busy"}` if a pulse is in flight
  (no mid-pulse cancellation).
- **Mode lockout (`claim`)** — once a relay is used with one family of actions, the other family
  is locked out with `409 {"error":"mode_conflict","claim":"latch|pulse",...}` until `/reset`.
  `latch` claim (from `bottom`/`top`) persists in NVS; `pulse` claim (from `toggle`/`force`) is
  in-memory only and clears on reboot. Same-family calls are always allowed (`top`↔`bottom`,
  `toggle`↔`force`). Surfaced as a new `claim` ∈ `none`/`latch`/`pulse` field in `/status`.

### Changed

- **2-relay sketch generalized** — the hardcoded `RELAY_R1_PIN`/`RELAY_R2_PIN` and the R1=power /
  R2=mode split were replaced by a `relayPins[]` array (`NUM_RELAYS`), per-relay busy semaphores,
  and per-relay latched state. Any relay can now act as a momentary button *or* a latched selector
  depending on wiring.
- **Pulse model (both sketches): invert-then-restore** — a `toggle`/`force` now departs from the
  relay's latched resting state and returns to it (`relaySet(i, !latched)` → delay →
  `relaySet(i, latched)`), instead of always ending OFF. Changing `bottom`/`top` mid-pulse settles
  the relay at the new resting state when the pulse ends.
- **NVS persistence reworked** — per-relay keys `r0..rN` in namespace `relays`. `loadState()` no
  longer writes defaults, so **key presence encodes "has been set"** (absent ⇒ `unset`).
- **OLED status screen** — shows one label per relay via `relayDisp()`: `-` (unset) / `bot` /
  `top` / `tog` / `frc`, the in-flight pulse taking precedence. The PCF8574 screen now uses a
  2-column grid (the old single-initial scheme couldn't tell `top` from `tog`).
- **READMEs updated** — both variant READMEs reflect the new API, wiring guidance (wire each relay
  as a button or a latched selector), `ms` override, sample JSON, and OLED labels.

### Breaking changes / migration

- **2-relay endpoints renamed.** `/switch/power/{toggle,force}` → `/switch/relay1/{toggle,force}`
  and `/switch/mode/{bottom,top}` → `/switch/relay{N}/{bottom,top}`. Existing clients must update.
- **2-relay NVS key changed** from `modeTop` to per-relay `r{i}`. A device upgraded in place
  ignores the old `modeTop` value; relays start `unset` (resting de-energized) until re-latched.
- **`/status` shape changed.** The single `mode` field is gone; status now returns a `relays[]`
  array of `{relay, latched, state, busy}`.

### Notes

- All changes compile cleanly via the pinned profiles (~84% flash) but are **not yet verified on
  hardware** — flash and test before relying on them.
