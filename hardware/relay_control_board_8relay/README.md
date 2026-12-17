# 8-relay carrier board (WT32-ETH01 + PCF8574): prototype

This is the 8-relay version of `../relay_control_board`. It is built for the
`wt32_relay_controller_pcf8574` firmware and works with its default settings:
`NUM_RELAYS 8`, `PCF_ADDR 0x20`, `RELAY_ACTIVE_LOW 1`, SDA on IO2 and SCL on IO15.

- 97 × 93 mm, 2 layers, GND pour on both layers, fully routed.
- ERC, DRC and schematic parity are all clean (0 violations).
- Fab files: `output/relay_control_board_8relay_gerbers_jlcpcb.zip`
- BOMs: `output/bom.csv` and `output/bom_jlcpcb.csv`
- Schematic: `output/relay_control_board_8relay_schematic.pdf`

## Circuit

| Block | Parts | Notes |
|-------|-------|-------|
| Power | J1, D17 (1N5819), C1, C2 | Reverse-polarity protected 5 V input. Total load is about 0.55 A with all 8 relays on. |
| MCU | U1 (WT32-ETH01, upside down on two 15 mm 1x13 sockets), J3 UART, SW1 PROG/RUN | Same arrangement as the 2-relay board. In PROG, SW1 grounds IO0 and cuts the 3V3 to the OLED and the I²C pull-ups, so IO2 and IO15 are free for download mode. |
| OLED | J2 (15 mm socket, GND/3V3/SCL/SDA) | Sits below the module. The OLED overhangs J1, C1 and D17, which are all low parts. |
| I²C | Q9/Q10 BSS138, R25–R28 4.7k | Bidirectional 3.3 V ↔ 5 V level shift. |
| Expander | U2 PCF8574P (DIP-16), C3 | Powered from 5 V. A0–A2 are tied to GND, giving address 0x20. |
| Relay n (×8) | Kn G5V-1-5VDC, Qn 2N3906, Rn 1k, R(8+n) 10k, Dn 1N4148, D(8+n) LED + R(16+n) 1k, J(10+n) | Active-low high-side driver: Pn LOW turns on the PNP, which energises the coil and the LED. |
| Manual | SW2 | Push button wired across relay 1 COM–NO, as on the 2-relay board. |

**Why PNP and a 5 V PCF8574.** The PCF8574 pins power up HIGH, and a HIGH at 5 V
holds each PNP fully off. So no relay clicks while the board boots. The firmware
then writes `0xFF` (all off) and re-applies any relay latched `top`.

**Relay pins (Omron G5V-1 datasheet, bottom view).** COM = 5 and 6, NC = 1,
NO = 10, coil = 2–9. Each terminal block reads **NC | COM | NO** on its
silkscreen. Relays 1–4 are on the top edge and relays 5–8 on the bottom edge,
numbered left to right.

## Regenerating

`scripts/design.py` is the single source of truth: parts, nets and placement.
The schematic, the PCB and the BOMs are generated from it. Edit `design.py`,
then run:

```bash
./scripts/export.sh
```

The script does the following:

1. `gen_sch.py` writes the schematic, using one net label per pin.
2. `gen_pcb.py --route` places the footprints and routes the board with
   `route.py`. That is a small 2-layer grid router, used because Freerouting
   needs Java. Then it pours GND on both layers.
3. `gen_bom.py` writes the BOMs.
4. It runs ERC and DRC, failing on any error, and exports the Gerbers, drill
   files, zip, PDF and renders.

Hand edits made in KiCad will be overwritten the next time you regenerate.
Once the layout is final, stop regenerating and edit in KiCad instead.

## Before ordering or assembling

- **LCSC numbers missing.** The 2N3906 (TO-92) and the PCF8574 (DIP-16) have no
  verified LCSC number, so they are blank in the BOM. The 15 mm sockets were
  also unassigned on the 2-relay board.
- **Needs bench testing.** This prototype has not been built. Check the
  following on real hardware:
  - the OLED and module clearances;
  - the relay drive (about 4 mA of base current, so the PCF8574 sinks about
    34 mA in total);
  - flashing in the PROG position.
