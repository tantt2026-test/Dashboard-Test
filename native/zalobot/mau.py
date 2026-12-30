"""4 báo cáo theo mẫu ảnh Tân chốt 14/12/2026: Turnover · ASO Focus Xanh & Vàng · ĐH Combo · DS Hội viên theo tuyến.

Số lấy từ chính bảng báo cáo của App.py (KPI 1, 5, 6, 10, 13) → giống app. Riêng cột 'TH hôm nay' và 'Viếng thăm' của
DS Hội viên đọc thẳng DanhSachChiTietDonHang / DanhSachLichViengTham (app không có sẵn bảng này)."""
import datetime as dt
import json
import os
import re

import render
import xep

KINDS = {'TO': 'Turnover', 'ASO': 'ASO Focus Trận Xanh & Trận Vàng', 'COMBO': 'ĐH Combo', 'HV': 'DS Hội Viên', 'CAP': 'Cap trần HV', 'PLAN': 'Plan HV', 'THN': 'THN Kế hoạch chốt'}
THU = {0: {'2', '25'}, 1: {'3', '36'}, 2: {'4', '47'}, 3: {'5', '25'}, 4: {'6', '36'}, 5: {'7', '47'}}  # như App.py compute_hv_day_metrics
HV_ROWS = 34  # dòng KH tối đa mỗi ảnh
NAVY, BLUE, GREEN, GOLD = '#1b365d', '#2a6cb0', '#2c875a', '#b7791f'

CSS = """
*{box-sizing:border-box}html,body{margin:0;background:#fff}
#w{display:inline-block;min-width:1180px;padding:14px;font-family:Inter,-apple-system,'Noto Sans',Roboto,'Helvetica Neue',Arial,sans-serif;color:#111}
.hd{background:linear-gradient(90deg,#0b2a5b,#1b4e9b);color:#fff;border-radius:8px;text-align:center;padding:12px;font-size:15px}
.hd b{display:block;font-size:21px;margin-top:3px}.ti{text-align:center;color:#0b4ea2;font-weight:800;font-size:21px;margin-top:12px}
.su{text-align:center;color:#4a5568;font-size:13px;margin:4px 0 10px}.wa{text-align:center;color:#c53030;font-weight:700;font-size:14px;margin-bottom:8px}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #cbd5e0;padding:6px 8px;font-size:15px;white-space:nowrap;text-align:center}
th{background:#1b365d;color:#fff;font-weight:700}tr.e td{background:#edf4fb}td.n{text-align:left;font-weight:700}td.r{text-align:right}td.l{text-align:left}
td.b{font-weight:700}tr.t td{background:#1b365d!important;color:#fff!important;font-weight:700}tr.g td{background:#2a6cb0;color:#fff;font-weight:700;text-align:left;font-size:16px}
tr.y td{background:#fdf0a6}.cs{display:flex;gap:10px;margin-bottom:12px}.c{flex:1;background:#ebf8ff;border:1px solid #bee3f8;border-radius:6px;text-align:center;padding:7px;font-size:13px;color:#2d3748;white-space:nowrap}
.c b{display:block;font-size:20px;color:#0b4ea2}.no{width:0;min-width:100%;color:#4a5568;font-size:12.5px;margin-top:9px;line-height:1.45}
"""


class KhongCoSo(Exception):
    """Không dựng được báo cáo (lý do cho người dùng đọc)."""


def num(s):
    """'1.428.432.152' → 1428432152; '' / '-' → 0. Chỉ dùng cho cột số nguyên."""
    s = re.sub(r'[^\d\-]', '', str(s or ''))
    return int(s) if re.fullmatch(r'-?\d+', s) else 0


def pct(s):
    m = re.search(r'-?\d+(?:[.,]\d+)?', str(s or ''))
    return float(m[0].replace(',', '.')) if m else 0.0


def vn(n):
    return f'{n:,.0f}'.replace(',', '.')


def vp(p):
    return f'{p:.1f}'.replace('.', ',') + '%'


def mau(p, tg, top=100.0):
    """Màu % so với tiến độ thời gian: tím / xanh / vàng / đỏ."""
    if p >= top:
        return 'background:#e9d8fd;color:#553c9a'
    if p >= tg:
        return 'background:#c6f6d5;color:#22543d'
    return 'background:#fefcbf;color:#744210' if p >= tg * .8 else 'background:#fed7d7;color:#742a2a'


def td(x, cls='', st='', span=0):
    return f'<td{f" colspan={span}" if span else ""} class="{cls}" style="{st}">{render._esc(x)}</td>'


def tp(p, tg, top=100.0, txt=None):
    return td(txt or vp(p), 'b', mau(p, tg, top))


def tables(items):
    for i in items:
        if i.get('t') == 'tbl':
            yield i
        if i.get('ch'):
            yield from tables(i['ch'])


def grab(items, *need):
    """Bảng đầu tiên có đủ các cột `need` → (tên cột hàng cuối tiêu đề, các dòng chữ). App.py đổi cột → báo lỗi, không đoán."""
    for t in tables(items):
        heads = [str(c.get('x') or '').replace('\n', ' ') for r in t.get('h') or [] for c in r]
        if all(n in heads for n in need):
            return heads, [[str(c.get('x') or '') for c in r] for r in t['b']]
    raise RuntimeError(f'App.py không còn bảng có cột {need}')


def split_total(rows):
    body = [r for r in rows if r[0].strip().isdigit()]
    tot = [r for r in rows if not r[0].strip().isdigit() and re.search(r'total|tổng', r[1], re.I)]
    if not body or not tot:
        raise RuntimeError('Bảng báo cáo thiếu dòng nhân viên hoặc dòng tổng')
    return body, tot[-1]


class Ctx:
    """Thông tin chung của 1 lượt gửi."""

    def __init__(self, data, plan, day, today, warn=''):
        self.data, self.plan, self.day, self.today, self.warn = data, plan, day, today, warn
        self.d = dt.date.fromisoformat(day)
        self.rep = {r['code']: r for r in plan['reports']}
        self.sync = data.when()
        self.ss = ''
        self.cao = False  # True: nhận xét nêu 3 NV tốt nhất thay vì tệ nhất
        self.nx = ''  # lời nhận xét nhắn kèm ảnh
        self.ngay_nx = f'{self.d:%d/%m}'

    def items(self, code):
        if code not in self.rep:
            raise KhongCoSo(f"Tháng {self.plan['month']} không có báo cáo này trong app.")
        return self.data.report(self.plan, self.rep[code], self.day, None)

    def timegone(self):
        """(% tiến độ, ngày đã qua, tổng ngày) — đúng hàm App.py."""
        ns = self.data.eng._apps[self.data.root].ns
        total = ns['_working_days_in_month'](self.d.year, self.d.month)
        done = ns['_working_days_in_month'](self.d.year, self.d.month, as_of=self.d)
        return done / total * 100, done, total

    def den(self):
        """Nhãn luỹ kế: ngày đã xong → 'ĐẾN HẾT 13/12'; ngày đang chạy → theo giờ data."""
        return f'ĐẾN HẾT {self.d:%d/%m}' if self.d < self.today else f'ĐẾN {self.sync[:5]} NGÀY {self.d:%d/%m}'


def page(c, title, sub, body, note):
    ss = c.ss.upper() or render.SS
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="w"><div class="b">'
            f'<div class="hd">SƯ ĐOÀN HCM4 - TRUNG ĐOÀN 10<b>TRACKING KPI ĐDKD - TEAM {render._esc(ss)}</b></div>'
            f'<div class="ti">{render._esc(title)}</div><div class="su">{render._esc(sub)}</div>'
            + (f'<div class="wa">⚠️ {render._esc(c.warn)}</div>' if c.warn else '')
            + body + f'<div class="no">{render._esc(note)}</div></div></div>' + render.MEASURE)


def set_ss(c, tot):
    c.ss = re.sub(r'\s*total\s*$', '', tot[1], flags=re.I).strip()
    if c.ss:
        render.SS = c.ss.upper()


def color_note(tg):
    return f'Màu % so timegone {vp(tg)}: tím ≥100% · xanh ≥{vp(tg)} · vàng ≥{vp(tg * .8)} · đỏ thấp hơn.'


def nhan_xet(c, groups):
    """Lời nhắn kèm ảnh: Bottom 3 NV có THN tệ nhất → c.nx. groups: [(tên nhóm, [(khoá xếp — nhỏ = tệ, tên NV, số liệu)], ghi chú)]."""
    out = [f'🏆 Top 3 NV có THN tốt nhất (ngày {c.ngay_nx}):' if c.cao else f'📉 Bottom 3 NV có THN tệ nhất (ngày {c.ngay_nx}):']
    for name, rows, extra in groups:
        if name:
            out.append(f'▪️ {name}' + (f' – {extra}' if extra else ''))
        ba = sorted(rows, key=lambda x: x[0])
        out += [f'• {n}: {t}' for _, n, t in ba[-3:]] if c.cao else [f'{i + 1}. {n}: {t}' for i, (_, n, t) in enumerate(ba[:3])]  # luôn thấp → cao
        if extra and not name:
            out.append(f'({extra})')
    c.nx = '\n'.join(out)


def tr(n):
    """Tiền gọn theo triệu: 9021328 → '9,0tr'."""
    return f'{n / 1e6:.1f}'.replace('.', ',') + 'tr'


def so_0(rows, what):
    z = sum(1 for x in rows if x == 0)
    return f'{z}/{len(rows)} NV {what}' if z else ''


def turnover(c):
    _, rows = grab(c.items('TURNOVER'), 'Chỉ Tiêu Doanh Số', 'Thực Hiện Ngày', 'Doanh Số MTD', '% MTD', 'GAP', 'Bình quân ngày')
    body, tot = split_total(rows)
    set_ss(c, tot)
    tg, a, b = c.timegone()
    h = ('<table><tr>' + ''.join(f'<th>{x}</th>' for x in ('STT', 'Tên NVBH', 'Chỉ tiêu DS', f'TH ngày {c.d:%d/%m}', 'DS MTD', '% MTD', 'GAP', 'BQ ngày cần đạt')) + '</tr>')
    nx = []
    for r in body:
        ct = num(r[2]) / b
        k = num(r[3]) / ct * 100 if ct else 0
        nx.append(((k, num(r[3])), r[1], f'{tr(num(r[3]))} / CTN {tr(ct)} = {k:.0f}%'))
    for i, r in enumerate(body + [tot]):
        last = i == len(body)
        p = pct(r[5])
        bq = vn(float(r[7].replace('.', '', r[7].count('.') - 1) or 0)) if re.fullmatch(r'[\d.]+', r[7]) else r[7]
        h += (f'<tr class="{"t" if last else "e" if i % 2 else ""}">' + td('' if last else i + 1) + td('TỔNG SS' if last else r[1], 'n')
              + td(r[2], 'r') + td(r[3] if num(r[3]) else '-', 'r b') + td(r[4], 'r b') + (td(vp(p), 'b') if last else tp(p, tg)) + td(r[6], 'r') + td(bq, 'r') + '</tr>')
    nhan_xet(c, [('', nx, f'CTN = chỉ tiêu tháng ÷ {b} ngày làm việc')])
    return [page(c, f'BÁO CÁO TURNOVER — THÁNG {c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 1 trên App · Timegone {vp(tg)} ({a}/{b} ngày) · TH ngày = {c.d:%d/%m} · Đơn vị: đồng · Data lúc {c.sync}',
                 h + '</table>', 'NV xếp % MTD thấp → cao. ' + color_note(tg))]


