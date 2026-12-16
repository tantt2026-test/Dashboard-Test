"""Vẽ báo cáo (items của report_doc.convert — cùng dữ liệu app Mac/APK dùng) ra ảnh PNG bằng Chrome headless."""
import html
import io
import json
import os
import re
import shutil
import subprocess
import tempfile

CHROME = os.environ.get('KPI_CHROME') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
CHROME_ARGS = os.environ.get('KPI_CHROME_ARGS', '').split()  # máy chạy Debian trên điện thoại cần thêm cờ
PAGE_H = 2400     # px CSS / ảnh, dài hơn → tách ảnh
MAX_PAGES = 3
MAX_ROWS = 40     # bảng dài hơn (chi tiết đơn hàng…) chỉ hiện đầu bảng + dòng tổng
HEAD_ROWS = 15
SS = 'SS TRƯƠNG THANH TÂN'  # mau.set_ss ghi lại theo tên trong báo cáo
_HINH = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]')  # biểu tượng ở đầu tiêu đề
SCALE = 2
RONG = 2560       # ảnh 2K: bề ngang tối thiểu (px)
NANG = 680_000    # byte. Zalo bóp nhỏ + làm nhoè ảnh nặng (1,5MB bị mờ; 690KB còn nguyên nét), không phụ thuộc số px

CSS = """
*{box-sizing:border-box}html,body{margin:0;background:#fff}
#w{display:inline-block;min-width:900px;padding:20px;font-family:-apple-system,'Helvetica Neue',Arial,sans-serif;color:#1a202c;font-size:17px}
.b{padding:6px 0}.hd{background:linear-gradient(90deg,#0b2a5b,#1b4e9b);color:#fff;border-radius:8px;text-align:center;padding:12px;font-size:15px;width:0;min-width:100%}.hd b{display:block;font-size:22px;margin-top:3px}
.ti{text-align:center;color:#0b4ea2;font-weight:800;font-size:23px;margin-top:12px;width:0;min-width:100%}.su{text-align:center;color:#4a5568;font-size:14px;margin-top:4px;width:0;min-width:100%}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #bcd3e6;padding:7px 10px;white-space:nowrap;font-size:17px;text-align:center}
th{background:#1a365d;color:#fff}tr.z td{background:#f0f7fd}tr.tg td{background:#1a365d;color:#fff;font-weight:700}
.pb{position:relative;height:14px;min-width:150px;border-radius:7px;overflow:hidden}.pb i{position:absolute;left:0;top:0;bottom:0;border-radius:7px}.pb u{position:absolute;top:0;bottom:0;width:3px}
td.l{white-space:normal;min-width:260px;max-width:460px}
.cards{display:flex;gap:10px}.cards.n{display:grid;grid-template-columns:repeat(4,1fr)}.card{flex:1;border:1px solid #bcd3e6;border-radius:10px;padding:10px;text-align:center;white-space:nowrap}
.card b{display:block;font-size:23px;margin-top:4px}.box{border:1px solid #cbd5e0;border-radius:10px;padding:10px 16px;background:#f7fafc}
.t{max-width:1500px;line-height:1.45}.note{color:#718096;font-size:14px;padding-top:4px}
"""
_COLOR = re.compile(r'^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+|rgba?\([\d.,% ]+\))$')


def _c(v):
    return v if isinstance(v, str) and _COLOR.match(v) else None


def _al(v):
    return {'c': 'center', 'r': 'right', 'l': 'left'}.get(v)


def _esc(s):
    return html.escape(str('' if s is None else s)).replace('\n', '<br>')


def _runs(rs):
    out = []
    for r in rs or []:
        st = ('font-weight:700;' if r.get('b') else '') + (f"color:{_c(r.get('c'))};" if _c(r.get('c')) else '')
        out.append(f'<span style="{st}">{_esc(r.get("x"))}</span>')
    return ''.join(out)


def _sang(v):
    m = re.fullmatch(r'#([0-9a-fA-F]{6})', v)
    return bool(m) and sum(int(m[1][i:i + 2], 16) * k for i, k in ((0, .3), (2, .59), (4, .11))) > 150


def _thanh(b):
    """Thanh tiến độ trong ô (cột TIẾN ĐỘ): phần đạt + vạch mốc timegone, như app."""
    m = f'<u style="left:{float(b["m"])}%;background:{_c(b.get("mc")) or "#1a365d"}"></u>' if b.get('m') is not None else ''
    return (f'<div class="pb" style="background:{_c(b.get("t")) or "#e2e8f0"}">'
            f'<i style="width:{float(b.get("p") or 0)}%;background:{_c(b.get("c")) or "#034ea2"}"></i>{m}</div>')


