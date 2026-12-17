"""Write relay_control_board_8relay.kicad_sch from design.py.

Every pin gets a short wire stub ending in a net label (or a power symbol), so the
schematic is a faithful, ERC-checkable netlist of design.py. Symbol UUIDs are saved
to uuids.json so gen_pcb.py can link footprints to their symbols.
"""
import json
import os
import sys
import uuid as _uuid

sys.path.insert(0, os.path.dirname(__file__))
import design as D  # noqa: E402
from sexp import Q, dump, find, findall, parse  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
NAME = 'relay_control_board_8relay'
SYMDIR = '/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols'
STUB = 2.54
OUT = {0: (-1, 0), 90: (0, 1), 180: (1, 0), 270: (0, -1)}      # pin angle -> outward (screen)
LBL_ANG = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}
POWER_SYM = {'+5V': 'power:+5V', 'GND': 'power:GND', '+3.3V': 'power:+3.3V'}

_lib_cache = {}
_ns = _uuid.UUID('6f1e2d3c-8a7b-4c5d-9e0f-112233445566')


def uid(*key):
    return Q(str(_uuid.uuid5(_ns, '/'.join(map(str, key)))))


def lib_file(lib):
    if lib == 'WT32':
        return os.path.join(PROJ, 'symbols', 'WT32-ETH01.kicad_sym')
    return os.path.join(SYMDIR, lib + '.kicad_sym')


def load_lib(lib):
    if lib not in _lib_cache:
        root = parse(open(lib_file(lib)).read())
        _lib_cache[lib] = {s[1]: s for s in findall(root, 'symbol')}
    return _lib_cache[lib]


def flat_symbol(lib_id):
    """Return a lib symbol node named lib_id, with `extends` resolved."""
    lib, name = lib_id.split(':', 1)
    syms = load_lib(lib)
    node = syms[name]
    ext = find(node, 'extends')
    if ext:
        parent = flat_symbol(lib + ':' + ext[1])
        pname = parent[1].split(':', 1)[1]
        props = {p[1]: p for p in findall(node, 'property')}
        out = []
        for x in parent:
            if isinstance(x, list) and x and x[0] == 'property':
                out.append(props.pop(x[1], x))
            elif isinstance(x, list) and x and x[0] == 'symbol':
                y = list(x)
                y[1] = Q(y[1].replace(pname + '_', name + '_', 1))
                out.append(y)
            else:
                out.append(x)
        # extra child-only properties go before the unit symbols
        idx = next(i for i, x in enumerate(out) if isinstance(x, list) and x and x[0] == 'symbol')
        for p in props.values():
            out.insert(idx, p)
        node = out
    node = list(node)
    node[1] = Q(lib_id)
    return node


def pins_of(sym, unit):
    """{pin_number: (x, y, angle)} in library coords for a unit (unit 0 = common)."""
    name = sym[1].split(':', 1)[1]
    out = {}
    for sub in findall(sym, 'symbol'):
        parts = sub[1][len(name) + 1:].split('_')
        u = int(parts[0])
        if u not in (0, unit):
            continue
        for pin in findall(sub, 'pin'):
            at = find(pin, 'at')
            num = find(pin, 'number')[1]
            out[str(num)] = (float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0,
                             str(find(pin, 'name')[1]))
    return out


def units_of(sym):
    name = sym[1].split(':', 1)[1]
    us = set()
    for sub in findall(sym, 'symbol'):
        u = int(sub[1][len(name) + 1:].split('_')[0])
        if u:
            us.add(u)
    return sorted(us) or [1]


def prop(key, val, x, y, hide=False, ang=0):
    eff = ['effects', ['font', ['size', 1.27, 1.27]]]
    if hide:
        eff.append(['hide', 'yes'])
    return ['property', Q(key), Q(val), ['at', x, y, ang], eff]


