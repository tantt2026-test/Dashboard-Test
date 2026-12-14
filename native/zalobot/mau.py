"""4 báo cáo theo mẫu ảnh Tân chốt 14/12/2026: Turnover · ASO Focus Xanh & Vàng · ĐH Combo · DS Hội viên theo tuyến.

Số lấy từ chính bảng báo cáo của App.py (KPI 1, 5, 6, 10, 13) → giống app. Riêng cột 'TH hôm nay' và 'Viếng thăm' của
DS Hội viên đọc thẳng DanhSachChiTietDonHang / DanhSachLichViengTham (app không có sẵn bảng này)."""
import datetime as dt
import os
import re

import render

KINDS = {'TO': 'Turnover', 'ASO': 'ASO Focus Trận Xanh & Trận Vàng', 'COMBO': 'ĐH Combo', 'HV': 'DS Hội viên theo tuyến hôm nay'}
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
.c b{display:block;font-size:20px;color:#0b4ea2}.nx{width:0;min-width:100%;margin-top:12px;border:1px solid #feb2b2;border-left:6px solid #e53e3e;background:#fff5f5;border-radius:6px;padding:9px 14px;font-size:15.5px;line-height:1.6}
.nx>b{color:#c53030}.nx i{font-style:normal;color:#c53030;font-weight:700}
.no{width:0;min-width:100%;color:#4a5568;font-size:12.5px;margin-top:9px;line-height:1.45}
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
    ss = c.ss.upper() or 'SS'
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div id="w"><div class="b">'
            f'<div class="hd">SƯ ĐOÀN HCM4 - TRUNG ĐOÀN 10<b>TRACKING KPI ĐDKD - TEAM {render._esc(ss)}</b></div>'
            f'<div class="ti">{render._esc(title)}</div><div class="su">{render._esc(sub)}</div>'
            + (f'<div class="wa">⚠️ {render._esc(c.warn)}</div>' if c.warn else '')
            + body + f'<div class="no">{render._esc(note)}</div></div></div>' + render.MEASURE)


def set_ss(c, tot):
    c.ss = re.sub(r'\s*total\s*$', '', tot[1], flags=re.I).strip()


def color_note(tg):
    return f'Màu % so timegone {vp(tg)}: tím ≥100% · xanh ≥{vp(tg)} · vàng ≥{vp(tg * .8)} · đỏ thấp hơn.'


def nhan_xet(c, groups):
    """Khung 'Bottom 3 NV có THN tệ nhất'. groups: [(tên nhóm, [(khoá xếp — nhỏ = tệ, tên NV, số liệu)], ghi chú)]."""
    h = ''
    for name, rows, extra in groups:
        worst = sorted(rows, key=lambda x: x[0])[:3]
        who = ' · '.join(f'{i + 1}. <i>{render._esc(n)}</i> ({render._esc(t)})' for i, (_, n, t) in enumerate(worst))
        h += f'<div>{"<b>" + render._esc(name) + ":</b> " if name else ""}{who}{". " + render._esc(extra) if extra else ""}</div>'
    return h and f'<div class="nx"><b>📉 NHẬN XÉT — BOTTOM 3 NV CÓ THN TỆ NHẤT (ngày {c.ngay_nx})</b>{h}</div>'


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
    return [page(c, f'BÁO CÁO TURNOVER — THÁNG {c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 1 trên App · Timegone {vp(tg)} ({a}/{b} ngày) · TH ngày = {c.d:%d/%m} · Đơn vị: đồng · Data lúc {c.sync}',
                 h + '</table>' + nhan_xet(c, [('', nx, 'CTN = chỉ tiêu tháng ÷ ' + str(b) + ' ngày làm việc')]), 'NV xếp % MTD thấp → cao. ' + color_note(tg))]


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
    return [page(c, f'ASO FOCUS TRẬN XANH & TRẬN VÀNG — THÁNG {c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 5 & 6 trên App · Timegone {vp(tg)} ({a}/{b} ngày) · THN = TH ngày {c.d:%d/%m} · Data lúc {c.sync}',
                 h + '</table>' + nhan_xet(c, [
                     (t, [((num(q[3]), pct(q[5])), q[1], f'THN {num(q[3])}, MTD {vp(pct(q[5]))}') for q in g], so_0([num(q[3]) for q in g], 'có THN = 0, cùng THN thì xếp theo % MTD thấp'))
                     for t, g in (('Trận Xanh', x), ('Trận Vàng', y))]),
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
    return [page(c, f'BÁO CÁO ĐƠN HÀNG COMBO OFF / ON — T{c.d:%m/%Y} (LŨY KẾ {c.den()})',
                 f'Nguồn: KPI 10 trên App · Tiến độ {vp(tg)} ({a}/{b} ngày) · PS ngày = ngày {c.d:%d/%m} · DS: nghìn đồng · Data lúc {c.sync}',
                 h + '</table>' + nhan_xet(c, nx), f'CT DS = chỉ tiêu DS combo của KH có tuyến ngày {c.d:%d/%m}, TH DS = DS combo phát sinh ngày {c.d:%d/%m} (như App). '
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


def don_hom_nay(c):
    """{Mã CH: DS sau CK các đơn tạo hôm nay, bỏ đơn hủy} — cùng cách App.py tính cột Actual."""
    import pandas as pd
    o = _raw(c, 'DanhSachChiTietDonHang', 'Mã CH')
    day = pd.to_datetime(o['Ngày tạo đơn hàng'], dayfirst=True, errors='coerce').dt.date
    o = o[(day == c.today) & ~o['Tình trạng đơn hàng'].astype(str).str.contains('hủy|huỷ', case=False)]
    return pd.to_numeric(o['Giá trị sau CK'], errors='coerce').fillna(0).groupby(o['Mã CH'].map(_ma)).sum().to_dict()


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


def hoi_vien(c):
    wd = c.today.weekday()
    if wd not in THU:
        raise KhongCoSo('Chủ nhật không có tuyến nên không có danh sách Hội viên.')
    heads, rows = grab(c.items('MBS_BRAND'), 'Outlet Code', 'Tên CH', 'Tên NVBH', 'Thứ VT', 'Member type', 'Actual', 'Target', 'DS 4 nhãn', 'Đạt nhiệm vụ', 'Brand Chưa mua')
    if not c.ss:
        set_ss(c, split_total(grab(c.items('TURNOVER'), 'Chỉ Tiêu Doanh Số', 'Doanh Số MTD')[1])[1])
    rows = [dict(zip(heads, r)) for r in rows]
    rows = [r for r in rows if r['Thứ VT'].strip() in THU[wd]]
    if not rows:
        raise KhongCoSo(f'Không có Hội viên nào trên tuyến Thứ {wd + 2}.')
    don, vt = don_hom_nay(c), vieng_tham(c)
    tg, a, b = c.timegone()
    for r in rows:
        r['t'], r['a'], r['d4'] = num(r['Target']), num(r['Actual']), num(r['DS 4 nhãn'])
        r['gap'] = max(0, round(r['t'] * .95) - r['a'])
        r['ma'] = _ma(r['Outlet Code'])
        r['nay'] = round(don.get(r['ma'], 0))
        r['vt'] = vt.get(r['ma']) or ('Chưa VT', '#718096', '')
        r['ok'] = r['Đạt nhiệm vụ'].strip() == 'Có'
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
    cards = [(f'Tổng HV tuyến Thứ {wd + 2}', len(rows)), ('VT có ĐH', cnt('dh')), ('VT không ĐH', cnt('ko')), ('Chưa VT', cnt('')),
             ('DS hôm nay (file ĐH)', vn(sum(r['nay'] for r in rows))), ('Còn thiếu đến 95%', vn(sum(r['gap'] for r in rows)))]
    if cnt('dang'):
        cards.insert(3, ('Đang VT', cnt('dang')))
    cards = '<div class="cs">' + ''.join(f'<div class="c">{x}<b>{y}</b></div>' for x, y in cards) + '</div>'
    co_don = sum(r['nay'] for r in rows) or cnt('dh') or cnt('ko')
    c.ngay_nx = f'{c.today:%d/%m}'
    if co_don:
        nx = nhan_xet(c, [('Toàn team', [((sum(r['nay'] for r in g) / (sum(r['t'] for r in g) or 1), -sum(r['gap'] for r in g)), n,
                                          f'TH {tr(sum(r["nay"] for r in g))} = {vp(sum(r["nay"] for r in g) / (sum(r["t"] for r in g) or 1) * 100)} target, {sum(r["nay"] > 0 for r in g)}/{len(g)} HV có đơn, {sum(r["vt"][2] == "" for r in g)} chưa VT')
                                         for n, g in nv.items()], 'Xếp theo TH hôm nay ÷ target HV trên tuyến')])
    else:  # đầu ngày chưa có đơn → xếp hạng THN vô nghĩa, nêu NV cần chạy nhất
        top = ' · '.join(f'{i + 1}. <i>{render._esc(n)}</i> (còn thiếu {tr(sum(r["gap"] for r in nv[n]))}, {len(nv[n])} HV)' for i, n in enumerate(order[:3]))
        nx = f'<div class="nx"><b>📌 NHẬN XÉT — Đầu ngày chưa có TH {c.today:%d/%m}. 3 NV còn thiếu nhiều nhất tới 95%:</b><div>{top}</div></div>'
    hd = f' style="background:{GREEN}"'
    th = ('<tr><th>STT</th><th>Mã CH</th><th>Tên CH</th><th>Thứ VT</th><th>Loại</th><th>Target</th><th>Actual MTD</th>'
          f'<th{hd}>TH hôm nay<br>{c.today:%d/%m}</th><th{hd}>Viếng thăm<br>{c.today:%d/%m}</th><th>% TH</th><th>Còn thiếu đến 95%</th><th>DS 4 nhãn</th><th>Nhiệm vụ</th><th>Brand chưa mua</th></tr>')
    out = []
    for i, ns in enumerate(pages):
        h, sub = cards + '<table>' + th, []
        for n in ns:
            g = sorted(nv[n], key=lambda r: -r['gap'])
            sub += g
            h += f'<tr class="g"><td colspan=14>{render._esc(n)} — {len(g)} HV · Target: {vn(sum(r["t"] for r in g))}</td></tr>'
            for j, r in enumerate(g):
                p = r['a'] / r['t'] * 100 if r['t'] else 0
                h += (f'<tr class="{"y" if not r["a"] else "e" if j % 2 else ""}">' + td(j + 1) + td(r['ma']) + td(r['Tên CH'], 'n') + td(r['Thứ VT'])
                      + td('Đại sứ' if 'DAISU' in r['Member type'].upper().replace(' ', '') else 'VIP') + td(vn(r['t']), 'r') + td(vn(r['a']), 'r b')
                      + td(vn(r['nay']) if r['nay'] else '–', 'r b', f'color:{GREEN}') + td(r['vt'][0], 'b', f'color:{r["vt"][1]}') + tp(p, tg, 95)
                      + td(vn(r['gap']), 'r b', 'color:#c53030') + td(vn(r['d4']), 'r') + td('Đạt' if r['ok'] else 'Chưa', 'b', 'color:' + ('#22863a' if r['ok'] else '#c53030'))
                      + td(r['Brand Chưa mua'], 'l') + '</tr>')
        t, ac = sum(r['t'] for r in sub), sum(r['a'] for r in sub)
        kd = lambda g: sum(r['vt'][2] == g for r in sub)  # noqa: E731
        h += ('<tr class="t">' + td(f'TỔNG {len(ns)} NV ({len(sub)} HV)', 'l', span=5) + td(vn(t), 'r') + td(vn(ac), 'r') + td(vn(sum(r['nay'] for r in sub)), 'r')
              + td(f'{kd("dh")} ĐH · {kd("ko")} KO') + td(vp(ac / t * 100 if t else 0)) + td(vn(sum(r['gap'] for r in sub)), 'r') + td(vn(sum(r['d4'] for r in sub)), 'r')
              + td(f'{sum(r["ok"] for r in sub)}/{len(sub)}') + td('') + '</tr></table>' + nx)
        trang = f' — Trang {i + 1}/{len(pages)}' if len(pages) > 1 else ''
        out.append(page(c, f'DANH SÁCH HỘI VIÊN TUYẾN THỨ {wd + 2} — NGÀY {c.today:%d/%m/%Y}{trang}',
                        f'Data lúc {c.sync} · Actual đến {"hết " if c.d < c.today else ""}{c.d:%d/%m} · Tiến độ {vp(tg)} ({a}/{b}) · DS sau CK, đã bỏ đơn hủy · Đơn vị: đồng', h,
                        'Dòng nền VÀNG = HV CHƯA MUA HÀNG trong tháng. Viếng thăm: ✓ Có ĐH · VT – KO ĐH (kèm lý do) · Đang VT · Chưa VT. TH hôm nay = đơn tạo trong ngày (bỏ hủy), '
                        f'gồm cả đơn chưa qua viếng thăm; có ĐH mà TH trống = Onetech ghi nhận có đơn nhưng file đơn hàng không thấy đơn trong ngày. Thẻ = toàn team. NV xếp theo tổng còn thiếu đến 95% (lớn → nhỏ). Màu % TH: tím ≥95% · xanh ≥{vp(tg)} · vàng ≥{vp(tg * .8)} · đỏ thấp hơn.'))
    return out


MAKE = {'TO': turnover, 'ASO': aso, 'COMBO': combo, 'HV': hoi_vien}
