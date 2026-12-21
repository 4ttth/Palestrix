"""Draws the four placeholder images the works.ssecka.tech demo uses instead of picsum photos.
Run: python scripts/demo-art.py  (writes lib/demo/assets/*.svg). Theme colours from components/theme/tokens.css (dark)."""
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'lib/demo/assets'
BG, S1, S2, BORDER, FG, MUTED, ACCENT, RUN, PROV, AMBER, DANGER = '#0d0d10', '#141419', '#1b1b22', '#26262e', '#ebebf0', '#9c9ca8', '#6f97ee', '#57c795', '#7cb8e8', '#dfaf54', '#e2607b'
MONO = "ui-monospace, 'Cascadia Mono', 'SFMono-Regular', Menlo, monospace"
r = random.Random(7)


def svg(w, h, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="{BG}"/>{body}</svg>'


def racks():
    w, h, out = 1200, 1600, []
    for i, x in enumerate((70, 440, 810)):
        out.append(f'<rect x="{x}" y="80" width="320" height="1460" rx="10" fill="{S1}" stroke="{BORDER}" stroke-width="3"/>')
        y = 120
        while y < 1480:
            u = r.choice((1, 1, 2, 2, 4))
            hh = u * 36 - 6
            out.append(f'<rect x="{x + 20}" y="{y}" width="280" height="{hh}" rx="4" fill="{S2}" stroke="{BORDER}"/>')
            for k in range(r.randint(2, 6)):
                col = r.choice((RUN, RUN, RUN, PROV, AMBER, MUTED))
                out.append(f'<circle cx="{x + 40 + k * 14}" cy="{y + 14}" r="3.5" fill="{col}"/>')
            for k in range(u * 2):
                out.append(f'<rect x="{x + 170}" y="{y + 8 + k * 16}" width="{r.randint(60, 110)}" height="4" rx="2" fill="{BORDER}"/>')
            y += hh + 8
    return svg(w, h, ''.join(out))


TRACE = [l.replace('/', chr(92)) for l in ['proc  4412 spawn  powershell.exe -enc JABzAD0A...', 'file  write  C:/Users/Public/upd.ps1', 'net   dns    q=cdn-upd.example.invalid', 'net   tcp    10.24.7.31:49812 -> 203.0.113.9:443',
         'reg   set    HKCU/.../Run/updater', 'mem   rwx    region 0x7ff6a1c0 (inject?)', 'proc  4520 spawn  rundll32.exe tmp.dll,Start', 'file  delete C:/Temp/stage1.bin', 'static entropy 7.91 (packed)', 'yara  match  Generic_Downloader']]


def tracewall():
    w, h, out = 800, 600, []
    y = 28
    while y < h:
        line = r.choice(TRACE)
        col = r.choice((MUTED, MUTED, MUTED, FG, PROV, AMBER, DANGER))
        out.append(f'<text x="24" y="{y}" font-family="{MONO}" font-size="15" fill="{col}">{r.randint(10, 59):02d}.{r.randint(100, 999)}  {line}</text>')
        y += 22
    return svg(w, h, ''.join(out))


def terminal():
    w, h = 1200, 900
    lines = [('$ ', 'ssh student@10.24.7.31 -p 2211', FG), ('', 'Welcome to log-triage lab (expires in 87 min)', MUTED), ('$ ', 'grep -c "Failed password" /var/log/auth.log', FG), ('', '412', AMBER),
             ('$ ', "awk '/Failed/ {print $11}' auth.log | sort | uniq -c | sort -rn | head -3", FG), ('', '    388 203.0.113.9', FG), ('', '     17 198.51.100.4', FG), ('', '      7 10.24.7.12', FG),
             ('$ ', 'palestrix check', FG), ('', '[ok] brute-force source identified        40%', RUN), ('[', ' ] firewall rule in place                 30%', MUTED), ('$ ', '_', ACCENT)]
    body = [f'<rect x="90" y="90" width="1020" height="720" rx="18" fill="{S1}" stroke="{BORDER}" stroke-width="3"/>',
            f'<rect x="90" y="90" width="1020" height="54" rx="18" fill="{S2}"/><rect x="90" y="126" width="1020" height="18" fill="{S2}"/>']
    for k, c in enumerate((DANGER, AMBER, RUN)):
        body.append(f'<circle cx="{126 + k * 26}" cy="117" r="7" fill="{c}"/>')
    body.append(f'<text x="600" y="123" text-anchor="middle" font-family="{MONO}" font-size="18" fill="{MUTED}">lab · log-triage</text>')
    for i, (p, t, c) in enumerate(lines):
        t = t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        body.append(f'<text x="130" y="{200 + i * 46}" font-family="{MONO}" font-size="22" fill="{c}"><tspan fill="{ACCENT}">{p}</tspan>{t}</text>')
    return svg(w, h, ''.join(body))


def arena():
    w, h, out = 1920, 800, []
    for row in range(4):
        y = 140 + row * 150
        n = 9 + row
        sw = (w - 120) / n
        for k in range(n):
            x = 60 + k * sw
            out.append(f'<rect x="{x + 10:.0f}" y="{y}" width="{sw - 20:.0f}" height="{100 - row * 6}" rx="6" fill="{S1}" stroke="{BORDER}" stroke-width="2"/>')
            for j in range(3):
                col = r.choice((ACCENT, RUN, MUTED, MUTED, AMBER))
                out.append(f'<rect x="{x + 24:.0f}" y="{y + 16 + j * 22}" width="{r.uniform(0.3, 0.8) * (sw - 50):.0f}" height="6" rx="3" fill="{col}" opacity="0.8"/>')
    return svg(w, h, ''.join(out))


for name, fn in (('palestrix-server-racks', racks), ('palestrix-sandbox-tracewall', tracewall), ('palestrix-academy-terminal', terminal), ('palestrix-ctf-arena-dark', arena)):
    (OUT / f'{name}.svg').write_text(fn(), encoding='utf-8')
    jpg = OUT / f'{name}.jpg'
    if jpg.exists():
        jpg.unlink()
print('ok')