def _cell(c, tag):
    c = c or {}
    st = ''
    if _c(c.get('bg')):
        st += f"background:{_c(c['bg'])};"
    if tag == 'th' and _c(c.get('bg')) and not c.get('fg') and _sang(c['bg']):
        st += 'color:#1a202c;'
    if _c(c.get('fg')):
        st += f"color:{_c(c['fg'])};"
    if c.get('b') or tag == 'th':
        st += 'font-weight:700;'
    if _al(c.get('al')):
        st += f"text-align:{_al(c['al'])};"
    sp = ''.join(f' {a}="{int(c[k])}"' for k, a in (('rs', 'rowspan'), ('cs', 'colspan')) if c.get(k))
    x = str('' if c.get('x') is None else c.get('x'))
    if not x and c.get('bar'):
        x_html = _thanh(c['bar'])
    elif not x and c.get('r'):
        x_html = _runs(c['r'])
    else:
        x_html = _esc(x)
    cls = ' class="l"' if len(x) > 45 else ''
    return f'<{tag}{sp}{cls} style="{st}">{x_html}</{tag}>'


def _is_total(row):
    return any(str((c or {}).get('x') or '').strip().lower().startswith(('tổng', 'total')) for c in row[:3])


def _table(it):
    body, note = it.get('b') or [], ''
    if len(body) > MAX_ROWS and not it.get('du') and not any((c or {}).get('rs') for r in body for c in r):
        tail = [r for r in body[HEAD_ROWS:] if _is_total(r)][-3:]
        note = f'<div class="note">Hiện {HEAD_ROWS} dòng đầu / {len(body) - len(tail)} dòng. Xem đủ trong app KPI Dashboard.</div>'
        body = body[:HEAD_ROWS] + tail
    h = ''.join('<tr>' + ''.join(_cell(c, 'th') for c in r) + '</tr>' for r in it.get('h') or [])
    b = ''
    for i, r in enumerate(body):  # màu nền chung như app: sọc xanh nhạt, dòng Tổng nền đậm (ô có màu riêng giữ màu riêng)
        tong = _is_total(r) and not any((c or {}).get('bg') or (c or {}).get('fg') for c in r)
        b += f'<tr class="{"tg" if tong else ("z" if i % 2 == 0 else "")}">' + ''.join(_cell(c, 'td') for c in r) + '</tr>'
    return f'<table>{h}{b}</table>{note}'


def block(it):
    t = it.get('t')
    if t in ('h', 'p'):
        if re.search(r'cuộn để xem|^🔎 Lọc|^👁️? ?Chọn nội dung', ''.join(str(x.get('x') or '') for x in it.get('r') or [])):
            return ''  # hướng dẫn thao tác trong app, ảnh không dùng
        size = {1: 26, 2: 24, 3: 22}.get(it.get('lv'), 19) if t == 'h' else (14 if it.get('cap') else 17)
        al = _al(it.get('al')) or 'left'
        body = ('• ' if it.get('li') else '') + _runs(it.get('r'))
        return f'<div{" data-h" if t == "h" else ""} class="t" style="font-size:{size}px;text-align:{al};{"max-width:none;" if t == "h" or al == "center" else ""}{"font-weight:700" if t == "h" else ""}">{body}</div>'
    if t == 'cards':
        return f'<div class="cards{" n" if len(it.get("it") or []) > 5 else ""}">' + ''.join(
            f'<div class="card" style="background:{_c(c.get("bg")) or "#ebf8ff"};color:{_c(c.get("c")) or "#034ea2"}">'
            f'{_esc(c.get("l"))}<b>{_esc(c.get("v"))}</b>{"<br>".join(_esc(x) for x in c.get("s") or [])}</div>' for c in it.get('it') or []) + '</div>'
    if t == 'tbl':
        return _table(it) if it.get('b') else ''
    if t in ('box', 'exp'):
        ch = [block(c) for c in it.get('ch') or []]
        head = f'<b>{_esc(it.get("title"))}</b>' if it.get('title') else ''
        return f'<div class="box">{head}{"".join(ch)}</div>' if any(ch) else ''
    if t == 'html':  # khối AI tự vẽ, may._sach đã gỡ script / link
        return str(it.get('x') or '')
    if t == 'msg':
        return f'<div class="box">{_esc(it.get("x"))}</div>'
    return ''  # bộ lọc, biểu đồ, ô tìm kiếm: chỉ có trong app