def aso(c):
    need = ('% MTD', 'GAP', 'MTD')
    out = {}
    for code in ('ASO_FOCUS', 'ASO_FOCUS_2'):
        _, rows = grab(c.items(code), *need, *(('Chỉ Tiêu',) if code == 'ASO_FOCUS' else ('Chỉ Tiêu KPI',)))
        out[code] = split_total(rows)  # STT, Tên, CT, TH ngày, MTD, %, GAP, BQ
    (x, xt), (y, yt) = out['ASO_FOCUS'], out['ASO_FOCUS_2']
    set_ss(c, xt)
    ym = {r[1]: r for r in y}
    if set(ym) != {r[1] for r in x}:
        raise RuntimeError('Danh sách NV của Trận Xanh và Trận Vàng không khớp')
    nm = [(re.search(r'\((.+)\)', c.rep[k]['name']) or ['', ''])[1] for k in ('ASO_FOCUS', 'ASO_FOCUS_2')]
    tg, a, b = c.timegone()
    sub = ''.join(f'<th>{t}</th>' for t in ('CT', 'THN', 'MTD', '% MTD', 'GAP'))
    h = (f'<table><tr><th rowspan=2>STT</th><th rowspan=2>Tên NVBH</th><th colspan=5 style="background:{GREEN}">TRẬN XANH – {render._esc(nm[0].upper())}</th>'
         f'<th colspan=5 style="background:{GOLD}">TRẬN VÀNG – {render._esc(nm[1].upper())}</th></tr><tr>{sub}{sub}</tr>')
    for i, r in enumerate(x + [xt]):
        last = i == len(x)
        h += f'<tr class="{"t" if last else "e" if i % 2 else ""}">' + td('' if last else i + 1) + td('TỔNG SS' if last else r[1], 'n')
        for q in (r, yt if last else ym[r[1]]):
            h += td(q[2]) + td(q[3], 'b') + td(q[4], 'b') + (td(vp(pct(q[5])), 'b') if last else tp(pct(q[5]), tg)) + td(q[6])
        h += '</tr>'
    nhan_xet(c, [(t, [((num(q[3]), pct(q[5])), q[1], f'THN {num(q[3])}, MTD {vp(pct(q[5]))}') for q in g], so_0([num(q[3]) for q in g], 'có THN = 0'))
                 for t, g in (('Trận Xanh', x), ('Trận Vàng', y))])  # cùng THN → % MTD thấp hơn đứng trước
    return [page(c, f'ASO FOCUS TRẬN XANH & TRẬN VÀNG — THÁNG {c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 5 & 6 trên App · Timegone {vp(tg)} ({a}/{b} ngày) · THN = TH ngày {c.d:%d/%m} · Data lúc {c.sync}',
                 h + '</table>',
                 'NV xếp % Trận Xanh thấp → cao. ' + color_note(tg))]


def combo(c):
    heads, rows = grab(c.items('COMBO'), 'Kênh OFF', 'Kênh ON', 'Target', 'MT Ngày', 'Phát sinh Ngày', 'MTD CH', '% MTD', 'Suất Ngày', 'Suất MTD', 'Chỉ Tiêu DS', 'TH DS', '% DS')
    if heads[4:14] != ['Target', 'MT Ngày', 'Phát sinh Ngày', 'MTD CH', '% MTD', 'Suất Ngày', 'Suất MTD', 'Chỉ Tiêu DS', 'TH DS', '% DS'] or len(rows[0]) != 22:
        raise RuntimeError('Bảng Combo của App.py đã đổi thứ tự cột')
    body, tot = split_total(rows)
    set_ss(c, tot)
    tg, a, b = c.timegone()
    nx = []
    for ten, k in (('Kênh OFF', 2), ('Kênh ON', 12)):
        q = [r for r in body if num(r[k + 1])] or body  # có tuyến thì bỏ NV không có MT ngày
        co = any(num(r[k + 1]) for r in q)
        nx.append((ten, [((num(r[k + 2]) / num(r[k + 1]) if co else num(r[k + 2]), pct(r[k + 9]), pct(r[k + 4])), r[1],
                          (f'PS {num(r[k + 2])}/MT {num(r[k + 1])} KH, DS {vp(pct(r[k + 9]))} CT ngày' if co else f'PS {num(r[k + 2])} KH, MTD {vp(pct(r[k + 4]))}')) for r in q],
                   so_0([num(r[k + 2]) for r in q], 'chưa phát sinh KH combo')))
    g = lambda s: vp(pct(s)).replace(',0%', '%')  # noqa: E731
    sub = ''.join(f'<th>{t}</th>' for t in ('Target KH', 'MT ngày', 'PS ngày', 'MTD KH', '% MTD', 'CT DS tuyến<br>ngày BC', 'TH DS<br>ngày BC', '% DS<br>ngày BC'))
    h = (f'<table><tr><th rowspan=2>STT</th><th rowspan=2>Tên NVBH</th><th colspan=8 style="background:{BLUE}">KÊNH OFF</th>'
         f'<th colspan=8 style="background:{GREEN}">KÊNH ON</th></tr><tr>{sub}{sub}</tr>')
    for i, r in enumerate(body + [tot]):
        last = i == len(body)
        h += f'<tr class="{"t" if last else "e" if i % 2 else ""}">' + td('' if last else i + 1) + td('TỔNG SS' if last else r[1], 'n')
        for k in (2, 12):
            q = r[k:k + 10]
            ds = pct(q[9])
            h += (td(q[0]) + td(q[1]) + td(q[2], 'b') + td(q[3], 'b') + (td(g(q[4]), 'b') if last else tp(pct(q[4]), tg, txt=g(q[4])))
                  + td(q[7], 'r') + td(q[8], 'r b') + (td(g(q[9]), 'b') if last else tp(ds, tg, txt=g(q[9]))))
        h += '</tr>'
    nhan_xet(c, nx)
    return [page(c, f'BÁO CÁO ĐƠN HÀNG COMBO OFF / ON — T{c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 10 trên App · Tiến độ {vp(tg)} ({a}/{b} ngày) · PS ngày = ngày {c.d:%d/%m} · DS: nghìn đồng · Data lúc {c.sync}',
                 h + '</table>', f'CT DS = chỉ tiêu DS combo của KH có tuyến ngày {c.d:%d/%m}, TH DS = DS combo phát sinh ngày {c.d:%d/%m} (như App). '
                 'NV xếp % MTD kênh OFF thấp → cao. ' + color_note(tg))]


# ---------- Hội viên theo tuyến ----------
def _raw(c, prefix, must):
    """Ghép các file Onetech cùng loại của tháng (dò dòng tiêu đề theo cột `must`)."""
    import pandas as pd
    folder = os.path.join(c.data.root, 'data', c.plan['month_key'])
    out = []
    for f in sorted(os.listdir(folder)):
        if f.startswith(prefix) and f.endswith('.xlsx'):
            d = pd.read_excel(os.path.join(folder, f), header=None, dtype=object)
            k = next((i for i in range(min(10, len(d))) if must in [str(x).strip() for x in d.iloc[i]]), None)
            if k is None:
                raise RuntimeError(f'{f}: không thấy cột {must}')
            x = d.iloc[k + 1:].copy()
            x.columns = [str(v).strip() for v in d.iloc[k]]
            out.append(x)
    if not out:
        raise KhongCoSo(f'Chưa có file {prefix} tháng này.')
    return pd.concat(out, ignore_index=True)


def _ma(v):
    return re.sub(r'\.0$', '', str(v).strip())


def _don(c):
    """Đơn gốc của tháng, bỏ đơn hủy, thêm cột `_ng` = ngày tạo đơn."""
    import pandas as pd
    o = _raw(c, 'DanhSachChiTietDonHang', 'Mã CH')
    o = o[~o['Tình trạng đơn hàng'].astype(str).str.contains('hủy|huỷ', case=False)].copy()
    o['_ng'] = pd.to_datetime(o['Ngày tạo đơn hàng'], dayfirst=True, errors='coerce').dt.date
    return o


def don_hom_nay(c, o):
    """{Mã CH: DS sau CK các đơn tạo hôm nay, bỏ đơn hủy} — cùng cách App.py tính cột Actual."""
    import pandas as pd
    o = o[o['_ng'] == c.today]
    return pd.to_numeric(o['Giá trị sau CK'], errors='coerce').fillna(0).groupby(o['Mã CH'].map(_ma)).sum().to_dict()


THUNG = ((166, 'WAKE UP 247 — CT 100% (thùng)', '#c53030', 192000, False), (17, 'ĐỆ NHỊ 900ml — CAP TRẦN (thùng)', '#2c7a7b', 333000, True))  # mã STD, tiêu đề, màu, giá thùng dự phòng, tính theo cap trần?


def thung_hv(c, o):
    """Số thùng còn bán của 2 SP cho từng hội viên (Tân chốt 16/12/2026, theo ảnh mẫu): {mã STD: {'ct': {Mã CH: thùng được bán cả tháng}, 'truoc': {Mã CH: đã bán trước hôm nay}, 'nay': {…}, 'mac': thùng khi khách không có trong file}}.
    247 = 100% chỉ tiêu tháng; Đệ Nhị = cột Cap của file trần (khách không có dòng → 1 MOQ = 1 thùng, như App). Thùng đã bán = tiền trước CK ÷ giá thùng, không tính hàng KM."""
    import pandas as pd
    ns = c.data.ns(c.plan, c.d)
    cwd = os.getcwd()
    os.chdir(c.data.root)  # App.py dùng đường dẫn tương đối 'data/…'
    try:
        f, cu = ns['_hv_cap_file_path']()
        if not f:
            raise KhongCoSo('chưa có file Cap trần')
        lan = os.path.getmtime(f)
        ct, cap = ns['hv_cap_rows'](f, lan)[0], ns['_hv_cap_table'](f, lan)
        std = ns['_item_std_map'](ns['_cap_data2_files'](1900, 1))
    finally:
        os.chdir(cwd)
    rx = {k: r for k, _m, r in ns['HV_KEY_SKUS']}
    so = lambda n: pd.to_numeric(o[n], errors='coerce').fillna(0.0)  # noqa: E731
    it, ten = o['Mã sản phẩm'].astype(str).str.strip(), o['Tên sản phẩm'].astype(str)
    nhan = {(a, b): std.get(a) or next((k for k, *_ in THUNG if re.search(rx[k], b.lower())), None) for a, b in set(zip(it, ten))}
    x = pd.DataFrame({'ma': o['Mã CH'].map(_ma), 'sp': [nhan[k] for k in zip(it, ten)], 'ng': o['_ng'], 'tien': so('Thành tiền trước CK'), 'chan': so('SL Chẵn'), 'le': so('SL lẻ')})
    if 'Hàng KM' in o:
        x = x[~o['Hàng KM'].astype(str).str.strip().str.upper().eq('Y').values]
    ra = {'cu': cu}
    for k, _t, _m, gia, tran in THUNG:
        y = x[x['sp'] == k]
        g = y[(y['chan'] > 0) & (y['le'] == 0) & (y['tien'] > 0)]
        gia = (g['tien'] / g['chan']).round(-2).mode().iloc[0] if len(g) else gia  # giá 1 thùng phổ biến nhất trên đơn tháng này
        gom = lambda z: (z['tien'] / gia).groupby(z['ma']).sum().to_dict()  # noqa: E731,B023
        ra[k] = {'gia': gia, 'ct': {_ma(m): v / gia for (m, s), v in cap.items() if s == k} if tran else {_ma(m): v[k] / gia for m, v in ct.items() if v.get(k, 0) > 0},
                 'mac': 1 if tran else 0, 'truoc': gom(y[y['ng'] < c.today]), 'nay': gom(y[y['ng'] == c.today])}
    return ra


def _thung(t, ma):
    """→ (sáng còn bán, bán hôm nay, còn lại) tính theo thùng nguyên (thiếu chưa tới 1 thùng = đủ); None = không có chỉ tiêu."""
    ct, nay = t['ct'].get(ma, 0) or t['mac'], t['nay'].get(ma, 0)
    if not ct:
        return None, nay, None
    con = ct - t['truoc'].get(ma, 0)
    return max(0, int(con + .02)), nay, max(0, int(con - nay + .02))  # .02: lệch làm tròn tiền vài nghìn đồng


def _o_thung(v):
    sang, nay, con = v
    x = '–' if not nay else f'{nay:.1f}'.replace('.', ',').removesuffix(',0')
    du, ko = 'color:#2c875a', 'color:#a0aec0;font-weight:400'
    if sang is None:
        return td('Không CT', '', ko, 3) if not nay else td('Không CT', '', ko) + td(x, 'b') + td('–', '', ko)
    if not sang:
        return td('Đã đủ từ sáng', 'b', du, 3) if not nay else td('Đã đủ', 'b', du) + td(x, 'b') + td('✓ Đủ', 'b', du)
    return td(vn(sang)) + td(x, 'b' if nay else '', '' if nay else ko) + (td(vn(con), 'b', 'color:#c53030;font-size:18px') if con else td('✓ Đủ', 'b', du))


def vieng_tham(c):
    """{Mã CH: (nhãn, màu, nhóm)} theo lịch viếng thăm hôm nay. nhóm: 'dh' | 'ko' | 'dang'."""
    v = _raw(c, 'DanhSachLichViengTham', 'Mã Cửa hàng')
    out = {}
    for ma, st, at, ly in zip(v['Mã Cửa hàng'], v['Trạng thái'], v['Ngày VT thực tế'], v['Lý do không bán hàng']):
        if str(at)[:10] != c.today.isoformat():  # chỉ lượt ghé thật trong hôm nay
            continue
        st = str(st).strip()
        ly = '' if str(ly) in ('nan', 'None', '') else str(ly).strip()
        new = (('✓ Có ĐH', '#22863a', 'dh') if st == 'Có đơn hàng' else
               ('VT – KO ĐH' + (f'\n({ly})' if ly else ''), '#c05621', 'ko') if st == 'Không có đơn' else
               ('Đang VT', '#2b6cb0', 'dang') if st == 'Đã viếng thăm' else None)
        rank = {'dh': 3, 'ko': 2, 'dang': 1}
        k = _ma(ma)
        if new and (k not in out or rank[new[2]] > rank[out[k][2]]):
            out[k] = new
    return out


