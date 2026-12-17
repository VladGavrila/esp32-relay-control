"""Circuit + placement for the 8-relay PCF8574 WT32-ETH01 carrier board.

Single source of truth used by gen_sch.py (schematic) and gen_pcb.py (board),
so the two can never disagree on nets.

Relay pinout (Omron G5V-1 datasheet, bottom view): 5/6 = COM, 1 = NC, 10 = NO, 2-9 = coil.
Terminal order per channel: 1 = NC, 2 = COM, 3 = NO.

Relay driver (per channel, active-low to match the firmware's RELAY_ACTIVE_LOW=1):
    PCF8574 Pn --1k--> base of 2N3906 PNP (emitter +5V, 10k base-emitter pull-up)
    collector -> relay coil -> GND, 1N4148 flyback, 1k + LED "Kn ON" to GND.
    PCF8574 pins power up HIGH -> PNP off -> no relay clicks at boot.
The PCF8574 runs at 5V so a HIGH output fully turns the PNP off; the I2C bus is
level-shifted (BSS138) between the 3.3V ESP32/OLED side and the 5V PCF side.
"""

BOARD = dict(x0=100.0, y0=50.0, w=97.0, h=93.0)
CY = BOARD['y0'] + BOARD['h'] / 2  # 96.5, centre line between relay rows

# Symbol lib ids
SYM = {
    'R': 'Device:R', 'C': 'Device:C', 'CP': 'Device:C_Polarized', 'LED': 'Device:LED',
    '1N4148': 'Diode:1N4148', '1N5819': 'Diode:1N5819', 'G5V1': 'Relay:G5V-1',
    'PNP': 'Transistor_BJT:2N3906', 'BSS138': 'Transistor_FET:BSS138',
    'PCF': 'Interface_Expansion:PCF8574P', 'WT32': 'WT32:WT32-ETH01',
    'C2': 'Connector_Generic:Conn_01x02', 'C3': 'Connector_Generic:Conn_01x03',
    'C4': 'Connector_Generic:Conn_01x04', 'DPDT': 'Switch:SW_DPDT_x2', 'PUSH': 'Switch:SW_Push',
    'HOLE': 'Mechanical:MountingHole',
}

FP = {
    'R1206': 'Resistor_SMD:R_1206_3216Metric_Pad1.30x1.75mm_HandSolder',
    'C1206': 'Capacitor_SMD:C_1206_3216Metric_Pad1.33x1.80mm_HandSolder',
    'LED1206': 'LED_SMD:LED_1206_3216Metric_Pad1.42x1.75mm_HandSolder',
    'DO35': 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal',
    'DO41': 'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal',
    'CP63': 'Capacitor_THT:CP_Radial_D6.3mm_P2.50mm',
    'TO92': 'Package_TO_SOT_THT:TO-92_Inline',
    'SOT23': 'Package_TO_SOT_SMD:SOT-23',
    'DIP16': 'Package_DIP:DIP-16_W7.62mm',
    'G5V1': 'Relay_THT:Relay_SPDT_Omron_G5V-1',
    'PT2': 'TerminalBlock_Phoenix:TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal',
    'PT3': 'TerminalBlock_Phoenix:TerminalBlock_Phoenix_PT-1,5-3-3.5-H_1x03_P3.50mm_Horizontal',
    'HDR4': 'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical',
    'SKT4': 'Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical',
    'DPDT': 'Button_Switch_THT:SW_CK_JS202011CQN_DPDT_Straight',
    'PUSH': 'Button_Switch_THT:SW_PUSH_6mm',
    'WT32': 'relay_control_board:WT32-ETH01_Socket_2x13_P2.54mm_Inverted',
    'HOLE': 'MountingHole:MountingHole_3.2mm_M3',
}

PT_DESC = ('Screw terminal, 3.5mm pitch, horizontal wire entry. Footprint: Phoenix PT 1,5/x-3,5-H; '
           'LCSC part is the pin-compatible DIBO DB301V-3.5 equivalent.')

# Known-good LCSC numbers (same parts as the 2-relay board) + new parts.
LCSC = {
    'G5V1': 'C28695', '1N4148': 'C402212', '1N5819': 'C2474', 'LED': 'C965825',
    'R1k': 'C4410', 'CP100u': 'C43805', 'PT2': 'C695629', 'PT3': 'C695630',
    'HDR4': 'C5116483', 'DPDT': 'C221663', 'PUSH': 'C393938',
    # new parts on this board, verified on lcsc.com product pages. 2N3906 (TO-92) and
    # PCF8574 (DIP-16) could not be confirmed on LCSC, so they stay unassigned.
    'R10k': 'C17902', 'R4k7': 'C17936', 'C100n1206': 'C24497', 'BSS138': 'C82045', 'PNP': '', 'PCF': '',
}

parts = []  # dicts: ref, sym, value, fp, lcsc, desc, pins{pin:net}, pos(x,y), rot, group