class Sch:
    def __init__(self):
        self.root_uuid = uid('root')
        self.items = []
        self.libs = {}
        self.pwr_n = 0
        self.uuids = {}
        self.nc = {}

    def lib(self, lib_id):
        if lib_id not in self.libs:
            self.libs[lib_id] = flat_symbol(lib_id)
        return self.libs[lib_id]

    def instance(self, lib_id, ref, value, x, y, unit=1, fields=(), pin_nums=(), in_bom=True, key=None):
        u = uid('sym', key or ref, unit)
        node = ['symbol', ['lib_id', Q(lib_id)], ['at', x, y, 0], ['unit', unit],
                ['exclude_from_sim', 'no'], ['in_bom', 'yes' if in_bom else 'no'], ['on_board', 'yes'],
                ['dnp', 'no'], ['uuid', u],
                prop('Reference', ref, x, y - 6.35, hide=ref.startswith('#')),
                prop('Value', value, x, y + 6.35, hide=ref.startswith('#PWR') and False)]
        for k, v in fields:
            node.append(prop(k, v, x, y, hide=True))
        for pn in pin_nums:
            node.append(['pin', Q(pn), ['uuid', uid('pin', key or ref, unit, pn)]])
        node.append(['instances', ['project', Q(NAME), ['path', Q('/' + self.root_uuid), ['reference', Q(ref)],
                                                         ['unit', unit]]]])
        self.items.append(node)
        return u

    def wire(self, x1, y1, x2, y2):
        self.items.append(['wire', ['pts', ['xy', x1, y1], ['xy', x2, y2]],
                           ['stroke', ['width', 0], ['type', 'default']], ['uuid', uid('w', x1, y1, x2, y2)]])

    def label(self, net, x, y, ang):
        just = ['justify', 'left', 'bottom'] if ang in (0, 90) else ['justify', 'right', 'bottom']
        self.items.append(['label', Q(net), ['at', x, y, ang],
                           ['effects', ['font', ['size', 1.27, 1.27]], just], ['uuid', uid('l', net, x, y)]])

    def no_connect(self, x, y):
        self.items.append(['no_connect', ['at', x, y], ['uuid', uid('nc', x, y)]])

    def power(self, net, x, y, flag=False):
        self.pwr_n += 1
        lib_id = 'power:PWR_FLAG' if flag else POWER_SYM[net]
        ref = '#FLG%02d' % self.pwr_n if flag else '#PWR%03d' % self.pwr_n
        self.lib(lib_id)
        self.instance(lib_id, ref, 'PWR_FLAG' if flag else net, x, y, pin_nums=['1'], in_bom=False)

    def text(self, s, x, y, size=2.0):
        self.items.append(['text', Q(s), ['exclude_from_sim', 'no'], ['at', x, y, 0],
                           ['effects', ['font', ['size', size, size]], ['justify', 'left', 'bottom']],
                           ['uuid', uid('t', s)]])

    def place(self, part, x, y, unit_pos=None):
        sym = self.lib(part['sym'])
        fields = [('Footprint', part['fp']), ('Datasheet', '~')]
        if part['lcsc']:
            fields.append(('LCSC', part['lcsc']))
        if part['desc']:
            fields.append(('Description', part['desc']))
        units = units_of(sym)
        for k, unit in enumerate(units):
            ux, uy = (x, y) if not unit_pos else unit_pos[k]
            pins = pins_of(sym, unit)
            in_bom = (find(sym, 'in_bom') or ['in_bom', 'yes'])[1] == 'yes'
            u = self.instance(part['sym'], part['ref'], part['value'], ux, uy, unit, fields, sorted(pins), in_bom=in_bom)
            if k == 0:
                self.uuids[part['ref']] = str(u)
            done = set()
            for num, (px, py, pa, pname) in pins.items():
                sx, sy = round(ux + px, 2), round(uy - py, 2)
                if (sx, sy) in done:
                    continue        # stacked pins (G5V-1 pins 5/6) share one connection
                done.add((sx, sy))
                net = part['pins'].get(num)
                if not net:
                    self.no_connect(sx, sy)
                    uref = part['ref'] + (chr(ord('A') + unit - 1) if len(units) > 1 else '')
                    self.nc.setdefault(part['ref'], {})[num] = 'unconnected-(%s-%s-Pad%s)' % (uref, pname, num)
                    continue
                ox, oy = OUT[pa % 360]
                ex, ey = round(sx + ox * STUB, 2), round(sy + oy * STUB, 2)
                self.wire(sx, sy, ex, ey)
                if net in POWER_SYM:
                    self.power(net, ex, ey)
                else:
                    self.label(net, ex, ey, LBL_ANG[(ox, oy)])

    def write(self, path):
        root = ['kicad_sch', ['version', 20260306], ['generator', Q('eeschema')], ['generator_version', Q('10.0')],
                ['uuid', self.root_uuid], ['paper', Q('A2')],
                ['title_block', ['title', Q('Relay Control Board - 8 relay (PCF8574)')],
                 ['comment', 1, Q('WT32-ETH01 carrier: 8x G5V-1 relays driven by a PCF8574 via 2N3906 high-side '
                                  'switches (active-low, matches RELAY_ACTIVE_LOW=1)')],
                 ['comment', 2, Q('Generated by scripts/gen_sch.py from scripts/design.py - edit design.py and '
                                  're-run rather than editing by hand')]],
                ['lib_symbols'] + list(self.libs.values())]
        root += self.items
        root.append(['sheet_instances', ['path', Q('/'), ['page', Q('1')]]])
        root.append(['embedded_fonts', 'no'])
        with open(path, 'w') as f:
            f.write(dump(root) + '\n')


