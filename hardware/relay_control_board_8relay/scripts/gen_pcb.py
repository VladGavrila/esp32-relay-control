"""Build relay_control_board_8relay.kicad_pcb from design.py.

Run with KiCad's bundled Python:
  /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 gen_pcb.py [--route]
"""
import json
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
import design as D  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
NAME = 'relay_control_board_8relay'
PCB = os.path.join(PROJ, NAME + '.kicad_pcb')
FPLIB = '/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints'
UUIDS = os.path.join(HERE, 'uuids.json')   # symbol uuids written by gen_sch.py


def mm(v):
    return pcbnew.FromMM(v)


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def load_fp(fpid):
    lib, name = fpid.split(':', 1)
    path = os.path.join(PROJ, 'footprints') if lib == 'relay_control_board' else os.path.join(FPLIB, lib + '.pretty')
    f = pcbnew.FootprintLoad(path, name)
    if f is None:
        raise RuntimeError('footprint not found: ' + fpid)
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f


def add_text(b, text, x, y, size=1.0, layer=pcbnew.F_SilkS, angle=0, thick=0.15, bold=False):
    t = pcbnew.PCB_TEXT(b)
    t.SetText(text)
    t.SetPosition(V(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(thick))
    t.SetTextAngleDegrees(angle)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    b.Add(t)
    return t


def add_line(b, x1, y1, x2, y2, layer, w=0.1):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(x1, y1))
    s.SetEnd(V(x2, y2))
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    b.Add(s)


def build():
    b = pcbnew.CreateEmptyBoard()
    ds = b.GetDesignSettings()
    ds.SetCopperLayerCount(2)

    # nets
    netinfo = {}
    for name in sorted(D.nets()):
        # schematic local labels become '/NAME'; power symbols keep their bare name
        ni = pcbnew.NETINFO_ITEM(b, name if name in ('+5V', 'GND', '+3.3V') else '/' + name)
        b.Add(ni)
        netinfo[name] = ni

    meta = json.load(open(UUIDS)) if os.path.exists(UUIDS) else {'uuids': {}, 'nc': {}}
    uuids = meta['uuids']
    for ref, pins in meta['nc'].items():          # schematic names for no-connect pins
        for net in pins.values():
            ni = pcbnew.NETINFO_ITEM(b, net)
            b.Add(ni)
            netinfo[net] = ni

    for p in D.parts:
        f = load_fp(p['fp'])
        f.SetReference(p['ref'])
        f.SetValue(p['value'])
        f.SetOrientationDegrees(p['rot'])
        f.SetPosition(V(*p['pos']))
        if p['ref'] in uuids:
            f.SetPath(pcbnew.KIID_PATH('/' + uuids[p['ref']]))
            f.SetSheetname('/')
            f.SetSheetfile(NAME + '.kicad_sch')
        for k, v in (('LCSC', p['lcsc']), ('Description', p['desc'])):
            if v:
                f.SetField(k, v)
                f.GetField(k).SetVisible(False)
        for pad in f.Pads():
            net = p['pins'].get(pad.GetNumber()) or meta['nc'].get(p['ref'], {}).get(pad.GetNumber())
            if net:
                pad.SetNet(netinfo[net])
        b.Add(f)

    # outline
    x0, y0, w, h = D.BOARD['x0'], D.BOARD['y0'], D.BOARD['w'], D.BOARD['h']
    r = pcbnew.PCB_SHAPE(b)
    r.SetShape(pcbnew.SHAPE_T_RECT)
    r.SetStart(V(x0, y0))
    r.SetEnd(V(x0 + w, y0 + h))
    r.SetLayer(pcbnew.Edge_Cuts)
    r.SetWidth(mm(0.1))
    b.Add(r)
    return b, netinfo


def fp(b, ref):
    return b.FindFootprintByReference(ref)


def pad_xy(b, ref, num):
    for pad in fp(b, ref).Pads():
        if pad.GetNumber() == num:
            p = pad.GetPosition()
            return pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
    raise KeyError((ref, num))


def silk(b):
    """Board-level silkscreen: terminal/connector labels, title."""
    for n, kx, top in D.CHANNELS:
        jref = 'J%d' % (10 + n)
        for i, lab in enumerate(('NC', 'COM', 'NO')):
            x, y = pad_xy(b, jref, str(i + 1))
            add_text(b, lab, x, y + (4.86 if top else -4.86), size=0.9, thick=0.14)
    # power / prog
    x, y = pad_xy(b, 'J1', '1')
    add_text(b, '+5V', x, y - 4.6, size=1.0)
    x, y = pad_xy(b, 'J1', '2')
    add_text(b, 'GND', x, y - 4.6, size=1.0)
    x, y = pad_xy(b, 'SW1', '6')
    add_text(b, 'PROG', x, y + 2.2, size=0.9, thick=0.14)
    x, y = pad_xy(b, 'SW1', '4')
    add_text(b, 'RUN', x, y + 2.2, size=0.9, thick=0.14)
    for i, lab in enumerate(('GND', '3V3', 'SCL', 'SDA')):
        x, y = pad_xy(b, 'J2', str(i + 1))
        add_text(b, lab, x, y + 2.6, size=0.8, thick=0.12)
    add_text(b, 'OLED', pad_xy(b, 'J2', '1')[0] - 4.6, pad_xy(b, 'J2', '1')[1], size=1.0)
    for i, lab in enumerate(('GND', '5V', 'TX0', 'RX0')):
        x, y = pad_xy(b, 'J3', str(i + 1))
        add_text(b, lab, x - 3.4, y, size=0.8, thick=0.12)
    add_text(b, 'K1 MANUAL', pad_xy(b, 'SW2', '1')[0] + 3.25, pad_xy(b, 'SW2', '2')[1] + 1.75, size=0.8, thick=0.12)