def P(ref, sym, value, fp, pins, pos, rot=0, lcsc='', desc='', group='misc', silk_ref=True):
    parts.append(dict(ref=ref, sym=SYM[sym], value=value, fp=FP[fp], pins=pins, pos=pos, rot=rot,
                      lcsc=lcsc, desc=desc, group=group, silk_ref=silk_ref))


# ---------------------------------------------------------------- power / MCU
UX, UY = 119.5, 77.0
P('U1', 'WT32', 'WT32-ETH01', 'WT32', {
    '12': '+5V', '2': 'GND', '9': 'GND', '11': 'GND', '17': 'GND', '26': 'GND',
    '3': '+3.3V', '10': '+3.3V', '16': 'IO0_BOOT', '14': 'TXD0', '15': 'RXD0',
    '25': 'SDA_3V3', '20': 'SCL_3V3',
}, (UX, UY), group='mcu',
  desc='WT32-ETH01 mounted upside down on two 1x13 15mm female headers (user-supplied module).')
P('J1', 'C2', '5V_IN', 'PT2', {'1': 'VIN', '2': 'GND'}, (110.0, 137.36), lcsc=LCSC['PT2'], desc=PT_DESC, group='power')
P('D17', '1N5819', '1N5819', 'DO41', {'1': '+5V', '2': 'VIN'}, (124.5, 131.0), rot=180, lcsc=LCSC['1N5819'], group='power')
P('C1', 'CP', '100uF', 'CP63', {'1': '+5V', '2': 'GND'}, (124.0, 124.5), rot=180, lcsc=LCSC['CP100u'], group='power')
P('C2', 'C', '100nF', 'C1206', {'1': '+5V', '2': 'GND'}, (105.0, 66.0), rot=90, lcsc=LCSC['C100n1206'], group='power')
P('J2', 'C4', 'OLED_Socket_1x04_P2.54mm_H15mm', 'SKT4',
  {'1': 'GND', '2': 'OLED_3V3', '3': 'SCL_3V3', '4': 'SDA_3V3'}, (115.69, 117.8), rot=90, group='mcu',
  desc='OLED socket: 1x04 female header, 2.54mm, 15mm body height (OLED board ~17.5mm above PCB, '
       'clears the 10mm G5V-1 relays). Pinout GND, VCC(3V3), SCL, SDA.')
P('J3', 'C4', 'PROG_UART', 'HDR4', {'1': 'GND', '2': '+5V', '3': 'TXD0', '4': 'RXD0'},
  (191.5, 84.0), lcsc=LCSC['HDR4'], group='mcu')
P('SW1', 'DPDT', 'PROG/RUN', 'DPDT',
  {'1': 'GND', '2': 'IO0_BOOT', '3': None, '4': 'OLED_3V3', '5': '+3.3V', '6': None},
  (137.5, 96.6), lcsc=LCSC['DPDT'], group='mcu')

# ---------------------------------------------------------------- I2C + expander
# PCF8574P (DIP-16) rotated 270: pins 1..8 on the top row (pin1 rightmost),
# pins 9..16 on the bottom row (pin9 leftmost).
PCF_X, PCF_Y = 166.9, 92.7
P('U2', 'PCF', 'PCF8574P', 'DIP16', {
    '1': 'GND', '2': 'GND', '3': 'GND', '8': 'GND', '16': '+5V', '13': None,
    '14': 'SCL_5V', '15': 'SDA_5V',
    '4': 'P0', '5': 'P1', '6': 'P2', '7': 'P3', '9': 'P4', '10': 'P5', '11': 'P6', '12': 'P7',
}, (PCF_X, PCF_Y), rot=270, lcsc=LCSC['PCF'], group='i2c',
  desc='PCF8574P/PCF8574N I2C expander, DIP-16 (socket recommended), address 0x20 (A0-A2 = GND). '
       'No verified LCSC number. A PCF8574AP also works with PCF_ADDR 0x38.')
P('C3', 'C', '100nF', 'C1206', {'1': '+5V', '2': 'GND'}, (170.5, 102.2), rot=90, lcsc=LCSC['C100n1206'], group='i2c')
# BSS138 level shifters: G=1 S=2 D=3
P('Q9', 'BSS138', 'BSS138', 'SOT23', {'1': 'OLED_3V3', '2': 'SDA_3V3', '3': 'SDA_5V'}, (176.5, 98.5), lcsc=LCSC['BSS138'], group='i2c')
P('Q10', 'BSS138', 'BSS138', 'SOT23', {'1': 'OLED_3V3', '2': 'SCL_3V3', '3': 'SCL_5V'}, (176.5, 104.0), lcsc=LCSC['BSS138'], group='i2c')
P('R25', 'R', '4.7k', 'R1206', {'1': 'SDA_3V3', '2': 'OLED_3V3'}, (181.5, 89.6), rot=90, lcsc=LCSC['R4k7'], group='i2c')
P('R26', 'R', '4.7k', 'R1206', {'1': 'SCL_3V3', '2': 'OLED_3V3'}, (184.5, 89.6), rot=90, lcsc=LCSC['R4k7'], group='i2c')
P('R27', 'R', '4.7k', 'R1206', {'1': 'SDA_5V', '2': '+5V'}, (181.5, 96.6), rot=90, lcsc=LCSC['R4k7'], group='i2c')
P('R28', 'R', '4.7k', 'R1206', {'1': 'SCL_5V', '2': '+5V'}, (184.5, 96.6), rot=90, lcsc=LCSC['R4k7'], group='i2c')