def hoi_vien(c, nv_chon=(), thu='', chua=False):
    """Mẫu DS Hội viên. nv_chon: chỉ các NV này (họ tên đầy đủ); thu: '' = tuyến hôm nay, '2'..'7' = tuyến thứ đó, 'tat_ca' = mọi hội viên. c.rows = các dòng đã tính (cho lời nhắn)."""
    hn = THU.get(c.today.weekday(), set())  # thứ VT của tuyến hôm nay
    het, wd = thu == 'tat_ca', int(thu) - 2 if thu.isdigit() else c.today.weekday()
    if wd not in THU and not het:
        raise KhongCoSo('Chủ nhật không có tuyến nên không có danh sách Hội viên.')
    heads, rows = grab(c.items('MBS_BRAND'), 'Outlet Code', 'Tên CH', 'Tên NVBH', 'Thứ VT', 'Member type', 'Actual', 'Target', 'DS 4 nhãn', 'Đạt nhiệm vụ', 'Brand Chưa mua')
    if not c.ss:
        set_ss(c, split_total(grab(c.items('TURNOVER'), 'Chỉ Tiêu Doanh Số', 'Doanh Số MTD')[1])[1])
    rows = [dict(zip(heads, r)) for r in rows]
    tuyen, ai = '' if het else f' tuyến Thứ {wd + 2}', f' của {", ".join(nv_chon)}' if nv_chon else ''
    rows = [r for r in rows if (het or r['Thứ VT'].strip() in THU[wd]) and (not nv_chon or r['Tên NVBH'] in nv_chon)]
    if chua:  # lịch tự gửi: toàn bộ HV CHƯA ĐẠT nhiệm vụ (Tân chốt 25/12/2026)
        rows = [r for r in rows if r['Đạt nhiệm vụ'].strip() != 'Có']
        tuyen = ' chưa đạt'
    if not rows:
        raise KhongCoSo(f'Không có Hội viên nào{tuyen}{ai}.')
    goc = _don(c)
    don, vt, loi = don_hom_nay(c, goc), vieng_tham(c), ''
    try:
        thung = thung_hv(c, goc)
    except Exception as e:  # noqa: BLE001  file Cap trần thiếu / đổi mẫu → vẫn gửi bảng như cũ, nói rõ ở ghi chú
        thung, loi = None, str(e) if isinstance(e, KhongCoSo) else f'đọc file Cap trần bị lỗi ({type(e).__name__})'
    tg, a, b = c.timegone()
    ns = c.data.ns(c.plan, c.d)
    lan = ns['hv_visits_left'](ns['mcp'], c.today) if c.today.month == c.d.month else {}  # số lần VT các ngày sau hôm nay, đúng hàm App (thứ VT + tuần chẵn / lẻ)
    for r in rows:
        r['t'], r['a'], r['d4'] = num(r['Target']), num(r['Actual']), num(r['DS 4 nhãn'])
        r['gap'] = max(0, r['t'] - r['a'])  # còn thiếu đến 100% target (Tân chốt 16/12/2026)
        r['ma'] = _ma(r['Outlet Code'])
        r['nay'] = round(don.get(r['ma'], 0))
        r['hn'] = r['Thứ VT'].strip() in hn
        r['vt'] = vt.get(r['ma']) or (('Chưa VT', '#718096', '') if r['hn'] else ('–', '#718096', 'kt'))  # kt: hôm nay không có tuyến
        r['ok'] = r['Đạt nhiệm vụ'].strip() == 'Có'
        r['lan'] = int(lan.get(r['ma']) or 0) + (r['vt'][2] == '' and c.today.month == c.d.month)  # chưa ghé → hôm nay vẫn là 1 lần
        r['mt'] = round(r['gap'] / (r['lan'] or 1))  # hết lần VT → còn nguyên số thiếu, như App
        r['th'] = [_thung(thung[k[0]], r['ma']) for k in THUNG] if thung else []
    nv = {}
    for r in rows:
        nv.setdefault(r['Tên NVBH'], []).append(r)
    order = sorted(nv, key=lambda k: -sum(r['gap'] for r in nv[k]))
    pages, cur, k = [], [], 0
    for n in order:  # không cắt đôi danh sách 1 NV
        if cur and k + len(nv[n]) > HV_ROWS:
            pages.append(cur)
            cur, k = [], 0
        cur.append(n)
        k += len(nv[n])
    pages.append(cur)
    cnt = lambda g: sum(r['vt'][2] == g for r in rows)  # noqa: E731
    c.rows, c.order = rows, order
    cards = [(f'Tổng HV{tuyen}', len(rows)), ('VT có ĐH', cnt('dh')), ('VT không ĐH', cnt('ko')), ('Chưa VT', cnt('')),
             ('DS hôm nay (file ĐH)', vn(sum(r['nay'] for r in rows))), ('Còn thiếu đến 100%', vn(sum(r['gap'] for r in rows)))]
    if cnt('dang'):
        cards.insert(3, ('Đang VT', cnt('dang')))
    cards = '<div class="cs">' + ''.join(f'<div class="c">{x}<b>{y}</b></div>' for x, y in cards) + '</div>'
    co_don = sum(r['nay'] for r in rows) or cnt('dh') or cnt('ko')
    c.ngay_nx = f'{c.today:%d/%m}'
    if nv_chon:
        c.nx = ('📌 KH còn thiếu nhiều nhất tới 100%:\n' + '\n'.join(f"• {r['Tên CH']} ({r['ma']}): còn {tr(r['gap'])}, MT/VT {tr(r['mt'])}" for r in sorted(rows, key=lambda r: -r['gap'])[:3] if r['gap'])) if any(r['gap'] for r in rows) else ''
    elif co_don:
        nhan_xet(c, [('', [((sum(r['nay'] for r in g) / (sum(r['t'] for r in g) or 1), -sum(r['gap'] for r in g)), n,
                                          f'TH {tr(sum(r["nay"] for r in g))} = {vp(sum(r["nay"] for r in g) / (sum(r["t"] for r in g) or 1) * 100)} target, {sum(r["nay"] > 0 for r in g)}/{len(g)} HV có đơn, {sum(r["vt"][2] == "" for r in g)} chưa VT')
                                         for n, g in nv.items()], 'xếp theo TH hôm nay ÷ target HV trên tuyến')])
    else:  # đầu ngày chưa có đơn → xếp hạng THN vô nghĩa, nêu NV cần chạy nhất
        c.nx = (f'📌 Đầu ngày chưa có TH {c.today:%d/%m}. 3 NV còn thiếu nhiều nhất tới 100%:\n'
                + '\n'.join(f'{i + 1}. {n}: còn thiếu {tr(sum(r["gap"] for r in nv[n]))}, {len(nv[n])} HV' for i, n in enumerate(order[:3])))
    hd = f' style="background:{GREEN}"'
    th = ('<tr><th rowspan=2>STT</th><th rowspan=2>Mã CH</th><th rowspan=2>Tên CH</th><th rowspan=2>Thứ VT</th><th rowspan=2>Loại</th><th rowspan=2>Target</th><th rowspan=2>Actual MTD</th>'
          f'<th{hd} rowspan=2>TH hôm nay<br>{c.today:%d/%m}</th><th{hd} rowspan=2>Viếng thăm<br>{c.today:%d/%m}</th><th rowspan=2>% TH</th><th rowspan=2>MT/VT</th><th rowspan=2>DS 4 nhãn</th><th rowspan=2>Nhiệm vụ</th><th rowspan=2>Brand chưa mua</th>'
          + (''.join(f'<th colspan=3 style="background:{m}">{t}</th>' for _k, t, m, *_ in THUNG) if thung else '') + '</tr><tr>' + ('<th>Còn bán<br>(sáng)</th><th>Bán<br>hôm nay</th><th>Còn lại</th>' * len(THUNG) if thung else '') + '</tr>')
    out = []
    for i, ns in enumerate(pages):
        h, sub = cards + '<table>' + th, []
        for n in ns:
            g = sorted(nv[n], key=lambda r: -r['gap'])
            sub += g
            h += f'<tr class="g"><td colspan={14 + 3 * len(THUNG) if thung else 14}>{render._esc(n)} — {len(g)} HV · Target: {vn(sum(r["t"] for r in g))}</td></tr>'
            for j, r in enumerate(g):
                p = r['a'] / r['t'] * 100 if r['t'] else 0
                h += (f'<tr class="{"y" if not r["a"] else "e" if j % 2 else ""}">' + td(j + 1) + td(r['ma']) + td(r['Tên CH'], 'n') + td(r['Thứ VT'])
                      + td('Đại sứ' if 'DAISU' in r['Member type'].upper().replace(' ', '') else 'VIP') + td(vn(r['t']), 'r') + td(vn(r['a']), 'r b')
                      + td(vn(r['nay']) if r['nay'] else '–', 'r b', f'color:{GREEN}') + td(r['vt'][0], 'b', f'color:{r["vt"][1]}') + tp(p, tg, 95)
                      + td(vn(r['mt']) if r['gap'] > 0 else '', 'r b', 'color:#c53030') + td(vn(r['d4']), 'r') + td('Đạt' if r['ok'] else 'Chưa', 'b', 'color:' + ('#22863a' if r['ok'] else '#c53030'))
                      + td(r['Brand Chưa mua'], 'l') + ''.join(map(_o_thung, r['th'])) + '</tr>')
        t, ac = sum(r['t'] for r in sub), sum(r['a'] for r in sub)
        kd = lambda g: sum(r['vt'][2] == g for r in sub)  # noqa: E731
        h += ('<tr class="t">' + td(f'TỔNG {len(ns)} NV ({len(sub)} HV)', 'l', span=5) + td(vn(t), 'r') + td(vn(ac), 'r') + td(vn(sum(r['nay'] for r in sub)), 'r')
              + td(f'{kd("dh")} ĐH · {kd("ko")} KO') + td(vp(ac / t * 100 if t else 0)) + td(vn(sum(r['gap'] for r in sub) / (sum(r['lan'] for r in sub if r['gap']) or 1)), 'r') + td(vn(sum(r['d4'] for r in sub)), 'r')
              + td(f'{sum(r["ok"] for r in sub)}/{len(sub)}') + td('')
              + ''.join(td(vn(sum(r['th'][q][w] or 0 for r in sub))) for q in range(len(THUNG) if thung else 0) for w in (0, 1, 2)) + '</tr></table>')
        trang = f' — Trang {i + 1}/{len(pages)}' if len(pages) > 1 else ''
        out.append(page(c, f'DANH SÁCH HỘI VIÊN{tuyen.upper()}{ai.upper()} — NGÀY {c.today:%d/%m/%Y}{trang}',
                        f'Data lúc {c.sync} · Actual đến {"hết " if c.d < c.today else ""}{c.d:%d/%m} · Tiến độ {vp(tg)} ({a}/{b}) · DS sau CK, đã bỏ đơn hủy · Đơn vị: đồng', h,
                        'Dòng nền VÀNG = HV CHƯA MUA HÀNG trong tháng. Viếng thăm: ✓ Có ĐH · VT – KO ĐH (kèm lý do) · Đang VT · Chưa VT. TH hôm nay = đơn tạo trong ngày (bỏ hủy), '
                        f'gồm cả đơn chưa qua viếng thăm; có ĐH mà TH trống = Onetech ghi nhận có đơn nhưng file đơn hàng không thấy đơn trong ngày. {"Thẻ = cả danh sách" if nv_chon else "Thẻ = toàn team"}. MT/VT = số còn thiếu đến 100% Target ÷ số lần VT còn lại trong tháng (tính cả hôm nay nếu chưa ghé; hết lần VT = còn nguyên số thiếu; để trống = đã đạt 100%; dòng TỔNG = tổng thiếu ÷ tổng số lần VT của khách còn thiếu). NV, HV xếp theo còn thiếu đến 100% (lớn → nhỏ). Màu % TH: tím ≥95% · xanh ≥{vp(tg)} · vàng ≥{vp(tg * .8)} · đỏ thấp hơn.'
                        + (f' Thùng: 247 tính tới 100% chỉ tiêu tháng, Đệ Nhị tính tới cap trần (khách không có trong file = 1 thùng); Còn bán (sáng) chưa trừ đơn hôm nay; thiếu chưa tới 1 thùng tính là đủ.{" ĐANG DÙNG TẠM FILE CAP TRẦN THÁNG TRƯỚC." if thung["cu"] else ""}' if thung else f' Chưa có 6 cột thùng 247 / Đệ Nhị: {loi}.')))
    return out


