"""Write output/bom.csv and output/bom_jlcpcb.csv from design.py (same formats as the 2-relay board)."""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import design as D  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'output')

SOCKET = ('Socket_1x13_P2.54mm_H15mm', 'ESP socket rows (U1 pins 1-13 and 14-26): 1x13 female header, 2.54mm, '
          '15mm body height, soldered into the U1 footprint. Module sits ~17.5mm above the PCB, clearing the '
          'downward-facing RJ45.')
NOTE = {
    'Q1': '2N3906 PNP, TO-92 E-B-C. No verified LCSC number; any 2N3906/S8550-class TO-92 PNP (EBC pinout) works.',
    'U2': 'PCF8574P / PCF8574N, DIP-16 (socket recommended). No verified LCSC number. '
          'PCF8574AP also works with PCF_ADDR 0x38 in firmware.',
}


def natkey(ref):
    m = re.match(r'([A-Z]+)(\d+)', ref)
    return (m.group(1), int(m.group(2)))


def main():
    os.makedirs(OUT, exist_ok=True)
    groups = {}
    for p in D.parts:
        if p['sym'] == D.SYM['HOLE'] or p['ref'] == 'U1':
            continue          # mounting holes; WT32-ETH01 module is user-supplied
        key = (p['value'], p['fp'], p['lcsc'])
        groups.setdefault(key, []).append(p)
    rows = []
    for (value, fp, lcsc), ps in groups.items():
        refs = sorted((p['ref'] for p in ps), key=natkey)
        desc = ps[0]['desc'] or NOTE.get(refs[0], '')
        # one row per LED value would be noisy: merge LEDs into one line
        rows.append([','.join(refs), value, fp, lcsc, len(refs), desc])
    rows.append(['XU1,XU2', SOCKET[0], '', '', 2, SOCKET[1]])
    rows.sort(key=lambda r: natkey(r[0].split(',')[0]))
    with open(os.path.join(OUT, 'bom.csv'), 'w', newline='') as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(['Reference', 'Value', 'Footprint', 'LCSC', 'Qty', 'Description'])
        w.writerows(rows)
    with open(os.path.join(OUT, 'bom_jlcpcb.csv'), 'w', newline='') as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #'])
        for r in rows:
            w.writerow([r[1], r[0], r[2], r[3]])
    print('BOM: %d lines, %d parts' % (len(rows), sum(r[4] for r in rows)))


if __name__ == '__main__':
    main()