def _bb(item):
    r = item.GetBoundingBox()
    return [pcbnew.ToMM(r.GetLeft()), pcbnew.ToMM(r.GetTop()), pcbnew.ToMM(r.GetRight()), pcbnew.ToMM(r.GetBottom())]


def _hit(a, b, m=0.0):
    return a[0] - m < b[2] and b[0] - m < a[2] and a[1] - m < b[3] and b[1] - m < a[3]


def _shape_boxes(sh):
    """Silk shape -> list of small boxes (rectangles split into edges)."""
    if sh.GetShape() == pcbnew.SHAPE_T_RECT:
        x0, y0, x1, y1 = _bb(sh)
        w = pcbnew.ToMM(sh.GetWidth()) / 2
        return [[x0, y0, x1, y0 + 2 * w], [x0, y1 - 2 * w, x1, y1], [x0, y0, x0 + 2 * w, y1], [x1 - 2 * w, y0, x1, y1]]
    return [_bb(sh)]


def place_refs(b):
    """Put every reference designator where it clears pads, silk and other text."""
    x0, y0, w, h = D.BOARD['x0'], D.BOARD['y0'], D.BOARD['w'], D.BOARD['h']
    obst = []
    for f in b.GetFootprints():
        for pad in f.Pads():
            obst.append(_bb(pad))
        for g in list(f.GraphicalItems()):
            if g.GetLayer() != pcbnew.F_SilkS:
                continue
            if g.GetClass() == 'PCB_TEXT':
                if f.GetReference().startswith('D') and g.GetText() == 'K':
                    f.Remove(g)
                    continue
                obst.append(_bb(g))
            else:
                obst += _shape_boxes(g)
    for d in b.GetDrawings():
        if d.GetLayer() == pcbnew.F_SilkS:
            obst.append(_bb(d))
    order = sorted(b.GetFootprints(), key=lambda f: -_bb(f)[2] + _bb(f)[0])
    for f in order:
        ref = f.Reference()
        ref.SetLayer(pcbnew.F_SilkS)
        sz = 0.9 if f.GetReference()[0] in 'RCDQ' and len(f.Pads()) <= 3 else 1.0
        ref.SetTextSize(pcbnew.VECTOR2I(mm(sz), mm(sz)))
        ref.SetTextThickness(mm(0.14))
        ref.SetKeepUpright(True)
        cy = f.GetCourtyard(pcbnew.F_CrtYd).BBox()
        cx0, cy0, cx1, cy1 = (pcbnew.ToMM(cy.GetLeft()), pcbnew.ToMM(cy.GetTop()),
                              pcbnew.ToMM(cy.GetRight()), pcbnew.ToMM(cy.GetBottom()))
        mx, my = (cx0 + cx1) / 2, (cy0 + cy1) / 2
        cands = []
        for ang in (0, 90):
            ref.SetTextAngleDegrees(ang)
            ref.SetPosition(V(0, 0))
            tb = _bb(ref)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            base = [(mx, my), (mx, cy0 - th / 2 - 0.15), (mx, cy1 + th / 2 + 0.15),
                    (cx0 - tw / 2 - 0.15, my), (cx1 + tw / 2 + 0.15, my)]
            for bx, by in base:
                for dx in (0, -1, 1, -2, 2, -3, 3):
                    for dy in (0, -0.6, 0.6, -1.2, 1.2):
                        cands.append((ang, bx + dx, by + dy, abs(dx) + abs(dy) + (0.5 if ang else 0)))
        cands.sort(key=lambda c: c[3])
        placed = False
        for ang, x, y, _ in cands:
            ref.SetTextAngleDegrees(ang)
            ref.SetPosition(V(x, y))
            tb = _bb(ref)
            if tb[0] < x0 + 0.5 or tb[1] < y0 + 0.5 or tb[2] > x0 + w - 0.5 or tb[3] > y0 + h - 0.5:
                continue
            if any(_hit(tb, o, 0.2) for o in obst):
                continue
            obst.append(tb)
            placed = True
            break
        if not placed:
            ref.SetLayer(pcbnew.F_Fab)
            ref.SetTextAngleDegrees(0)
            ref.SetPosition(f.GetPosition())
            print('  ref on Fab only:', f.GetReference())


def add_gnd_zones(b):
    x0, y0, w, h = D.BOARD['x0'], D.BOARD['y0'], D.BOARD['w'], D.BOARD['h']
    gnd = b.GetNetsByName()['GND']
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(gnd)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)):
            ol.Append(mm(x), mm(y))
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        z.SetThermalReliefGap(mm(0.5))
        z.SetThermalReliefSpokeWidth(mm(0.5))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())


def main():
    b, _ = build()
    silk(b)
    place_refs(b)
    if '--route' in sys.argv:
        import route
        route.route_board(b)
        add_gnd_zones(b)
    pcbnew.SaveBoard(PCB, b)
    print('saved', PCB)


if __name__ == '__main__':
    main()
