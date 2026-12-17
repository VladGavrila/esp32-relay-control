"""Small 2-layer grid maze router (A*, 45-degree moves, vias) for gen_pcb.py.

Not a general autorouter: it is good enough for this board's short, local nets.
Clearances are computed exactly against pad/track geometry at grid points, with a
safety margin so KiCad DRC (0.2 mm) passes.
"""
import heapq
import math

import numpy as np
import pcbnew

import design as D

G = 0.25            # grid pitch (mm)
CLR = 0.2 + 0.07    # routing clearance incl. margin (DRC rule is 0.2)
EDGE = 0.5          # copper-to-edge
HW = {'sig': 0.15, 'pow': 0.3}      # track half-widths (0.3 / 0.6 mm)
VIA_R, VIA_DRILL = 0.3, 0.3          # 0.6 mm via, 0.3 mm drill
HOLE_CLR = 0.25 + 0.05

ORTH, DIAG = 10, 14
LAYER_MUL = (1.0, 1.35)             # B.Cu is the GND plane: discourage tracks there
VIA_COST = 45
TURN = {0: 0, 1: 2, 2: 6, 3: 30, 4: 60}
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def cls(net):
    return 'pow' if net.lstrip('/') in D.WIDE_NETS else 'sig'


class Router:
    def __init__(self, board):
        self.b = board
        x0, y0, w, h = D.BOARD['x0'], D.BOARD['y0'], D.BOARD['w'], D.BOARD['h']
        self.x0, self.y0 = x0, y0
        self.W = int(round(w / G)) + 1
        self.H = int(round(h / G)) + 1
        self.xs = x0 + np.arange(self.W) * G
        self.ys = y0 + np.arange(self.H) * G
        self.netid = {}
        self.netname = []
        # owner arrays per class per layer: -1 free, k net, -2 multiple/blocked
        self.own = {c: np.full((2, self.H, self.W), -1, np.int32) for c in HW}
        self.novia = np.zeros((self.H, self.W), bool)
        self.pads = []      # dicts
        self.tracks = []    # (net, layer, x1,y1,x2,y2, hw)
        self.vias = []      # (net, x, y)
        self._edges()
        self._collect_pads()

    # ------------------------------------------------------------------ geometry
    def nid(self, name):
        if name not in self.netid:
            self.netid[name] = len(self.netname)
            self.netname.append(name)
        return self.netid[name]

    def window(self, xmin, ymin, xmax, ymax):
        i0 = max(0, int(math.floor((xmin - self.x0) / G)))
        i1 = min(self.W, int(math.ceil((xmax - self.x0) / G)) + 1)
        j0 = max(0, int(math.floor((ymin - self.y0) / G)))
        j1 = min(self.H, int(math.ceil((ymax - self.y0) / G)) + 1)
        return j0, j1, i0, i1

    def _mark(self, net, layers, dist_fn, bbox, extra=0.0):
        """Mark cells close to an object of `net` as unavailable to other nets."""
        reach = max(HW.values()) + CLR + extra
        j0, j1, i0, i1 = self.window(bbox[0] - reach, bbox[1] - reach, bbox[2] + reach, bbox[3] + reach)
        if j0 >= j1 or i0 >= i1:
            return
        X, Y = np.meshgrid(self.xs[i0:i1], self.ys[j0:j1])
        d = dist_fn(X, Y)
        for c, hw in HW.items():
            m = d < hw + CLR + extra
            for L in layers:
                a = self.own[c][L, j0:j1, i0:i1]
                if net < 0:
                    a[m] = -2
                else:
                    a[m & (a == -1)] = net
                    a[m & (a >= 0) & (a != net)] = -2

    def _edges(self):
        X, Y = np.meshgrid(self.xs, self.ys)
        d = np.minimum.reduce([X - self.x0, self.x0 + D.BOARD['w'] - X, Y - self.y0, self.y0 + D.BOARD['h'] - Y])
        for c, hw in HW.items():
            self.own[c][:, d < EDGE + hw] = -2
        self.novia |= d < EDGE + VIA_R

    @staticmethod
    def _sd_rect(cx, cy, hx, hy):
        def f(X, Y):
            dx = np.abs(X - cx) - hx
            dy = np.abs(Y - cy) - hy
            out = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
            return out + np.minimum(np.maximum(dx, dy), 0)
        return f

    @staticmethod
    def _sd_seg(x1, y1, x2, y2, r):
        def f(X, Y):
            vx, vy = x2 - x1, y2 - y1
            L2 = vx * vx + vy * vy
            if L2 == 0:
                return np.hypot(X - x1, Y - y1) - r
            t = np.clip(((X - x1) * vx + (Y - y1) * vy) / L2, 0, 1)
            return np.hypot(X - (x1 + t * vx), Y - (y1 + t * vy)) - r
        return f

    def _collect_pads(self):
        for f in self.b.GetFootprints():
            for pad in f.Pads():
                pos = pad.GetPosition()
                cx, cy = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
                sz = pad.GetSize(pcbnew.F_Cu)
                sx, sy = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)
                ang = pad.GetOrientation().AsDegrees() % 180
                if abs(ang - 90) < 1:
                    sx, sy = sy, sx
                shape = pad.GetShape(pcbnew.F_Cu)
                drill = pcbnew.ToMM(pad.GetDrillSize().x)
                tht = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
                npth = pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
                layers = (0, 1) if tht else ((0,) if pad.IsOnLayer(pcbnew.F_Cu) else (1,))
                if shape == pcbnew.PAD_SHAPE_CIRCLE or (shape == pcbnew.PAD_SHAPE_OVAL and abs(sx - sy) < 1e-6):
                    fn = self._sd_seg(cx, cy, cx, cy, sx / 2)
                elif shape == pcbnew.PAD_SHAPE_OVAL:
                    r = min(sx, sy) / 2
                    if sx > sy:
                        fn = self._sd_seg(cx - sx / 2 + r, cy, cx + sx / 2 - r, cy, r)
                    else:
                        fn = self._sd_seg(cx, cy - sy / 2 + r, cx, cy + sy / 2 - r, r)
                else:
                    fn = self._sd_rect(cx, cy, sx / 2, sy / 2)
                if npth:
                    sx = sy = max(sx, drill)
                    fn = self._sd_seg(cx, cy, cx, cy, sx / 2)
                net = pad.GetNetname()
                n = self.nid(net) if net else -2
                bbox = (cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2)
                self._mark(n, layers, fn, bbox, extra=0.25 if npth else 0.0)
                # vias must keep away from every drill and from SMD pads
                hole_r = (drill / 2) if tht else 0
                j0, j1, i0, i1 = self.window(bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2)
                X, Y = np.meshgrid(self.xs[i0:i1], self.ys[j0:j1])
                if tht:
                    dv = np.hypot(X - cx, Y - cy) - hole_r
                    self.novia[j0:j1, i0:i1] |= dv < VIA_DRILL / 2 + HOLE_CLR
                dpad = fn(X, Y)
                self.novia[j0:j1, i0:i1] |= dpad < VIA_R + 0.05
                self.pads.append(dict(ref=f.GetReference(), num=pad.GetNumber(), net=net, n=n,
                                      cx=cx, cy=cy, bbox=bbox, fn=fn, layers=layers))

    # ------------------------------------------------------------------ routing
    def add_track(self, n, L, x1, y1, x2, y2, hw):
        self.tracks.append((n, L, x1, y1, x2, y2, hw))
        self._mark(n, (L,), self._sd_seg(x1, y1, x2, y2, hw),
                   (min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw))

    def add_via(self, n, x, y):
        self.vias.append((n, x, y))
        self._mark(n, (0, 1), self._sd_seg(x, y, x, y, VIA_R), (x - VIA_R, y - VIA_R, x + VIA_R, y + VIA_R))
        j0, j1, i0, i1 = self.window(x - 1.5, y - 1.5, x + 1.5, y + 1.5)
        X, Y = np.meshgrid(self.xs[i0:i1], self.ys[j0:j1])
        self.novia[j0:j1, i0:i1] |= np.hypot(X - x, Y - y) < VIA_DRILL + HOLE_CLR

    def pad_cells(self, pad, free):
        x0, y0, x1, y1 = pad['bbox']
        j0, j1, i0, i1 = self.window(x0, y0, x1, y1)
        X, Y = np.meshgrid(self.xs[i0:i1], self.ys[j0:j1])
        inside = pad['fn'](X, Y) <= -0.02
        out = []
        for L in pad['layers']:
            ok = inside & free[L, j0:j1, i0:i1]
            jj, ii = np.nonzero(ok)
            out += [(L, j0 + a, i0 + b) for a, b in zip(jj, ii)]
        if not out:   # fall back to the cell nearest the pad centre
            i = int(round((pad['cx'] - self.x0) / G))
            j = int(round((pad['cy'] - self.y0) / G))
            out = [(L, j, i) for L in pad['layers'] if free[L, j, i]]
        return out

    def astar(self, n, sources, target_pad, free, freevia):
        W, H = self.W, self.H
        tx0, ty0, tx1, ty1 = target_pad['bbox']
        gi0, gi1 = (tx0 - self.x0) / G, (tx1 - self.x0) / G
        gj0, gj1 = (ty0 - self.y0) / G, (ty1 - self.y0) / G
        goal = set(self.pad_cells(target_pad, free))
        if not goal:
            return None
        freeF = free[0].ravel().tolist()
        freeB = free[1].ravel().tolist()
        fr = (freeF, freeB)
        fv = (freevia & ~self.novia).ravel().tolist()

        def h(j, i):
            dx = max(gi0 - i, 0, i - gi1)
            dy = max(gj0 - j, 0, j - gj1)
            a, b = (dx, dy) if dx > dy else (dy, dx)
            return int(ORTH * (a - b) + DIAG * b)

        best = {}
        heap = []
        for (L, j, i) in sources:
            for d in range(8):
                s = (L, j, i, d)
                best[s] = 0
                heapq.heappush(heap, (h(j, i), 0, s, None))
        parent = {}
        while heap:
            f, g, s, par = heapq.heappop(heap)
            if best.get(s, 1 << 60) < g:
                continue
            if s in parent:
                continue
            parent[s] = par
            L, j, i, d = s
            if (L, j, i) in goal:
                path = []
                while s is not None:
                    path.append(s)
                    s = parent[s]
                return path[::-1]
            mul = LAYER_MUL[L]
            frL = fr[L]
            for nd, (dx, dy) in enumerate(DIRS):
                turn = min((nd - d) % 8, (d - nd) % 8)
                if turn > 2:
                    continue
                ni, nj = i + dx, j + dy
                if ni < 0 or nj < 0 or ni >= W or nj >= H:
                    continue
                if not frL[nj * W + ni]:
                    continue
                if dx and dy and not (frL[j * W + ni] or frL[nj * W + i]):
                    continue
                ng = g + int((DIAG if dx and dy else ORTH) * mul) + TURN[turn]
                ns = (L, nj, ni, nd)
                if ng < best.get(ns, 1 << 60):
                    best[ns] = ng
                    heapq.heappush(heap, (ng + h(nj, ni), ng, ns, s))
            # via
            k = j * W + i
            if fv[k] and fr[1 - L][k]:
                ns = (1 - L, j, i, d)
                ng = g + VIA_COST
                if ng < best.get(ns, 1 << 60):
                    best[ns] = ng
                    heapq.heappush(heap, (ng + h(j, i), ng, ns, s))
        return None

    def commit(self, n, path, hw):
        """Turn a cell path into merged segments + vias; return cells for the tree."""
        cells = []
        def xy(j, i):
            return float(self.x0 + i * G), float(self.y0 + j * G)
        run = [path[0]]
        for s in path[1:]:
            if s[0] != run[-1][0]:            # layer change -> via
                self._flush(n, run, hw, xy)
                x, y = xy(s[1], s[2])
                self.add_via(n, x, y)
                run = [s]
            else:
                run.append(s)
        self._flush(n, run, hw, xy)
        for (L, j, i, d) in path:
            cells.append((L, j, i))
        return cells

    def _flush(self, n, run, hw, xy):
        if len(run) < 2:
            return
        L = run[0][0]
        pts = [(s[1], s[2]) for s in run]
        seg_start = pts[0]
        prev_dir = None
        for a, b in zip(pts, pts[1:]):
            dirn = (b[0] - a[0], b[1] - a[1])
            if prev_dir is not None and dirn != prev_dir:
                x1, y1 = xy(*seg_start)
                x2, y2 = xy(*a)
                self.add_track(n, L, x1, y1, x2, y2, hw)
                seg_start = a
            prev_dir = dirn
        x1, y1 = xy(*seg_start)
        x2, y2 = xy(*pts[-1])
        self.add_track(n, L, x1, y1, x2, y2, hw)

    def route_net(self, name):
        n = self.netid[name]
        c = cls(name)
        hw = HW[c]
        free = (self.own[c] == -1) | (self.own[c] == n)
        freevia_all = (self.own['pow'] == -1) | (self.own['pow'] == n)
        freevia = freevia_all[0] & freevia_all[1]
        pads = [p for p in self.pads if p['n'] == n]
        # group pads on the same footprint+location (e.g. duplicated pad numbers)
        start = min(pads, key=lambda p: (p['cx'], p['cy']))
        tree = set(self.pad_cells(start, free))
        done = [start]
        todo = [p for p in pads if p is not start]
        failed = []
        while todo:
            # nearest remaining pad to the tree (by centre distance to connected pads)
            todo.sort(key=lambda p: min(math.hypot(p['cx'] - q['cx'], p['cy'] - q['cy']) for q in done))
            p = todo.pop(0)
            # already touching the tree (pad shares cells)
            pc = set(self.pad_cells(p, free))
            if pc & tree:
                done.append(p)
                tree |= pc
                continue
            path = self.astar(n, list(tree), p, free, freevia)
            if path is None:
                failed.append(p)
                continue
            cells = self.commit(n, path, hw)
            free = (self.own[c] == -1) | (self.own[c] == n)
            freevia_all = (self.own['pow'] == -1) | (self.own['pow'] == n)
            freevia = freevia_all[0] & freevia_all[1]
            tree |= set(cells) | pc
            done.append(p)
        return failed

    # ------------------------------------------------------------------ output
    def emit(self):
        b = self.b
        nets = b.GetNetsByName()
        for (n, L, x1, y1, x2, y2, hw) in self.tracks:
            if (x1, y1) == (x2, y2):
                continue
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
            t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
            t.SetWidth(pcbnew.FromMM(2 * hw))
            t.SetLayer(pcbnew.F_Cu if L == 0 else pcbnew.B_Cu)
            t.SetNet(nets[self.netname[n]])
            b.Add(t)
        for (n, x, y) in self.vias:
            v = pcbnew.PCB_VIA(b)
            v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
            v.SetWidth(pcbnew.FromMM(2 * VIA_R))
            v.SetDrill(pcbnew.FromMM(VIA_DRILL))
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            v.SetNet(nets[self.netname[n]])
            b.Add(v)


def net_order(r):
    names = [n for n in r.netname if n and n != 'GND']

    def hpwl(name):
        ps = [p for p in r.pads if p['net'] == name]
        xs = [p['cx'] for p in ps]
        ys = [p['cy'] for p in ps]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))
    first = [n for n in ('/VIN', '+5V') if n in names]
    rest = sorted([n for n in names if n not in first], key=hpwl)
    return first + rest + ['GND']


def route_board(board, order=None):
    r = Router(board)
    order = order or net_order(r)
    report = {}
    for name in order:
        npads = len([p for p in r.pads if p['net'] == name])
        if npads < 2:
            continue
        failed = r.route_net(name)
        if failed:
            report[name] = ['%s.%s' % (p['ref'], p['num']) for p in failed]
            print('  FAILED %-12s %s' % (name, report[name]))
    r.emit()
    print('routed: %d segments, %d vias, %d nets with failures' % (len(r.tracks), len(r.vias), len(report)))
    return report