def grid(v):
    return round(round(v / 2.54) * 2.54, 2)


def main():
    s = Sch()
    by_ref = {p['ref']: p for p in D.parts}
    placed = set()

    def put(ref, x, y, **kw):
        s.place(by_ref[ref], grid(x), grid(y), **kw)
        placed.add(ref)

    # --- power + MCU (top band)
    s.text('Power input', 25, 30)
    put('J1', 35, 50)
    put('D17', 60, 50)
    put('C1', 85, 50)
    put('C2', 100, 50)
    s.power('+5V', grid(115), grid(45), flag=True)
    s.wire(grid(115), grid(45), grid(115), grid(50))
    s.power('+5V', grid(115), grid(50))
    s.power('GND', grid(125), grid(50), flag=True)
    s.power('GND', grid(125), grid(50))
    s.text('WT32-ETH01 (mounted upside down on 15 mm sockets)', 150, 30)
    put('U1', 180, 75)
    s.text('PROG/RUN: PROG = IO0 to GND and OLED/I2C-pull-up 3V3 cut (strapping pins IO2/IO15 free)', 240, 30, 1.5)
    sw = by_ref['SW1']
    s.place(sw, grid(260), grid(50), unit_pos=[(grid(260), grid(50)), (grid(260), grid(70))])
    placed.add('SW1')
    put('J2', 300, 50)
    put('J3', 330, 50)
    put('SW2', 360, 50)
    s.text('SW2: manual button in parallel with relay 1 COM-NO', 345, 38, 1.5)

    # --- I2C level shifter + expander
    s.text('I2C level shift (3V3 <-> 5V) and PCF8574 expander (address 0x20)', 25, 110)
    put('R25', 35, 130)
    put('R26', 50, 130)
    put('Q9', 70, 130)
    put('Q10', 95, 130)
    put('R27', 115, 130)
    put('R28', 130, 130)
    put('U2', 170, 135)
    put('C3', 205, 130)
    for i, h in enumerate(('H1', 'H2', 'H3', 'H4')):
        put(h, 240 + 12 * i, 130)

    # --- relay channels
    s.text('Relay channels: PCF Pn low -> 2N3906 on -> coil energised (Pn powers up high = all off). '
           'G5V-1 pins: 5/6 COM, 1 NC, 10 NO, 2-9 coil', 25, 175, 1.5)
    for n in range(1, 9):
        col = (n - 1) % 4
        row = (n - 1) // 4
        x0 = 35 + col * 100
        y0 = 200 + row * 100
        s.text('Relay %d (PCF P%d)' % (n, n - 1), x0 - 10, y0 - 12, 1.5)
        put('R%d' % n, x0, y0)
        put('R%d' % (8 + n), x0 + 15, y0)
        put('Q%d' % n, x0 + 30, y0)
        put('D%d' % n, x0 + 50, y0)
        put('R%d' % (16 + n), x0, y0 + 35)
        put('D%d' % (8 + n), x0 + 15, y0 + 35)
        put('K%d' % n, x0 + 45, y0 + 40)
        put('J%d' % (10 + n), x0 + 75, y0 + 40)

    missing = [p['ref'] for p in D.parts if p['ref'] not in placed]
    if missing:
        raise SystemExit('not placed in schematic: %s' % missing)
    s.write(os.path.join(PROJ, NAME + '.kicad_sch'))
    json.dump({'uuids': s.uuids, 'nc': s.nc}, open(os.path.join(HERE, 'uuids.json'), 'w'), indent=1, sort_keys=True)
    print('schematic written, %d symbols' % len(s.uuids))


if __name__ == '__main__':
    main()