# ---------- HV còn nhập thêm được theo Cap trần (Tân chốt 25/12/2026, theo ảnh mẫu + bảng Cap miền HCM) ----------
# (nhóm, màu đậm, màu nhạt, [(mã STD, tên cột, % cap, mức sàn)])
CAP_NHOM = (('Tăng Lực', '#9b2c2c', '#fdf2f2', [(166, 'Wake up 247', 1.0, 0)]),
            ('Nam Ngư', '#2b6cb0', '#ebf4ff', [(13, 'NN 500ml', 1.0, 748800), (14, 'NN 750ml', 1.0, 801000), (17, 'Đệ Nhị 900ml', 1.0, 333000)]),
            ('Tam Thái Tử', '#2f855a', '#ecf8f1', [(37, 'Nhị Ca 500ml', 1.15, 148800), (35, 'Nhất Ca 500ml', 1.15, 420000), (36, 'Nhất Ca 650ml', 1.15, 499200)]),
            ('Tương ớt', '#c53030', '#fff0f0', [(48, 'TO 250gr', 1.15, 369600), (1141, 'TO 500gr', 1.15, 342000)]),
            ('Omachi', '#dd6b20', '#fff5eb', [(4347, 'Bò 81gr', 1.15, 690000), (58, 'Sườn 80gr', 1.15, 690000)]),
            ('Kokomi', '#b7791f', '#fdf8e8', [(62, 'Kokomi 65 tôm', 1.15, 232500)]),
            ('Cà phê', '#7b4a2a', '#f7efe9', [(97, 'Wake up 3in1 SG', 1.15, 236500), (80, 'Vinacafe 3in1', 1.15, 290400)]))
CAP_SKU = [x for _n, _m, _l, g in CAP_NHOM for x in g]
CAP_TEN = {166: 'Tăng Lực 247', 13: 'Nam Ngư 500ml', 14: 'Nam Ngư 750ml', 17: 'Đệ Nhị 900ml', 37: 'Nhị Ca 500ml', 35: 'Nhất Ca 500ml', 36: 'Nhất Ca 650ml',
           48: 'Tương ớt 250gr', 1141: 'Tương ớt 500gr', 4347: 'Omachi Bò 81gr', 58: 'Omachi Sườn 80gr', 62: 'Kokomi 65 tôm', 97: 'Wake up 3in1 SG', 80: 'Vinacafe 3in1'}
CAP_CSS = ('.nvt{text-align:center;color:#c53030;font-weight:800;font-size:20px;margin:2px 0 10px}'
           'th.g{font-size:15px}th.s{font-size:13.5px;font-weight:700;line-height:1.25}th.s i{display:block;font-style:normal;font-weight:500;opacity:.85;font-size:12px}'
           'td.k{font-weight:700}td.hot{background:#fed7d7!important;color:#c53030;font-weight:800}td.v{border-left:3px solid #1b365d}th.v{border-left:3px solid #fff}')


def _thu_vt(t):
    t = re.sub(r'\D', '', str(t or ''))
    return '–'.join(f'T{x}' for x in t) if t else ''


def _cap_bang(c, nv_chon=(), truoc=None):
    """Phần tính chung của Cap trần → (bang {NV: [(mã KH, tên, thứ VT, [thùng còn từng SKU | None])]}, giá thùng {STD}, mốc ĐH, số KH loại, dùng file tháng trước?)."""
    import numpy as np
    import pandas as pd
    ns = c.data.ns(c.plan, c.d)
    cwd = os.getcwd()
    os.chdir(c.data.root)
    try:
        f, cu = ns['_hv_cap_file_path']()
        if not f:
            raise KhongCoSo('chưa có file Cap trần tháng này')
        std = ns['_item_std_map'](ns['_cap_data2_files'](1900, 1))
        t = pd.read_excel(f, header=None, dtype=object)
    finally:
        os.chdir(cwd)
    k = next(i for i in range(15) if 'Mã STD' in [str(x).strip() for x in t.iloc[i]])
    t = t.iloc[k + 1:].set_axis([str(x).strip() for x in t.iloc[k]], axis=1)
    t = pd.DataFrame({'nv': t['SM Name'].astype(str).str.strip(), 'ma': t['Mã KH'].map(_ma), 'ten': t['Tên KH'].astype(str).str.strip(),
                      'std': pd.to_numeric(t['Mã STD'], errors='coerce'), 'ct': pd.to_numeric(t['Chỉ tiêu tháng'], errors='coerce').fillna(0)}).dropna(subset=['std'])
    loai = 0
    try:  # chỉ giữ KH còn trong DS Hội viên của Onetech (KH ngừng KD bị loại)
        heads, rows = grab(c.items('MBS_BRAND'), 'Outlet Code', 'Thứ VT')
        vt = {_ma(x['Outlet Code']): x['Thứ VT'] for x in (dict(zip(heads, r)) for r in rows)}
        if vt:
            loai = t.loc[~t['ma'].isin(vt), 'ma'].nunique()
            t = t[t['ma'].isin(vt)]
    except Exception:  # noqa: BLE001
        vt = {}
    if nv_chon:
        t = t[t['nv'].isin(nv_chon)]
    if t.empty:
        raise KhongCoSo('Không có hội viên nào trong file Cap trần' + (f' của {", ".join(nv_chon)}.' if nv_chon else '.'))
    o = _don(c)
    if truoc:  # chỉ tính đơn tạo trước ngày này (số đầu ngày)
        o = o[o['_ng'] < truoc]
    o = o.drop(columns=['_ng']).drop_duplicates().join(o['_ng'])  # 2 file ĐH ghép có dòng trùng → bỏ trùng (biên bản Cap trần 29/12/2026)
    so = lambda n: pd.to_numeric(o[n], errors='coerce').fillna(0.0)  # noqa: E731
    ten = o['Tên sản phẩm'].astype(str)
    sm = o['Mã sản phẩm'].astype(str).str.strip().map(std)
    sm = sm.where(sm.notna(), np.where(ten.str.contains(r'Tương ớt.*QR.*250\s*gr', case=False), 48,
                                       np.where(ten.str.contains(r'Tương ớt.*QR.*500\s*gr', case=False), 1141, np.nan)))  # TO QR khuyến mãi không có trong data.xlsx
    x = pd.DataFrame({'ma': o['Mã CH'].map(_ma), 'std': sm, 'tien': so('Thành tiền trước CK'), 'gt': so('Đơn giá') * so('Hệ số quy đổi chẵn/lẻ')})
    if 'Hàng KM' in o:
        x = x[~o['Hàng KM'].astype(str).str.strip().str.upper().eq('Y').values]
    x = x[x['tien'] > 0]  # bỏ dòng KM và dòng giá 0
    gia = {}
    for s, *_ in CAP_SKU:  # giá thùng = trung vị Đơn giá × Hệ số quy đổi (247 cố định 192.000), làm tròn đồng để khỏi hụt 1 thùng
        g = x.loc[x['std'] == s, 'gt']
        gia[s] = 192000 if s == 166 else (round(float(g.median())) if len(g) else None)
    th = x.groupby(['ma', 'std'])['tien'].sum().to_dict()
    ct = {(a, int(b)): v for a, b, v in zip(t['ma'], t['std'], t['ct'])}
    moc = pd.to_datetime(o['Ngày tạo đơn hàng'], dayfirst=True, errors='coerce').max()
    kh = t.drop_duplicates('ma')[['nv', 'ma', 'ten']]
    bang = {}
    for nv, ma, ten in kh.itertuples(index=False):
        v = []
        for s, _t, p, san in CAP_SKU:
            q = ct.get((ma, s), 0)
            if q <= 0 or not gia[s]:
                v.append(None)
                continue
            v.append(max(0, int((max(q * p, san) - th.get((ma, s), 0)) / gia[s] + 1e-9)))
        bang.setdefault(nv, []).append((ma, ten, _thu_vt(vt.get(ma, '')), v))
    return bang, gia, moc, loai, cu


def cap_tran(c, nv_chon=()):
    """Mỗi NV 1 ảnh: số thùng HV còn nhập thêm được tới Cap trần T12 của 14 SKU.
    Cap = max(CT tháng × % Cap, Mức sàn) (247 = 100% CT, không sàn); Số thùng = (Cap − Đã TH) ÷ giá thùng, làm tròn xuống.
    Đã TH = Thành tiền trước CK các đơn trong tháng (gồm chờ giao, bỏ đơn hủy và dòng hàng KM). Chỉ tính SKU có CT > 0 với KH đó."""
    bang, gia, moc, loai, cu = _cap_bang(c, nv_chon)
    tong = lambda r: sum(z or 0 for z in r[3])  # noqa: E731
    order = sorted(bang, key=lambda n: -sum(map(tong, bang[n])))
    c.trang, c.nx = [], ''  # chú thích từng ảnh: tên NV + số thùng còn lại từng SKU (Tân chốt 25/12/2026)
    sub = (f'Data sync {c.sync} (ĐH đến {moc:%d/%m %H:%M}, gồm chờ giao, bỏ hủy & KM) · Cap = max(CT T{c.d.month} × % Cap, Mức sàn) · '
           'Số thùng = (Cap − Đã TH) ÷ giá thùng, làm tròn xuống · Ô đỏ = còn ≥10 thùng')
    san = {s: z for s, _t, _p, z in CAP_SKU}
    note = (f'Chỉ tính SKU có CT T{c.d.month} > 0 với KH đó. Wake up 247 = 100% CT T{c.d.month}. Mức sàn theo bảng Cap miền HCM: Omachi {vn(san[58])} · Wake up 3in1 {vn(san[97])} · '
            f'Vinacafe {vn(san[80])} · Kokomi {vn(san[62])} · NN500 {vn(san[13])} · NN750 {vn(san[14])} · Đệ Nhị {vn(san[17])} · Nhị Ca {vn(san[37])} · Nhất Ca 500 {vn(san[35])} · '
            f'Nhất Ca 650 {vn(san[36])} · TO250 {vn(san[48])} · TO500 {vn(san[1141])}.' + (f' Đã loại {loai} KH ngừng KD.' if loai else '')
            + (' ĐANG DÙNG TẠM FILE CAP TRẦN THÁNG TRƯỚC.' if cu else ''))
    mau_cot = [(m, l, i == 0) for _n, m, l, g in CAP_NHOM for i, _ in enumerate(g)]
    th1 = ('<tr><th rowspan=2>STT</th><th rowspan=2>Mã KH</th><th rowspan=2>Tên KH</th><th rowspan=2>Thứ VT</th>'
           + ''.join(f'<th class="g v" colspan={len(g)} style="background:{m}">{render._esc(n)}</th>' for n, m, _l, g in CAP_NHOM) + '</tr><tr>'
           + ''.join(f'<th class="s{" v" if dau else ""}" style="background:{m}">{render._esc(tn)}<i>Cap {round(p * 100)}%</i></th>'
                     for (m, _l, dau), (_s, tn, p, _z) in zip(mau_cot, CAP_SKU)) + '</tr>')
    out = []
    for n in order:
        g = sorted(bang[n], key=lambda r: -tong(r))
        h = f'<div class="nvt">👤 {render._esc(n.upper())} — {len(g)} KH</div><table>' + th1
        for j, (ma, ten, thu, v) in enumerate(g):
            e = j % 2
            h += (f'<tr class="{"e" if e else ""}">' + td(j + 1) + td(ma) + td(ten, 'n') + td(thu)
                  + ''.join(f'<td class="k{" v" if dau else ""}{" hot" if (z or 0) >= 10 else ""}" style="{"" if e else "background:" + l}">{"–" if not z else vn(z)}</td>'
                            for (_m, l, dau), z in zip(mau_cot, v)) + '</tr>')
        s = [sum(r[3][i] or 0 for r in g) for i in range(len(CAP_SKU))]
        c.trang.append(n + '\n\n' + ('\n'.join(f'• {CAP_TEN.get(k, tn)}: {vn(z)} thùng' for (k, tn, *_), z in zip(CAP_SKU, s) if z) or 'Hết chỗ nhập thêm theo Cap trần.'))
        h += ('<tr class="t">' + td(f'TỔNG {n} — {len(g)} KH', 'l', span=4)
              + ''.join(f'<td class="k{" v" if dau else ""}">{vn(z) if z else "–"}</td>' for (_m, _l, dau), z in zip(mau_cot, s)) + '</tr></table>')
        out.append(page(c, f'HV T{c.d.month} CÒN NHẬP THÊM ĐƯỢC THEO CAP TRẦN (MIỀN HCM) — SỐ THÙNG', sub, h, note).replace('</style>', CAP_CSS + '</style>', 1))
    return out