# ---------------------------------------------------------------- relay channels
CH_PITCH = 12.5
CH_X0 = 137.5          # relay pin-1 x of the leftmost bottom-row channel
CHANNELS = []          # (n, kx, top?)


def _rot180(x, y, xc):
    return 2 * xc - x, 2 * CY - y


def channel(n, col, top):
    """Bottom-row geometry defined here; top-row channels are the same block
    rotated 180 deg about (channel centre x, board centre line)."""
    kx = CH_X0 + CH_PITCH * col
    Ky = 120.0                           # relay pin-1 y (bottom row)
    S = Ky - 122.0                       # driver block offset
    xc = kx + 2.54                       # rotate about relay centre so columns line up
    pn = 'P%d' % (n - 1)
    drv, qb, la = 'K%d_DRV' % n, 'Q%d_B' % n, 'K%d_LED' % n
    com, nc, no = 'K%d_COM' % n, 'K%d_NC' % n, 'K%d_NO' % n
    items = [
        # ref, sym, value, fp, pins, (x,y), rot, lcsc
        ('K%d' % n, 'G5V1', 'G5V-1-5VDC', 'G5V1', {'1': nc, '2': 'GND', '5': com, '6': com, '9': drv, '10': no},
         (kx, Ky), 0, LCSC['G5V1']),
        ('J%d' % (10 + n), 'C3', 'RELAY%d_SPDT' % n, 'PT3', {'1': nc, '2': com, '3': no},
         (kx - 0.96, 137.36), 0, LCSC['PT3']),
        ('D%d' % n, '1N4148', '1N4148', 'DO35', {'1': drv, '2': 'GND'}, (kx + 6.0, 119.0 + S), 180, LCSC['1N4148']),
        ('Q%d' % n, 'PNP', '2N3906', 'TO92', {'1': '+5V', '2': qb, '3': drv}, (kx - 1.0, 114.6 + S), 0, LCSC['PNP']),
        ('D%d' % (8 + n), 'LED', 'K%d_ON' % n, 'LED1206', {'1': 'GND', '2': la}, (kx + 5.6, 115.4 + S), 0, LCSC['LED']),
        ('R%d' % (16 + n), 'R', '1k', 'R1206', {'1': drv, '2': la}, (kx + 5.6, 112.4 + S), 0, LCSC['R1k']),
        ('R%d' % n, 'R', '1k', 'R1206', {'1': pn, '2': qb}, (kx + 5.6, 109.4 + S), 0, LCSC['R1k']),
        ('R%d' % (8 + n), 'R', '10k', 'R1206', {'1': qb, '2': '+5V'}, (kx - 0.2, 109.4 + S), 0, LCSC['R10k']),
    ]
    for ref, sym, val, fp, pins, (x, y), rot, lc in items:
        if top:
            x, y = _rot180(x, y, xc)
            rot = (rot + 180) % 360
        P(ref, sym, val, fp, pins, (round(x, 3), round(y, 3)), rot, lcsc=lc,
          desc=PT_DESC if fp == 'PT3' else '', group='ch%d' % n)
    CHANNELS.append((n, kx, top))


for i in range(4):
    channel(1 + i, i, top=True)        # relays 1-4: top row, left to right
for i in range(4):
    channel(5 + i, i, top=False)       # relays 5-8: bottom row, left to right

# manual push button in parallel with relay 1 (COM-NO), like the 2-relay board
P('SW2', 'PUSH', 'K1_MANUAL', 'PUSH', {'1': 'K1_COM', '2': 'K1_NO'}, (135.6, 88.6), lcsc=LCSC['PUSH'], group='ch1')

# ---------------------------------------------------------------- mechanical
for i, (x, y) in enumerate([(103.5, 53.5), (193.5, 53.5), (103.5, 139.5), (193.5, 139.5)]):
    P('H%d' % (i + 1), 'HOLE', 'M3', 'HOLE', {}, (x, y), group='mech')

POWER_NETS = {'+5V', 'GND', 'VIN'}
WIDE_NETS = POWER_NETS | {'K%d_%s' % (n, s) for n in range(1, 9) for s in ('COM', 'NC', 'NO')}


def nets():
    out = {}
    for p in parts:
        for pin, net in p['pins'].items():
            if net:
                out.setdefault(net, []).append((p['ref'], pin))
    return out