MEASURE = ("<script>var w=document.getElementById('w');document.title=JSON.stringify({w:Math.ceil(w.getBoundingClientRect().width),"
           "h:[].map.call(document.querySelectorAll('#w>.b'),function(e){return Math.ceil(e.getBoundingClientRect().height)})})</script>")

CSP = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">"""  # trang có khối AI tự vẽ: không tải gì từ ngoài


def _doc(blocks):
    return (f'<!doctype html><meta charset="utf-8">{CSP}<style>{CSS}</style><div id="w">'
            + ''.join(f'<div class="b">{b}</div>' for b in blocks) + '</div>'
            + MEASURE)


def _chrome(tmp, *args):
    cmd = [CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--hide-scrollbars',
           '--disable-extensions', '--disable-background-networking', f'--user-data-dir={tmp}/prof', *CHROME_ARGS, *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=90)


def _measure(tmp, f):
    m = re.search(r'<title>(.*?)</title>', _chrome(tmp, '--window-size=4000,2000', '--dump-dom', 'file://' + f).stdout, re.S)
    if not m:
        raise RuntimeError('Chrome không đo được trang báo cáo')
    return json.loads(html.unescape(m.group(1)))


def goc(png):
    """Đường dẫn ảnh gốc chưa giảm màu, để gửi HD dạng file."""
    return png[:-4] + '.goc.png'


def nhe(png):
    """Giảm dung lượng (gom về ≤256 màu), giữ nguyên số px, để Zalo không bóp mờ ảnh."""
    try:
        from PIL import Image
    except ImportError:
        return  # thiếu Pillow: vẫn gửi ảnh gốc
    im = Image.open(png).convert('RGB')
    for mau, co in ((256, 1), (128, 1), (64, 1), (40, 1), (28, 1), (64, .85), (64, .7), (64, .55)):
        a = im if co == 1 else im.resize((int(im.width * co), int(im.height * co)), Image.LANCZOS)
        b = io.BytesIO()
        a.quantize(mau, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(b, 'PNG', optimize=True)
        if b.tell() <= NANG:
            break
    with open(png, 'wb') as f:
        f.write(b.getvalue())


def shoot(docs, out_dir):
    """Chụp từng trang HTML (có #w, .b và MEASURE) vừa khít nội dung → [đường dẫn PNG]."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, 'a.html')
        for i, doc in enumerate(docs):
            with open(f, 'w', encoding='utf-8') as h:
                h.write(doc)
            d = _measure(tmp, f)
            png = os.path.join(out_dir, f'{i + 1}.png')
            w = max(d['w'], 500)
            _chrome(tmp, f'--window-size={w},{sum(d["h"]) + 40}', f'--force-device-scale-factor={max(SCALE, RONG / w):.4f}',
                    f'--screenshot={png}', 'file://' + f)
            if not os.path.exists(png):
                raise RuntimeError('Chrome không chụp được ảnh báo cáo')
            shutil.copy(png, goc(png))
            nhe(png)
            out.append(png)
    return out


def render(title, sub, items, out_dir, most=MAX_PAGES):
    """→ [đường dẫn PNG]"""
    blocks = [f'<div class="hd">SƯ ĐOÀN HCM4 - TRUNG ĐOÀN 10<b>TRACKING KPI ĐDKD - TEAM {_esc(SS)}</b></div><div class="ti">{_esc(re.sub(_HINH, "", title).strip())}</div><div class="su">{_esc(sub)}</div>'] + [b for b in map(block, items) if b]
    with tempfile.TemporaryDirectory() as tmp:
        f = os.path.join(tmp, 'a.html')
        with open(f, 'w', encoding='utf-8') as h:
            h.write(_doc(blocks))
        dim = _measure(tmp, f)
    pages, cur, h = [], [], 0
    for b, bh in zip(blocks, dim['h']):
        if cur and h + bh > PAGE_H:
            keep = []  # tiêu đề nằm cuối trang → đưa sang trang sau cùng bảng của nó
            while len(cur) > 1 and 'data-h' in cur[-1][:20]:
                keep.insert(0, cur.pop())
            pages.append(cur)
            cur, h = keep, 50 * len(keep)
        cur.append(b)
        h += bh
    pages.append(cur)
    if len(pages) > most:
        pages = pages[:most]
        pages[-1].append('<div class="note">Báo cáo còn tiếp, xem đủ trong app KPI Dashboard.</div>')
    return shoot([_doc(p) for p in pages], out_dir)