# ---------- Plan HV & Sell Out cuối tháng: mỗi NV 1 ảnh (Tân chốt 29/12/2026, theo ảnh mẫu NV Thủy) ----------
PLAN_TU = {(2026, 12): dt.date(2026, 12, 29)}  # tháng → ngày chốt plan cuối tháng (không có → plan tính lại mỗi ngày)
PLAN_NHOM = (  # khoá, nhãn, nền thẻ, viền, chữ
    ('a', 'DS ≥105%', '#e9d8fd', '#805ad5', '#44337a'),
    ('b', 'DS 95–105%', '#c6f6d5', '#38a169', '#22543d'),
    ('c', 'DS 70–95%', '#feebc8', '#dd6b20', '#7b341e'),
    ('d', 'DS 50–70%', '#fed7e2', '#d53f8c', '#702459'),
    ('e', 'DS <50%', '#fed7d7', '#e53e3e', '#742a2a'),
)
PLAN_CSS = ('.tl{display:flex;gap:10px;margin-bottom:12px}.tl>div{flex:1;border:2px solid #1b365d;border-radius:8px;text-align:center;padding:8px 6px;font-size:14px;color:#2d3748}'
            '.tl b{display:block;font-size:27px;color:#0b2a5b;margin:2px 0;white-space:nowrap}.tl b.s{font-size:22px;line-height:33px}.tl i{font-style:normal;font-size:13px;color:#4a5568}'
            '.sec{background:#2a6cb0;color:#fff;font-weight:800;font-size:17px;padding:7px 12px;border-radius:6px;margin:6px 0 8px}'
            '.gr{display:flex;gap:10px;margin-bottom:12px}.gr>div{flex:1;border:2px solid;border-radius:8px;padding:7px 10px;font-size:13px;line-height:1.5}'
            '.gr h4{margin:0;text-align:center;font-size:15px}.gr h3{margin:0 0 4px;text-align:center;font-size:25px}'
            'td.p{font-weight:800}span.pl{display:inline-block;border-radius:4px;padding:1px 6px;font-weight:700}'
            'th.d{background:#2c875a}td.x{color:#c53030;font-weight:700;text-align:left;font-size:13.5px}td.ok{color:#22863a;font-weight:800}th.cp{background:#9c4221}')


def _p1(a, t):
    """% cắt (không làm tròn lên) 1 số lẻ, như ảnh mẫu: 94,99% → 94,9%."""
    return int(a / t * 1000 + 1e-6) / 10 if t else 0.0


def _ngay_ban(tu, den):
    """Các ngày bán (bỏ Chủ nhật) từ `tu` tới `den`, gồm cả 2 đầu."""
    out, d = [], tu
    while d <= den:
        if d.weekday() != 6:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _mau_p(p):
    return ('#e9d8fd', '#553c9a') if p >= 105 else ('#c6f6d5', '#22543d') if p >= 98 else ('#fefcbf', '#744210') if p >= 95 else ('#fed7d7', '#9b2c2c')


