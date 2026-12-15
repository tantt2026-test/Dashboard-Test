"""Mục tiêu ngày của 1 NV → thẻ dọc (mẫu Tân chốt 15/12/2026): 6 chỉ tiêu × (MTN, CTN ngày | THCD, CTT, %TH tháng) + HV ≥30tr rớt + Lịch Tết.

Số lấy nguyên từ bảng 'MỤC TIÊU CHIẾN ĐẤU NGÀY … CHI TIẾT THEO NV' của App.py (báo cáo 18) → giống app, không tự tính lại."""
import datetime as dt
import re

import mau
import render

CSS = mau.CSS + """
#w{min-width:0;width:1000px;padding:14px}.hd{font-size:15px;letter-spacing:.2px}.hd b{font-size:24px}
.nv{text-align:center;color:#0b4ea2;font-weight:800;font-size:28px;margin-top:12px}
.su{font-size:14px}table.m td,table.m th{font-size:19px;padding:9px 10px}table.m th{font-size:18px}
table.m td.n{font-weight:700;padding-left:10px}th.y{background:#b7791f}td.y{background:#fdf6e3;color:#975a16;font-weight:800}
table.m td.w{text-align:center;font-size:17px}.no{font-size:13px}
"""
NHOM = [('SELL OUT', '1. Sell out (tr)'), ('ASO', '2. ASO (KH)'), ('PC', '3. PC'), ('LPPC', '4. LPPC'), ('HV CHƯA PSDS', '5. HV chưa PSDS (KH)'), ('DS MBS', '6. DS MBS (tr)')]
GHI = ('MTN = mục tiêu ngày: SO, ASO, HV chưa PSDS = 80% CTN · PC = 110% TH cùng thứ tuần trước · LPPC = 5,0 · DS MBS = 75% MTN SO. '
       '%TH tháng màu so tiến độ (LPPC so 4,7).')
TUY = ('HV ≥30TR', 'LỊCH TẾT')  # App bỏ hẳn cột khi NV không có KH thuộc nhóm này
THU = ['THỨ 2', 'THỨ 3', 'THỨ 4', 'THỨ 5', 'THỨ 6', 'THỨ 7', 'CN']


def _x(c):
    return str((c or {}).get('x') or '').replace('\n', ' ').strip()


def bang(items):
    """Bảng chi tiết theo NV → ({tên nhóm: [cột đầu, số cột]}, các dòng chữ)."""
    for i, it in enumerate(items):
        if it['t'] == 'h' and 'CHI TIẾT THEO NV' in ''.join(_x(r) for r in it.get('r') or []):
            t = next((y for y in items[i + 1:] if y['t'] == 'tbl'), None)
            if t and len(t.get('h') or []) == 2:
                nhom, k = {}, 0
                for c in t['h'][0]:
                    n = c.get('cs') or 1
                    nhom[_x(c).upper()] = [k, n]
                    k += n
                return nhom, [[_x(c) for c in r] for r in t['b']]
    raise RuntimeError('App.py không còn bảng Mục tiêu ngày chi tiết theo NV')


def _nhom(nhom, ten):
    k = next((v for n, v in nhom.items() if n.startswith(ten)), None)
    if not k and ten in TUY:
        return 0, 0
    if not k:
        raise RuntimeError(f'Bảng Mục tiêu ngày thiếu nhóm {ten}')
    return k


def the_nv(c, items, nv):
    """c: mau.Ctx của ngày báo cáo. → HTML 1 trang."""
    nhom, rows = bang(items)
    r = next((x for x in rows if x[1] == nv), None)
    if not r:
        raise mau.KhongCoSo(f'Chưa có Mục tiêu ngày của {nv}.')
    ns = c.data.eng._apps[c.data.root].ns
    co = c.plan.get('data_max_date') or c.day
    hqua = min(c.d, dt.date.fromisoformat(co))  # THCD của App tính tới hết ngày có đơn mới nhất (hôm nay chưa có đơn → hết hôm qua)
    tong = ns['_working_days_in_month'](c.d.year, c.d.month)
    xong = ns['_working_days_in_month'](c.d.year, c.d.month, as_of=hqua) if hqua.month == c.d.month else 0
    tg = xong / tong * 100 if tong else 0
    than = ''
    for j, (ten, nhan) in enumerate(NHOM):
        k, _ = _nhom(nhom, ten)
        mtn, ctn, th, p = r[k:k + 4]
        a, _, b = th.partition('/')
        than += (f'<tr class="{"e" if j % 2 else ""}"><td class="n l">{render._esc(nhan)}</td><td class="y">{render._esc(mtn)}</td><td>{render._esc(ctn)}</td>'
                 f'<td class="r">{render._esc(a)}</td><td class="r">{render._esc(b)}</td>' + mau.tp(mau.pct(p), 100 if ten == 'LPPC' else tg, txt=p or '–') + '</tr>')
    k, n = _nhom(nhom, 'HV ≥30TR')
    con, psds = (r[k:k + n] + ['–', '–'])[:2]
    than += (f'<tr><td class="n l">7. HV ≥30tr rớt T{(c.d.month - 2) % 12 + 1}</td><td class="w" colspan="5">Còn HV T{c.d.month} / Tổng rớt: <b>{render._esc(con or "–")}</b>'
             f' · Đã PSDS T{c.d.month}: <b>{render._esc(psds or "–")}</b></td></tr>')
    k, n = _nhom(nhom, 'LỊCH TẾT')
    giao, mt, pb = (r[k:k + n] + ['–'] * 3)[:3]
    luc = 'Hôm nay' if c.d == c.today else f'Ngày {c.d:%d/%m}'
    hn = (f'<b>Không có KH giao {luc.lower()}</b>' if mau.num(giao) == 0 else f'KH giao <b>{render._esc(giao)}</b> · MT DS <b>{render._esc(mt)} tr</b>')
    if not n:
        hn, pb = '<b>Không có KH trong danh sách tặng lịch</b>', ''
    than += f'<tr class="e"><td class="n l">8. Lịch Tết</td><td class="w" colspan="5">{f"{luc}: {hn} · Có ĐH / Phân bổ: <b>{render._esc(pb or '–')}</b>" if n else hn}</td></tr>'
    dau = (f'<tr><th rowspan="2">Chỉ tiêu</th><th colspan="2">NGÀY {c.d:%d/%m}</th><th colspan="3">THÁNG</th></tr>'
           '<tr><th class="y">MTN</th><th>CTN</th><th>THCD</th><th>CTT</th><th>%TH</th></tr>')
    sy = re.match(r'(\d\d:\d\d) (\d\d/\d\d)', c.sync)
    sub = (f'Data sync {sy[2]} {sy[1]} · ' if sy else '') + f'Tháng lũy kế đến hết {hqua:%d/%m} · Tiến độ {mau.vp(tg)} ({xong}/{tong})'
    ss = c.ss.upper() or 'SS'
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="w"><div class="b">'
            f'<div class="hd">SƯ ĐOÀN HCM4 · TEAM {render._esc(ss)}<b>MỤC TIÊU NGÀY {c.d:%d/%m} ({THU[c.d.weekday()]})</b></div>'
            f'<div class="nv">👤 {render._esc(nv.upper())}</div><div class="su">{render._esc(sub)}</div>'
            + (f'<div class="wa">⚠️ {render._esc(c.warn)}</div>' if c.warn else '')
            + f'<table class="m">{dau}{than}</table><div class="no">{render._esc(GHI)}</div></div></div>' + render.MEASURE)