def plan_hv(c, nv_chon=(), chieu=None):
    """Plan HV & Sell Out cuối tháng, mỗi NV 1 ảnh.
    Số đầu ngày = đơn tạo TRƯỚC hôm nay. Nhóm theo DS/CT nền: ≥105% giữ (TB7×N) · 95–105% kéo lên 105% (hết Cap thì dừng) ·
    70–95%: ≥90% lên 100%, còn lại về 95% (tới hết Cap) · 50–70%: chọn ≥30% KH (gap nhỏ nhất, Cap đủ) về 95%, còn lại TB7×N · <50%: TB7×N.
    TB7 = DS 7 ngày bán gần nhất (bỏ CN) ÷ 7; N = số ngày bán còn lại tính cả hôm nay. Đạt HV = DS ≥95% CT nền + đạt nhiệm vụ (NV2).
    DS HV = Giá trị sau CK (= cột Actual của App); Sell Out = Thành tiền trước CK.
    chieu=None: tự theo giờ (bản trưa/chiều có cột Thực hiện ngày khi c.d là hôm nay)."""
    import math
    import pandas as pd
    nay = c.today
    chieu = (c.d >= nay) if chieu is None else chieu
    cuoi = (dt.date(nay.year, nay.month, 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    bd = PLAN_TU.get((nay.year, nay.month))  # ngày chốt plan: giữ nguyên kế hoạch, TH cộng dồn từ ngày này (Tân chốt 29/12/2026)
    bd = bd if bd and bd <= nay else nay
    con = _ngay_ban(bd, cuoi)
    n_con = len(con)
    if not n_con:
        raise KhongCoSo('Tháng này đã hết ngày bán.')
    tb7 = [x for x in (bd - dt.timedelta(days=i) for i in range(1, 15)) if x.weekday() != 6][:7]  # 7 ngày bán gần nhất trước ngày chốt plan
    o = _don(c)
    o = o.assign(ma=o['Mã CH'].map(_ma), ds=pd.to_numeric(o['Giá trị sau CK'], errors='coerce').fillna(0.0),
                 so=pd.to_numeric(o['Thành tiền trước CK'], errors='coerce').fillna(0.0), nv=o['Tên NVBH'].astype(str).str.strip())
    truoc, hn, sau_bd = o[o['_ng'] < bd], o[o['_ng'] == nay], o[(o['_ng'] >= bd) & (o['_ng'] <= c.d)]
    w = truoc[truoc['_ng'].isin(tb7)]
    tb_ds = (w.groupby('ma')['ds'].sum() / 7 * n_con).to_dict()
    tb_so = (w.groupby('ma')['so'].sum() / 7 * n_con).to_dict()
    ds_hn = hn.groupby('ma')['ds'].sum().to_dict() if chieu else {}
    ds_bd = sau_bd.groupby('ma')['ds'].sum().to_dict()
    th_nv = sau_bd.groupby('nv')['so'].sum().to_dict()
    so_mtd = truoc.groupby('nv')['so'].sum().to_dict()
    kh_nv = truoc.groupby('ma')['nv'].agg(lambda s: s.value_counts().index[0]).to_dict()
    moc = pd.to_datetime(o['Ngày tạo đơn hàng'], dayfirst=True, errors='coerce').max()
    _, rt = grab(c.items('TURNOVER'), 'Tên NVBH', 'Chỉ Tiêu Doanh Số', 'Doanh Số MTD')
    body, tot = split_total(rt)
    if not c.ss:
        set_ss(c, tot)
    ct_nv = {r[1].strip(): num(r[2]) for r in body}
    heads, rows = grab(c.items('MBS_BRAND'), 'Outlet Code', 'Tên CH', 'Tên NVBH', 'Actual', 'Target', 'Đạt nhiệm vụ')
    rows = [dict(zip(heads, r)) for r in rows]
    cap0 = cap1 = {}
    try:
        for k, truoc_ngay in (('0', bd), ('1', None)):
            bang, gia, *_ = _cap_bang(c, (), truoc_ngay)
            m = {ma: sum((z or 0) * (gia[s] or 0) for z, (s, *_x) in zip(v, CAP_SKU)) for g in bang.values() for ma, _t, _v, v in g}
            if k == '0':
                cap0 = m
            else:
                cap1 = m
        co_cap = True
    except KhongCoSo:
        co_cap = False
    nv_all = {}
    for r in rows:
        T, A = num(r['Target']), num(r['Actual'])
        ma = _ma(r['Outlet Code'])
        a0 = A - round(ds_bd.get(ma, 0))  # số lúc chốt plan (trừ đơn từ ngày chốt tới nay)
        nv_all.setdefault(r['Tên NVBH'].strip(), []).append({
            'ma': ma, 'ten': r['Tên CH'].strip(), 't': T, 'a0': a0, 'a1': A, 'as': A - round(ds_hn.get(ma, 0)), 'nv2': r['Đạt nhiệm vụ'].strip() == 'Có',
            'cap': round(cap0.get(ma, 0)) if co_cap else None, 'cap1': round(cap1.get(ma, 0)) if co_cap else None})
    hv_ma = {x['ma'] for g in nv_all.values() for x in g}

    def lap(g):
        """Gán nhóm + DS plan thêm cho từng HV của 1 NV."""
        for x in g:
            r = x['a0'] / x['t'] if x['t'] else (1.06 if x['a0'] > 0 else 0)
            x['p0'] = _p1(x['a0'], x['t'])
            x['k'] = 'a' if r >= 1.05 else 'b' if r >= .95 else 'c' if r >= .70 else 'd' if r >= .50 else 'e'
            x['dat0'] = r >= .95 and x['nv2']
            x['tb'] = tb_ds.get(x['ma'], 0)
            x['in'], x['plan'], x['den'], x['thieu'] = False, 0, 0, 0
            cap = x['cap'] if x['cap'] is not None else math.inf
            if x['k'] in ('b', 'c'):
                x['den'] = 1.05 if x['k'] == 'b' else 1.0 if r >= .90 else .95
                can = x['t'] * x['den'] - x['a0']
                x['in'], x['plan'] = True, max(0, min(can, cap))
            else:
                x['plan'] = x['tb']
        d = [x for x in g if x['k'] == 'd']
        if d:
            for x in d:
                x['can95'] = x['t'] * .95 - x['a0']
            chon = sorted(d, key=lambda x: (x['cap'] is not None and x['can95'] > x['cap'], x['can95']))[:math.ceil(len(d) * .3)]
            for x in chon:
                x['in'], x['den'] = True, .95
                x['plan'] = max(0, min(x['can95'], x['cap'] if x['cap'] is not None else math.inf))
        for x in g:
            x['sau'] = x['a0'] + x['plan']
            x['ps'] = _p1(x['sau'], x['t'])
            x['dat'] = x['t'] > 0 and x['sau'] >= x['t'] * .95 - .5 and x['nv2']
            if x['in'] and x['sau'] < x['t'] * .95 - .5:
                x['thieu'] = round(x['t'] * .95 - x['sau'])
        return g

    def du_bao(n, g):
        hv = sum(x['plan'] if x['in'] else tb_so.get(x['ma'], 0) for x in g)
        ngoai = sum(v for ma, v in tb_so.items() if kh_nv.get(ma) == n and ma not in hv_ma)
        so0, ct = so_mtd.get(n, 0), ct_nv.get(n, 0)
        return hv, ngoai, so0, ct, (so0 + hv + ngoai) / ct * 100 if ct else 0

    kq = {n: lap(g) for n, g in nv_all.items()}
    db = {n: du_bao(n, g) for n, g in kq.items()}
    hang = {n: i + 1 for i, n in enumerate(sorted(db, key=lambda n: -db[n][4]))}
    chon = [n for n in kq if not nv_chon or n in nv_chon]
    if not chon:
        raise KhongCoSo('Không có hội viên nào' + (f' của {", ".join(nv_chon)}.' if nv_chon else '.'))
    order = sorted(chon, key=lambda n: db[n][4])  # % Sell Out dự báo thấp → cao
    tm = f'T{nay.month}'
    c.trang, c.nx, out = [], '', []
    c.tin_cuoi = ''
    if chieu and not nv_chon:  # tin cuối: 5 NV chốt Đạt HV trong ngày thấp nhất (Tân chốt 29/12/2026)
        bxh = []
        for n, g in kq.items():
            chot = [x for x in g if _dat(x, 'a1') and not _dat(x, 'as')]
            can = [x for x in g if x['in'] and not _dat(x, 'as')]
            dsn = sum(ds_hn.get(x['ma'], 0) for x in g)
            bxh.append((len(chot) / max(len(can), 1), dsn, n, len(chot), len(can)))
        bxh.sort()
        c.tin_cuoi = (f'📉 5 NV chốt Đạt HV hôm nay {nay:%d/%m} thấp nhất team (ĐH tới {moc:%H:%M}):\n'
                      + '\n'.join(f'{i + 1}. {n} - chốt được {k}/{m} KH ({round(r * 100)}%) - DS HV {_trm(dsn)} tr'
                                   for i, (r, dsn, n, k, m) in enumerate(bxh[:5]))
                      + '\n(Tỷ lệ = KH lên Đạt HV hôm nay ÷ KH trong plan đầu ngày chưa đạt · DS HV = DS hôm nay của các HV)')
    for n in order:
        g, (hv, ngoai, so0, ct, pdb) = kq[n], db[n]
        dat0, dat1 = sum(x['dat0'] for x in g), sum(x['dat'] for x in g)
        kh = hv + ngoai
        th = th_nv.get(n, 0)  # TH Sell Out cộng dồn từ ngày chốt plan
        sub = (f'Data sync {c.sync[6:11]} {c.sync[:5]} · Plan chốt theo ĐH đến hết {bd - dt.timedelta(days=1):%d/%m} · {n_con} ngày bán {con[0]:%d}–{con[-1]:%d/%m} · '
               f'Đạt HV = DS ≥95% CT nền + NV2 · Hạng {hang[n]}/{len(hang)} theo % Sell Out dự báo'
               + (f' · TH ngày {nay:%d/%m} tính tới {moc:%H:%M}' if chieu else ''))
        tiles = [('HV đạt', f'{dat0} → {dat1}', f'{vp(dat0 / len(g) * 100)} → {vp(dat1 / len(g) * 100)} / {len(g)} HV', '#bee3f8'),
                 (f'Sell Out {tm}', f'{vp(so0 / ct * 100 if ct else 0)} → {vp(pdb)}', f'{so0 / 1e6:.1f} → {(so0 + kh) / 1e6:.1f} / CT {ct / 1e6:.1f} tr'.replace('.', ','), '#c6f6d5'),
                 (f'Kế hoạch {n_con} ngày ({con[0]:%d}–{con[-1]:%d/%m})', f'{kh / 1e6:.1f} tr'.replace('.', ','),
                  f'TH {_trm(th)} / {_trm(kh)} tr · {round(th / kh * 100) if kh else 0}%' if c.d >= bd else 'MT Sell Out các ngày còn lại', '#feebc8'),
                 (f'Nguồn {n_con} ngày', f'HV {hv / 1e6:.1f} · Ngoài HV {ngoai / 1e6:.1f}'.replace('.', ','), 'tr (Sell Out)', '#fefcbf')]
        if chieu:
            th_ = [x for x in g if ds_hn.get(x['ma'])]
            dat_nay = sum(x['a1'] / x['t'] >= .95 and x['nv2'] for x in g if x['t'])
            tiles.append((f'HV hôm nay {nay:%d/%m}', f'{_trm(sum(ds_hn.get(x["ma"], 0) for x in g))} tr',
                          f'{len(th_)} HV có ĐH · HV đạt {dat_nay}/{len(g)}', '#c6f6d5'))
        h = '<div class="tl">' + ''.join(f'<div style="background:{bg}">{a}<b{" class=s" if len(b) > 16 else ""}>{b}</b><i>{i}</i></div>' for a, b, i, bg in tiles) + '</div>'
        h += '<div class="sec">1. Các nhóm HV theo tiến độ</div><div class="gr">'
        for k, nhan, bg, vien, chu in PLAN_NHOM:
            gg = [x for x in g if x['k'] == k]
            t_ = sum(x['t'] for x in gg) or 1
            them = sum(x['plan'] for x in gg)
            if k == 'a':
                pl = [f'Giữ · TB7×{n_con}']
            elif k == 'b':
                pl = ['Kéo lên 105%/100% theo Cap', f'Lên ≥105%: {sum(x["ps"] >= 105 for x in gg)} · 100–105%: {sum(100 <= x["ps"] < 105 for x in gg)}'
                      + (f' · Cap thiếu: {sum(x["ps"] < 100 for x in gg)}' if any(x['ps'] < 100 for x in gg) else '')]
            elif k == 'c':
                pl = ['≥90% lên 100%, còn lại về 95% (tới hết Cap)',
                      f'90–95% → 100%: {sum(x["den"] == 1.0 and not x["thieu"] for x in gg)} · 70–90% → 95%: {sum(x["den"] == .95 and not x["thieu"] for x in gg)} · Cap thiếu: {sum(bool(x["thieu"]) for x in gg)}']
            elif k == 'd':
                pl = [f'≥30% KH về 95%, còn lại TB7×{n_con}', f'Chọn về 95%: {sum(x["in"] for x in gg)}/{len(gg)}']
            else:
                pl = [f'TB7×{n_con}']
            h += (f'<div style="background:{bg};border-color:{vien};color:{chu}"><h4>{nhan}</h4><h3>{len(gg)} KH</h3>'
                  f'<b>DS/CT:</b> {vp(sum(x["a0"] for x in gg) / t_ * 100)} → <b>{vp(sum(x["sau"] for x in gg) / t_ * 100)}</b><br>'
                  f'<b>Đạt HV:</b> {sum(x["dat0"] for x in gg)} → <b>{sum(x["dat"] for x in gg)}</b><br>'
                  f'<b>DS plan thêm:</b> {_trm(them)} tr<br>'
                  f'<b>Plan:</b> {render._esc(pl[0])}' + ''.join(f'<br>{render._esc(p)}' for p in pl[1:]) + '</div>')
        h += '</div>'
        ds = sorted((x for x in g if x['in']), key=lambda x: ('bcd'.index(x['k']), -x['ps'], -x['plan']))
        for x in ds:  # DS KH khoá cứng theo ngày chốt, nhưng số DS cập nhật tới đầu ngày hôm nay (Tân chốt 30/12/2026)
            x['dn0'] = x['as']  # DS MTD đơn trước hôm nay
            x['pn0'] = _p1(x['dn0'], x['t'])
            x['con'] = max(0, x['plan'] - (x['dn0'] - x['a0']))  # plan gốc trừ phần đã bán từ ngày chốt
            x['sau2'] = x['dn0'] + x['con']
            x['ps2'] = _p1(x['sau2'], x['t'])
        h += f'<div class="sec">2. Danh sách KH trong plan ({len(ds)} KH · DS plan còn thêm {vn(round(sum(x["con"] for x in ds)))}đ)</div>'
        cot = ['STT', 'Mã KH', 'Tên KH', 'Nhóm', 'CT nền', f'DS MTD<br>tới {nay - dt.timedelta(days=1):%d/%m}', '%', 'DS plan<br>còn thêm', 'DS sau plan', '% sau plan', 'Đạt HV']
        if chieu:
            h += ('<table><tr>' + ''.join(f'<th rowspan=2>{x}</th>' for x in cot)
                  + f'<th class="d" colspan=4>THỰC HIỆN NGÀY {nay:%d/%m} (tới {moc:%H:%M})</th><th class="cp" rowspan=2>Dư địa Cap<br>còn lại</th></tr><tr>'
                  + ''.join(f'<th class="d">{x}</th>' for x in ('DS ngày', 'DS MTD', '% MTD', 'Check Đạt/Rớt')) + '</tr>')
        else:
            h += '<table><tr>' + ''.join(f'<th>{x}</th>' for x in cot) + '<th class="cp">Dư địa Cap<br>còn lại</th></tr>'
        for i, x in enumerate(ds):
            nb, nv_, nc = next((bg, vien, chu) for k, _n, bg, vien, chu in PLAN_NHOM if k == x['k'])
            b1, c1 = _mau_p(x['pn0'])
            b2, c2 = _mau_p(x['ps2'])
            da = _dat(x, 'as') and not x['dat0']  # lên Đạt HV sau ngày chốt plan
            h += (f'<tr class="{"e" if i % 2 else ""}">' + td(i + 1) + td(x['ma']) + td(x['ten'], 'n')
                  + f'<td style="background:{nb};color:{nc};font-weight:700">{nhan_nhom(x["k"])}</td>'
                  + td(vn(x['t']), 'r') + td(vn(x['dn0']), 'r') + td(vp(x['pn0']), 'p', f'background:{b1};color:{c1}')
                  + td(vn(round(x['con'])), 'r b', 'color:#c53030;background:#fff5f5')
                  + td(vn(round(x['sau2'])), 'r') + td(vp(x['ps2']), 'p', f'background:{b2};color:{c2}')
                  + (td('✅ Đã đạt', 'ok', 'background:#c6f6d5') if da else
                     td('✅' if x['dat'] else f'❌ Thiếu Cap {vn(x["thieu"])}' if x['thieu'] else '❌ NV2', 'ok' if x['dat'] else 'x')))
            if chieu:
                dn = round(ds_hn.get(x['ma'], 0))
                b3, c3 = _mau_p(_p1(x['a1'], x['t']))
                h += (td(vn(dn) if dn else '–', 'r b', 'color:#2c875a') + td(vn(x['a1']), 'r b')
                      + td(vp(_p1(x['a1'], x['t'])), 'p', f'background:{b3};color:{c3}')  # % MTD = DS MTD (gồm ĐH hôm nay) ÷ CT nền (Tân chốt 29/12/2026)
                      + _check(x, dn, nay))
            h += td(vn(x['cap1']) if x['cap1'] is not None else '–', 'r b', 'background:#fffaf0;color:#9c4221') + '</tr>'
        T0, A0, S0 = sum(x['t'] for x in ds), sum(x['dn0'] for x in ds), round(sum(x['sau2'] for x in ds))
        nda = sum(_dat(x, 'as') and not x['dat0'] for x in ds)
        h += ('<tr class="t">' + td(f'TỔNG {len(ds)} KH plan', 'l', span=4) + td(vn(T0), 'r') + td(vn(A0), 'r') + td(vp(_p1(A0, T0)))
              + td(vn(round(sum(x['con'] for x in ds))), 'r') + td(vn(S0), 'r') + td(vp(_p1(S0, T0)))
              + td(f'{sum(x["dat"] or _dat(x, "as") for x in ds)}' + (f' ({nda} đã đạt)' if nda else '')))
        if chieu:
            h += (td(vn(sum(ds_hn.get(x['ma'], 0) for x in ds)), 'r') + td(vn(sum(x['a1'] for x in ds)), 'r') + td(vp(_p1(sum(x['a1'] for x in ds), T0)))
                  + td(f'{sum(_dat(x, "a1") for x in ds)} đạt · {sum(_dat(x, "a1") and not _dat(x, "as") for x in ds)} đạt ngày {nay:%d/%m}'))
        h += td(vn(sum(x['cap1'] or 0 for x in ds)), 'r') + '</tr></table>'
        note = (f'Danh sách KH giữ nguyên theo plan chốt {bd:%d/%m}; DS MTD cập nhật theo ĐH tới hết {nay - dt.timedelta(days=1):%d/%m}, DS plan còn thêm = plan gốc − phần đã bán từ {bd:%d/%m}, ✅ Đã đạt = lên Đạt HV sau ngày chốt plan · Nhóm ≥105% và <50% không đưa vào danh sách, dự báo theo TB 7 ngày × {n_con} · DS HV tính theo Tổng tiền (sau CK) · '
                f'Nguồn {n_con} ngày tính theo Sell Out (Thành tiền trước CK) · Dư địa Cap còn lại (tính tới giờ data) = Σ từng SKU có CT: số thùng còn bán được tới Cap × giá thùng, Cap = max(CT × % Cap, Sàn), 247 = 100% CT · ❌ Thiếu Cap X = bán hết dư địa Cap vẫn còn thiếu X đ mới tới 95% (phần thiếu vượt Cap, không tính)'
                + ('' if co_cap else ' · CHƯA CÓ FILE CAP TRẦN → không giới hạn theo Cap')
                + (f' · Thực hiện ngày: ĐH tạo hôm nay {nay:%d/%m} (bỏ hủy) · Check Đạt/Rớt: "Đạt ngày {nay:%d/%m}" = nhờ ĐH hôm nay mới lên ≥95%; "Tăng x%" = ĐH hôm nay kéo thêm x% nhưng chưa tới 95%' if chieu else ''))
        out.append(page(c, f'PLAN HV & SELL OUT {tm} — {n.upper()}', sub, f'<style>{PLAN_CSS}</style>' + h, note))
        them = sum(_dat(x, 'a1') for x in g) - dat0  # HV đạt thêm từ lúc chốt plan (cộng dồn)
        cap_ = (f'Plan HV - SO - {n}\n• SO ngày: {_trm(th)}/{_trm(kh)}/{round(th / kh * 100) if kh else 0}%\n'
                f'• HV đạt: {"+" if them >= 0 else ""}{them}')  # chú thích ảnh (Tân chốt 29/12/2026)
        c.trang.append(cap_)
    return out


def _dat(x, k):
    return bool(x['t'] and x[k] >= x['t'] * .95 - .5 and x['nv2'])


def _check(x, dn, nay):
    """Cột 'Check Đạt/Rớt' (Tân chốt 29/12/2026): đạt sẵn · đạt nhờ ĐH ngày gửi · tăng bao nhiêu % nhưng chưa tới 95% · rớt."""
    p = vp(_p1(x['a1'], x['t']))
    tang = vp(dn / x['t'] * 100) if x['t'] and dn else ''
    if _dat(x, 'a1'):
        return td(f'✅ Đạt ngày {nay:%d/%m}', 'ok') if not _dat(x, 'as') else td('✅ Đạt', 'ok')
    if _dat(x, 'as'):
        return td(f'❌ Rớt ({p})', 'b', 'color:#c53030')
    if not x['nv2'] and x['t'] and x['a1'] >= x['t'] * .95:
        return td(f'⚠️ DS {p}, thiếu NV2', 'b', 'color:#b7791f')
    return td(f'⬆️ Tăng {tang} → {p}' if tang else f'❌ {p}', 'b', 'color:#dd6b20' if tang else 'color:#c53030')


def nhan_nhom(k):
    return {'a': '≥105%', 'b': '95–105%', 'c': '70–95%', 'd': '50–70%', 'e': '<50%'}[k]


def _trm(x):
    return f'{x / 1e6:.1f}'.replace('.', ',')


# ---------- mọi báo cáo khác: chỉ lấy bảng theo NV, cùng 1 khuôn (Tân chốt 16/12/2026, theo ảnh KPI lương 2, 3, 4, 7, 8) ----------
KPI8 = {'TURNOVER': ('TURNOVER — TỔNG DOANH SỐ BÁN RA', 'đồng'), 'PC_BT': ('PC BT — SỐ ĐƠN HÀNG ≥1 LINE (KÊNH OFF)', 'đơn'), 'LPPC': ('LPPC — BÌNH QUÂN LINE/PC (TRỪ MEAT & BEER)', 'line/PC'),
        'ASO_ALL': ('ASO_ALL — BAO PHỦ TỔNG SP MASAN (OFF & ON)', 'KH'), 'ASO_FOCUS': ('ASO FOCUS TRẬN XANH', 'KH'), 'ASO_FOCUS_2': ('ASO FOCUS TRẬN VÀNG', 'KH'),
        'PC_ON': ('PC_ON — ĐƠN HÀNG ≥1 LINE MOQ (KÊNH ON)', 'đơn'), 'LPPC_MEAT': ('LPPC_MEAT — BÌNH QUÂN LINE/PC (PROCESSED MEATS)', 'line/PC')}
CHON = {'SUMMARY': 2, 'PERFORMANCE': 2, 'MBS_BRAND': 2, 'WEEKLY_PREVIEW': 9}  # số bảng theo NV gửi đi; còn lại 1 bảng
TRONG_NGAY = ('SUMMARY', 'VISIT', 'PERFORMANCE', 'MUC_TIEU_NGAY')
NHOM_MAU = (BLUE, '#2c7a7b', GOLD, '#6b46c1', '#c53030', GREEN)


def _o(c):
    return ' '.join(str((c or {}).get('x') if (c or {}).get('x') is not None else '').split())


def so_vn(s, le=None):
    """Số trong ô App.py → kiểu Việt: '48.1%' → '48,1%', '2903' → '2.903', '46.314.895.7' → '46.314.896', '1.92' → '1,92'. le: số chữ số lẻ bắt buộc."""
    m = re.fullmatch(r'([+-]?)(\d[\d.,]*)(\s?%)?', s)
    if not m:
        return s
    d, v, pt = m[1], m[2], m[3] or ''
    if re.fullmatch(r'\d{1,3}(\.\d{3})+\.\d{1,2}', v):  # nghìn kiểu Việt dính số lẻ kiểu Anh
        a, _, b = v.rpartition('.')
        return d + vn(round(float(a.replace('.', '') + '.' + b)))
    if re.fullmatch(r'\d{1,3}([.,]\d{3})+', v) and not pt:
        return d + v.replace(',', '.')
    if not re.fullmatch(r'\d+([.,]\d+)?', v):
        return s
    x = float(v.replace(',', '.'))
    n = len(re.split('[.,]', v)[1]) if re.search('[.,]', v) else 0
    n = min(n, 1) if pt else n if le is None else le
    return d + f'{x:,.{n}f}'.replace(',', '_').replace('.', ',').replace('_', '.') + pt.strip()


def bang_nv(items):
    """Các bảng theo NV (có cột Tên NVBH, không phải danh sách KH / đơn) kèm tiêu đề đứng ngay trước."""
    ra, dau = [], ''

    def di(its):
        nonlocal dau
        for x in its:
            if x['t'] == 'h':
                dau = ''.join(str(r.get('x') or '') for r in x.get('r') or [])
            elif x['t'] == 'tbl' and x.get('b'):
                h = [_o(c) for r in x['h'] for c in r]
                if any(n.upper().startswith('TÊN NV') for n in h) and not any(re.match('Mã KH|Mã CH|Tên KH|Tên CH|Outlet', n, re.I) for n in h) and sum(_o(r[0]).isdigit() for r in x['b']) == len([r for r in x['b'] if _o(r[0]).isdigit()]) > 0:
                    ra.append((dau, x))
                    dau = ''
            if x.get('ch') and x['t'] != 'exp':
                di(x['ch'])
    di(items)
    return ra


def chung(c, rep, items):
    """→ [HTML từng ảnh] theo khuôn chung; [] nếu báo cáo không có bảng theo NV."""
    xep.xep(items)  # % thấp → cao
    code, bang = rep['code'], bang_nv(items)
    bang = [b for b in bang if 'CHI TIẾT THEO NV' in b[0]] or bang if code == 'MUC_TIEU_NGAY' else bang[:CHON.get(code, 1)]
    if not bang:
        return []
    lp, luong = code in ('LPPC', 'LPPC_MEAT'), code in KPI8
    tg, a, b = c.timegone()
    T, ngay = f'T{c.d.month}', f'{c.d:%d/%m}'
    doi = {'Chỉ Tiêu KPI': 'Chỉ tiêu' if lp else 'CT', 'Chỉ Tiêu': 'CT', 'Chỉ Tiêu Doanh Số': 'CT doanh số', 'Thực Hiện Ngày': f'TH ngày {ngay}', 'Thực Hiện': f'TH ngày {ngay}', 'TH Ngày': 'TH ngày', 'MTD': 'LPPC MTD' if lp else 'MTD',
           '% MTD': '% so CT' if lp else '% MTD', 'Doanh Số MTD': 'DS MTD', 'Bình quân ngày': 'BQ ngày cần', 'BQ Ngày': 'BQ ngày'}
    so = re.match(r'(\d+)\. *', rep['name'])
    ten = re.sub(r'^\d+\. *|[^\w\s()≥<>/&.,:+·–-]', '', rep['name']).strip()
    if luong:
        tit = f"KPI LƯƠNG {list(KPI8).index(code) + 1}/8 · {KPI8[code][0]}"
        m = re.search(r'\(([^()]*)\)\s*$', rep['name'])
        tit += f' — {m[1].upper()}' if m and code.startswith('ASO_FOCUS') else ''
    else:
        tit = ten.upper() + (f' — NGÀY {c.d:%d/%m/%Y}' if code in TRONG_NGAY else f' — {T}/{c.d.year}')
    htm, bang = [], [('' if d.upper().startswith('BÁO CÁO') else d, t) for d, t in bang]
    c.nx = ''
    for dau, t in bang:
        hang, h = t['h'], '<table>'
        hai, k = len(hang) > 1, 0
        for i, r in enumerate(hang):
            h += '<tr>'
            for q in r:
                x, st = _o(q), ''
                if hai and i == 0 and (q.get('cs') or 1) > 1:
                    st, k, x = f' style="background:{NHOM_MAU[k % len(NHOM_MAU)]}"', k + 1, x.upper()
                h += '<th' + ''.join(f' {n}={int(q[s])}' for s, n in (('cs', 'colspan'), ('rs', 'rowspan')) if q.get(s)) + f'{st}>{render._esc(doi.get(x, x))}</th>'
            h += '</tr>'
        duoi = iter(hang[-1]) if hai else None  # tên cột thật của từng ô trong bảng (tiêu đề 2 tầng: ô gộp cột lấy tên ở tầng dưới)
        cuoi = [_o(next(duoi, None)) if (q.get('cs') or 1) > 1 else _o(q) for q in hang[0] for _ in range(int(q.get('cs') or 1))]
        tong = [r for r in t['b'] if not _o(r[0]).isdigit()]
        than = [r for r in t['b'] if _o(r[0]).isdigit()]
        ss = next((re.sub(r'\s*total.*$', '', _o(r[1]), flags=re.I).strip() for r in tong if re.match('SS ', _o(r[1]))), '')
        if ss:
            c.ss = ss
            render.SS = ss.upper()
        if luong:
            p = next((i for i, n in enumerate(cuoi) if n == '% MTD'), None)
            than.sort(key=lambda r: pct(_o(r[p])))
            c.nx = 'Bottom 3 (% MTD):\n' + '\n'.join(f'• {_o(r[1])}: {so_vn(_o(r[p]))}' for r in than[:3]) if len(than) > 3 else ''
        for i, r in enumerate(than + tong[-1:]):
            last = i >= len(than)
            h += f'<tr class="{"t" if last else "e" if i % 2 else ""}">' + td('' if last else i + 1) + td(('TỔNG SS ' + (c.ss or 'Tân').split()[-1].upper()) if last else _o(r[1]), 'n')
            for j, q in enumerate(r[2:], 2):
                x = _o(q)
                if x.endswith('%'):
                    y = so_vn(x)
                    if last:
                        h += td(y, 'b')
                    elif luong:
                        h += tp(pct(x), 100 if lp else tg, txt=y)
                    else:
                        bg, fg = q.get('bg'), q.get('fg')
                        h += td(y, 'b', f'background:{render._c(bg)};color:{render._c(fg)}' if render._c(bg) and render._c(fg) else '')
                else:
                    h += td(so_vn(x, 2 if lp and j > 2 or _o(hang[-1][j - len(r)] if len(hang[-1]) >= len(r) - j else None).startswith('LPPC') and '%' not in x and re.search('[.,]', x) else None), 'r') if re.fullmatch(r'[+-]?[\d.,]+', x) else td(x)
            h += '</tr>'
        htm.append((re.sub(r'[^\w\s()≥<>/&.,:+·–—%÷\[\]-]', '', dau).strip() if len(bang) > 1 else '', h + '</table>'))
    ngd = f'Số ngày {ngay}' if code in TRONG_NGAY else f'Lũy kế {T} {c.den().lower()}'
    sub = (f'Nguồn: {"KPI " + so[1] if so else "Tracking thưởng"} trên App · {ngd} · Tiến độ {vp(tg)} ({a}/{b}) · Data lúc {c.sync}'
           + (f' · Đơn vị: {KPI8[code][1]}' if luong else '') + (f' · % so chỉ tiêu {so_vn(_o(bang[0][1]["b"][0][2]))}' if lp else ''))
    ghi = (f'Màu %: tím ≥100% · xanh ≥ {"chỉ tiêu" if lp else "tiến độ"} · vàng ≥80% {"chỉ tiêu" if lp else "tiến độ"} · đỏ thấp hơn ({"LPPC so chỉ tiêu" if lp else f"so tiến độ {vp(tg)}"}). NV xếp % thấp → cao.'
           if luong else 'Màu % theo App.')
    moi = 3 if code == 'WEEKLY_PREVIEW' else 1
    cum = [htm[i:i + moi] for i in range(0, len(htm), moi)]
    return [page(c, tit + (f' — {i + 1}/{len(cum)}' if len(cum) > 1 else ''), sub, ''.join((f'<div class="ti" style="font-size:17px;margin-bottom:8px">{render._esc(d)}</div>' if d else '') + h for d, h in g), ghi) for i, g in enumerate(cum)]




# ---------- THN Kế hoạch chốt Sell Out ngày (Tân chốt 30/12/2026) ----------
# Danh sách KH chốt chính + Backup của từng NV khoá cứng trong ke_hoach_chot.json (chép từ bộ ảnh "KẾ HOẠCH CHỐT 31/12" Tân gửi).
# Bot chỉ thêm phần thực hiện: THN (Thành tiền trước CK, đơn tạo trong ngày chốt, bỏ hủy), DS MTD & % MTD/CT (HV = Actual ÷ Target như cột % DS HV; KH lẻ không có CT).
KH_CHOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ke_hoach_chot.json')
THN_CSS = ('th.d{background:#2c875a}td.g{color:#22543d;background:#c6f6d5;font-weight:800}td.o{color:#b7791f;background:#fffaf0;font-weight:800}'
           'td.z{color:#c53030;font-weight:800}td.c{color:#c53030;background:#fffaf0;font-weight:800;font-size:17px}td.nt{text-align:left;font-size:13px}td.nt.r{color:#c53030;font-weight:700}'
           'td.vt{background:#c6f6d5;font-weight:800}tr.t td{background:#1b365d;color:#fff;font-weight:800}')


def _so(s):
    """'1.428,4' / '2,4' / '–' → số (triệu) hoặc None."""
    s = str(s).replace('%', '').replace('tr', '').strip()
    if s in ('', '–', '-'):
        return None
    return float(s.replace('.', '').replace(',', '.'))


def _hoa(s):
    import unicodedata
    return unicodedata.normalize('NFC', str(s)).strip().upper()


def _tr1(x):
    return f'{x / 1e6:,.1f}'.replace(',', ' ').replace('.', ',').replace(' ', '.')


def thn_chot(c):
    """Mỗi NV 1 ảnh: KH chốt chính + Backup như kế hoạch đã chốt, thêm THN · DS MTD · % MTD/CT; ảnh cuối = tổng team."""
    import pandas as pd
    with open(KH_CHOT, encoding='utf-8') as f:
        kh = json.load(f)
    nd = dt.date.fromisoformat(kh['ngay'])
    o = _don(c)
    o = o.assign(ma=o['Mã CH'].map(_ma), so=pd.to_numeric(o['Thành tiền trước CK'], errors='coerce').fillna(0.0), nv=o['Tên NVBH'].astype(str).str.strip())
    on = o[o['_ng'] == nd]
    thn = on.groupby('ma')['so'].sum().to_dict()
    thn_nv = {_hoa(k): v for k, v in on.groupby('nv')['so'].sum().items()}
    so_mtd = o.groupby('ma')['so'].sum().to_dict()
    moc = pd.to_datetime(on['Ngày tạo đơn hàng'], dayfirst=True, errors='coerce').max() if len(on) else None
    heads, rows = grab(c.items('MBS_BRAND'), 'Outlet Code', 'Actual', 'Target')
    hv = {}
    for r in rows:
        r = dict(zip(heads, r))
        hv[_ma(r['Outlet Code'])] = (num(r['Actual']), num(r['Target']))
    _, rt = grab(c.items('TURNOVER'), 'Tên NVBH', 'Chỉ Tiêu Doanh Số', 'Doanh Số MTD')
    body, tot = split_total(rt)
    if not c.ss:
        set_ss(c, tot)
    to = {_hoa(r[1]): (num(r[2]), num(r[4])) for r in body}  # NV → (CT, DS MTD) theo TURNOVER
    tg = (f'tới {moc:%H:%M} {nd:%d/%m}' if moc is not None and not pd.isna(moc) else f'ngày {nd:%d/%m} chưa có đơn')
    ten = f'{nd:%d/%m}'
    c.trang, out = [], []

    def cot_th(x):
        """3 ô thực hiện của 1 KH."""
        ma, chot = str(x['ma']), (_so(x['chot']) or 0) * 1e6
        t = thn.get(ma, 0)
        cls = 'g' if t and t >= chot - 5e4 else 'o' if t > 0 else 'z'
        h = td(_tr1(t) if t else '–', f'r {cls}')
        if ma in hv and hv[ma][1]:
            a, tt = hv[ma]
            b, cc = _mau_p(_p1(a, tt))
            h += td(_tr1(a), 'r b') + td(vp(_p1(a, tt)), 'p', f'background:{b};color:{cc}')
        else:
            m = so_mtd.get(ma, 0)
            h += td(_tr1(m) if m else '–', 'r b') + td('–', 'p')
        return h, t, chot

    def bang(ds, chinh, tong=''):
        cot = ['STT', 'Mã KH', 'Tên KH', 'Nhóm', 'Thứ VT', '% DS HV', 'Cap còn (tr)', 'Đơn TB (tr)', 'CHỐT (tr)'] + (['Lũy kế (tr)'] if chinh else [])
        h = ('<table><tr>' + ''.join(f'<th rowspan=2>{x}</th>' for x in cot)
             + f'<th class="d" colspan=3>THỰC HIỆN {ten} ({tg})</th><th rowspan=2>Ghi chú</th></tr><tr>'
             + ''.join(f'<th class="d">{x}</th>' for x in (f'THN {ten} (tr)', 'DS MTD (tr)', '% MTD/CT')) + '</tr>')
        st = sc = 0
        co = 0
        for i, x in enumerate(ds):
            nh = x['nhom']
            nb = '#fed7d7' if '<95' in nh else '#c6f6d5' if 'đạt' in nh else '#ebf8ff'
            th_, t, chot = cot_th(x)
            st, sc, co = st + t, sc + chot, co + (t > 0)
            vt = 'b vt' if '5' in str(x['thu']) else 'b'  # T2–T5 = tuyến thứ 2 & thứ 5 (ô MCP 25)
            h += (f'<tr class="{"e" if i % 2 else ""}">' + td(x['stt']) + td(x['ma']) + td(x['ten'], 'n')
                  + f'<td style="background:{nb};font-weight:700">{render._esc(nh)}</td>' + td(x['thu'], vt) + td(x['pct'])
                  + td(x['cap'], 'r') + td(x['tb'], 'r') + td(x['chot'], 'r c') + (td(x.get('luy', ''), 'r') if chinh else '')
                  + th_ + td(x['note'], 'nt' + (' r' if '⚠' in x['note'] else '')) + '</tr>')
        n = len(cot)
        h += ('<tr class="t">' + td(f'TỔNG {len(ds)} KH · {co} KH có đơn', 'l', span=n - 1 - (1 if chinh else 0))
              + td(tong.replace(' tr', '') or _tr1(sc), 'r') + (td('', '') if chinh else '') + td(_tr1(st), 'r') + td(f'{round(st / sc * 100) if sc else 0}% CHỐT', '', span=2) + td('') + '</tr></table>')
        return h, st, sc, co

    tom = {}
    for p in kh['nv']:
        n = _hoa(p['nv'])
        ti = p['tiles']
        h_c, st1, sc1, co1 = bang(p['chinh'], True, ti['ke_hoach']) if p['chinh'] else ('', 0, 0, 0)
        h_b, st2, sc2, co2 = bang(p['backup'], False, ti['backup']) if p['backup'] else ('', 0, 0, 0)
        ct, mtd = to.get(n, (0, 0))
        tn = thn_nv.get(n, 0)
        can = (_so(ti['can_chot']) or 0) * 1e6
        tom[n] = (tn, ct, mtd, st1 + st2)
        tiles = [('Hiện tại (lúc chốt)', ti['hien_tai_pct'], ti['hien_tai_sub'], '#edf2f7'), ('Mục tiêu', ti['muc_tieu'], ti['muc_tieu_sub'], '#bee3f8'),
                 (f'Cần chốt {ten}', ti['can_chot'], f'Kế hoạch chính {ti["ke_hoach"]} · Backup {ti["backup"]}', '#feebc8'),
                 (f'THN {ten} cả NV', f'{_tr1(tn)} tr', f'{round(tn / can * 100) if can else 0}% Cần chốt · KH plan {_tr1(st1 + st2)} tr', '#c6f6d5'),
                 ('MTD hiện tại', vp(_p1(mtd, ct)), f'{_tr1(mtd)} / {_tr1(ct)} tr', '#fefcbf')]
        h = '<div class="tl">' + ''.join(f'<div style="background:{bg}">{a}<b>{render._esc(b)}</b><i>{render._esc(i)}</i></div>' for a, b, i, bg in tiles) + '</div>'
        h += f'<div class="sec">1. KH chốt chính ({len(p["chinh"])} KH · {ti["ke_hoach"]}) · THN {_tr1(st1)} tr · {co1} KH có đơn</div>' + h_c
        h += f'<div class="sec">2. Backup nếu KH rủi ro không nhập hàng ({len(p["backup"])} KH · {ti["backup"]}) · THN {_tr1(st2)} tr</div>'
        h += h_b or f'<div class="wa">{render._esc(p.get("backup_msg") or "Không có KH backup")}</div>'
        sub = f'Kế hoạch chốt theo data {kh["sync"]} · THN = Thành tiền trước CK đơn tạo {ten} (bỏ hủy) · DS MTD & % MTD/CT: HV theo Actual ÷ CT nền, KH lẻ theo Thành tiền trước CK · Data lúc {c.sync}'
        note = ('Danh sách KH giữ nguyên như kế hoạch chốt · THN xanh = đủ CHỐT, cam = có đơn chưa đủ, đỏ "–" = chưa có đơn · Thứ VT tô xanh = tuyến T5 ngày chốt · '
                'Cột Nhóm, % DS HV, Cap còn, Đơn TB, CHỐT, Lũy kế, Ghi chú là số lúc chốt kế hoạch')
        out.append(page(c, f'THN KẾ HOẠCH CHỐT {ten} — {n}', sub, f'<style>{PLAN_CSS}{THN_CSS}</style>' + h, note))
        c.trang.append(f'THN Kế hoạch chốt {ten} - {p["nv"].strip().title()}\n• THN KH plan: {_tr1(st1 + st2)}/{_tr1(can)} tr ({round((st1 + st2) / can * 100) if can else 0}%)\n'
                       f'• THN cả NV: {_tr1(tn)} tr · MTD {vp(_p1(mtd, ct))}\n• KH chốt chính có đơn: {co1}/{len(p["chinh"])}')
    t = kh.get('team')
    if t:
        cot = ['STT', 'NV', 'CT T12', 'DS lúc chốt', '% lúc chốt', 'Mục tiêu', 'Cần chốt', 'KH chốt chính', 'DS kế hoạch', 'KH Backup', 'DS Backup']
        h = ('<table><tr>' + ''.join(f'<th rowspan=2>{x}</th>' for x in cot) + f'<th class="d" colspan=5>THỰC HIỆN {ten} ({tg})</th></tr><tr>'
             + ''.join(f'<th class="d">{x}</th>' for x in ('THN KH plan', 'THN cả NV', '% THN/Cần chốt', 'DS MTD', '% MTD/CT')) + '</tr>')
        S = [0, 0, 0, 0, 0]
        for i, r in enumerate(t['rows']):
            n = _hoa(r['nv'])
            tn, ct, mtd, sp = tom.get(n, (0, 0, 0, 0))
            can = (_so(r['can']) or 0) * 1e6
            S = [S[0] + sp, S[1] + tn, S[2] + can, S[3] + mtd, S[4] + ct]
            b, cc = _mau_p(_p1(mtd, ct))
            pc = round(tn / can * 100) if can else 0
            h += (f'<tr class="{"e" if i % 2 else ""}">' + td(r['stt']) + td(r['nv'], 'n') + td(r['ct'], 'r') + td(r['ds'], 'r') + td(r['pct'])
                  + td(r['mt'], 'b') + td(r['can'], 'r c') + td(r['kh_chinh']) + td(r['ds_kh'], 'r') + td(r['kh_bk']) + td(r['ds_bk'], 'r')
                  + td(_tr1(sp), 'r b') + td(_tr1(tn), 'r b') + td(f'{pc}%', 'g' if pc >= 100 else 'o' if pc > 0 else 'z')
                  + td(_tr1(mtd), 'r b') + td(vp(_p1(mtd, ct)), 'p', f'background:{b};color:{cc}') + '</tr>')
        g = t.get('tong', {})
        h += ('<tr class="t">' + td('', '') + td('TỔNG TEAM', 'l') + td(g.get('ct', ''), 'r') + td(g.get('ds', ''), 'r') + td(g.get('pct', '')) + td(g.get('mt', ''))
              + td(g.get('can', ''), 'r') + td(g.get('kh_chinh', '')) + td(g.get('ds_kh', ''), 'r') + td(g.get('kh_bk', '')) + td(g.get('ds_bk', ''), 'r')
              + td(_tr1(S[0]), 'r') + td(_tr1(S[1]), 'r') + td(f'{round(S[1] / S[2] * 100) if S[2] else 0}%') + td(_tr1(S[3]), 'r') + td(vp(_p1(S[3], S[4]))) + '</tr></table>')
        sub = f'Kế hoạch chốt theo data {kh["sync"]} · THN = Thành tiền trước CK đơn tạo {ten} (bỏ hủy) · DS MTD & % MTD/CT theo TURNOVER · Data lúc {c.sync}'
        out.append(page(c, f'THN KẾ HOẠCH CHỐT SELL OUT {ten} — TEAM', sub, f'<style>{PLAN_CSS}{THN_CSS}</style>' + h,
                        'Cột CT T12 → DS Backup là số lúc chốt kế hoạch · THN KH plan = THN các KH trong danh sách chốt chính + backup · THN cả NV = mọi đơn của NV ngày chốt · ĐVT: triệu đ'))
        c.trang.append(f'THN Kế hoạch chốt Sell Out {ten} - Team\n• THN: {_tr1(S[1])}/{_tr1(S[2])} tr ({round(S[1] / S[2] * 100) if S[2] else 0}%)\n• MTD team: {vp(_p1(S[3], S[4]))}')
    return out


MAKE = {'TO': turnover, 'ASO': aso, 'COMBO': combo, 'HV': hoi_vien, 'CAP': cap_tran, 'PLAN': plan_hv, 'THN': thn_chot}
