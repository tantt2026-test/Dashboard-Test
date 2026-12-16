"""Bảng 'Hội viên × 1 nhãn / SP': chỉ tiêu nhãn, đã thực hiện, còn lại, số thùng bán thêm của từng hội viên. Khuôn ảnh Tân chốt 16/12/2026.
Chỉ tiêu, DS từng SP = phần hạn mức CV 561 của App.py (tab 🔍 TÌM KIẾM); Target, Actual, nhiệm vụ, Thứ VT = báo cáo Hội viên."""
import collections
import datetime as dt
import re

import loc
import mau
import query
import render

LOC = {'da_mua_chua_du': 'ĐÃ MUA {sp} CHƯA ĐỦ 100% CHỈ TIÊU', 'chua_mua': 'CHƯA MUA {sp}', 'chua_du': 'CÒN THIẾU CHỈ TIÊU {sp}', 'da_du': 'ĐÃ ĐỦ 100% CHỈ TIÊU {sp}', 'tat_ca': 'TIẾN ĐỘ CHỈ TIÊU {sp}'}
DONG = 36  # dòng tối đa mỗi ảnh
TOOL = {'name': 'hv_nhan', 'description': 'BẢNG MẪU CHUẨN cho mọi câu hỏi hội viên × một nhãn hàng / sản phẩm: ai đã mua mà chưa đủ chỉ tiêu, ai chưa mua, còn thiếu bao nhiêu tiền, cần nhập thêm bao nhiêu thùng (247, Omachi, Vinacafe, Kokomi, Nam Ngư, Chinsu…). '
        'Ưu tiên công cụ này hơn loc_data cho loại câu đó, rồi gui_anh mã kết quả. Mặc định tính các SP của nhãn có chỉ tiêu chính thức của Công ty; nhãn không có thì dùng chỉ tiêu App ước tính (kết quả ghi rõ).',
        'inputSchema': {'type': 'object', 'properties': {
            'nhan': {'type': 'string', 'description': 'tên nhãn đúng danh sách (vd "Wake up 247") hoặc tên SP; nhiều cái cách nhau dấu phẩy'},
            'loc': {'type': 'string', 'enum': list(LOC), 'description': 'da_mua_chua_du = đã mua nhưng dưới 100% chỉ tiêu; chua_mua = có chỉ tiêu mà chưa mua đồng nào; chua_du = mọi hội viên còn thiếu (gồm cả chưa mua; dùng cho “còn nhập thêm được”, “còn bán thêm được”, “còn thiếu”); da_du = đạt từ 100%; tat_ca = mọi hội viên có chỉ tiêu'},
            'tu_thung': {'type': 'integer', 'description': 'chỉ lấy khách còn phải nhập từ bao nhiêu thùng; bỏ trống = không giới hạn'},
            'nv': {'type': 'array', 'items': {'type': 'string'}, 'description': 'họ tên đầy đủ các NVBH; bỏ trống = cả team'},
            'thu': {'type': 'string', 'description': "chỉ khách đi tuyến thứ này: '2'..'7'"},
            'ca_uoc_tinh': {'type': 'boolean', 'description': 'true = tính cả các SP của nhãn chỉ có chỉ tiêu App ước tính'}}, 'required': ['nhan', 'loc'], 'additionalProperties': False}}


def chon_sp(c, nhan, uoc=False):
    """→ ([tên SP], True nếu là chỉ tiêu chính thức)"""
    ds = c.execute('SELECT DISTINCT sp, nhan, cty FROM hv_sp').fetchall()
    ra = []
    for x in [x.strip() for x in nhan.split(',') if x.strip()]:
        t = query.norm(x)
        w, lien = set(re.findall(r'\w+', t)), lambda v: re.sub(r'\W', '', query.norm(v))
        hit = [s for s in ds if query.norm(s[1]) == t] or [s for s in ds if query.norm(s[0]) == t] or [s for s in ds if w <= set(re.findall(r'\w+', query.norm(s[0])))] or [s for s in ds if len(lien(x)) > 3 and lien(x) in lien(s[1]) + '|' + lien(s[0])]
        if not hit:
            raise ValueError(f'không có SP hội viên nào tên "{x}". Nhãn đang có: ' + ', '.join(sorted({s[1] for s in ds if s[1]})))
        ra += hit
    cty = [s for s in ra if s[2]]
    return list(dict.fromkeys(s[0] for s in (cty if cty and not uoc else ra))), bool(cty) and not uoc


def gia_thung(ns, sps):
    """{tên SP: giá 1 thùng phổ biến nhất trên đơn tháng này (dòng bán nguyên thùng, không KM)}"""
    df, tbl = ns['df'], {c: v for c, v in ns['hv_moq_table']().items() if v[1] in sps}
    rx = {c: r for c, _m, r in ns['HV_KEY_SKUS'] if c in tbl}
    so = lambda x: float(x) if x == x and str(x).strip() not in ('', 'None') else 0.0  # noqa: E731
    ma, dem = {}, collections.defaultdict(collections.Counter)
    km = df['Hàng KM'] if 'Hàng KM' in df.columns else [''] * len(df)
    for n, b, l, v, k in zip(df['Tên sản phẩm'].astype(str), df['SL Chẵn'], df['SL lẻ'], df['Tổng tiền'], km):
        if n not in ma:
            ma[n] = next((c for c, r in rx.items() if re.search(r, n.lower())), None) or ns['_hv_moq_code'](n, tbl)
        if ma[n] and str(k).strip().upper() != 'Y' and so(b) > 0 and not so(l) and so(v) > 0:
            dem[tbl[ma[n]][1]][round(so(v) / so(b), -2)] += 1
    return {s: c.most_common(1)[0][0] for s, c in dem.items()}


def tinh(data, plan, file, nhan, loai='da_mua_chua_du', tu_thung=0, nv=None, thu='', uoc=False):
    day = plan['data_max_date']
    d = dt.date.fromisoformat(day)
    ns = data.ns(plan, d)
    c, hv = loc.dung(file)
    with loc._KHOA:
        sps, cty = chon_sp(c, nhan, uoc)
        q = ','.join('?' * len(sps))
        so = c.execute(f'SELECT ma, nv, sp, SUM(ct), SUM(ds) FROM hv_sp WHERE sp IN ({q}) GROUP BY ma, sp', sps).fetchall()
    gia = gia_thung(ns, sps)
    heads, rows = mau.grab(data.tim().doc(plan, 'MBS_BRAND', day), 'Outlet Code', 'Tên CH', 'Tên NVBH', 'Thứ VT', 'Actual', 'Target', 'Đạt nhiệm vụ')
    bc = {mau._ma(r['Outlet Code']): r for r in (dict(zip(heads, x)) for x in rows)}
    kh = {}
    for ma, n, sp, ct, ds in so:
        x = kh.setdefault(ma, {'ma': ma, 'nv': n, 'ct': 0, 'th': 0, 'gia': [0, 0]})
        x['ct'] += ct
        x['th'] += ds
        if sp in gia:  # giá thùng bình quân theo chỉ tiêu khi nhãn có nhiều SP
            x['gia'][0] += ct
            x['gia'][1] += ct / gia[sp]
    ra = []
    for x in kh.values():
        r = bc.get(x['ma'])
        if not r or x['ct'] <= 0 or nv and x['nv'] not in nv:
            continue
        x['con'] = max(0, x['ct'] - x['th'])
        ok = {'da_mua_chua_du': 0 < x['th'] < x['ct'], 'chua_mua': x['th'] <= 0, 'chua_du': x['con'] > 0, 'da_du': x['th'] >= x['ct'], 'tat_ca': True}[loai]
        t = re.sub(r'\D', '', r['Thứ VT'])
        g = x['gia'][0] / x['gia'][1] if x['gia'][1] else 0
        x['thung'] = int(x['con'] / g + 1e-6) if g else None
        if not ok or thu and str(thu) not in t or tu_thung and (x['thung'] or 0) < tu_thung:
            continue
        x.update(ten=r['Tên CH'], thu='–'.join('T' + k for k in t) or '–', tg=mau.num(r['Target']), ac=mau.num(r['Actual']))
        nv1, nv2 = x['tg'] > 0 and x['ac'] / x['tg'] >= .95, r['Đạt nhiệm vụ'].strip() == 'Có'
        x['tt'] = 'Đạt' if nv1 and nv2 else 'Thiếu ' + ' + '.join(k for k, v in (('NV1', nv1), ('NV2', nv2)) if not v)
        ra.append(x)
    co = {x['ma'] for x in kh.values() if x['ct'] > 0 or x['th'] > 0}
    ngoai = sum(1 for m, r in bc.items() if m not in co and (not nv or r['Tên NVBH'] in nv) and (not thu or str(thu) in r['Thứ VT']))
    tong = collections.Counter()
    for x in ra:
        tong[x['nv']] += x['thung'] if x['thung'] is not None else x['con']
    con = collections.Counter()
    for x in ra:
        con[x['nv']] += x['con'] if loai != 'da_du' else x['th']
    ra.sort(key=lambda x: (-tong[x['nv']], -con[x['nv']], x['nv'], -(x['thung'] or 0), -x['con'], -x['th']))
    return {'ngoai': ngoai, 'ds': ra, 'sps': sps, 'cty': cty, 'gia': gia, 'hv': hv, 'ngay': d, 'loai': loai, 'nhan': nhan, 'tu': tu_thung or 0, 'nv': nv or [], 'thu': thu or '', 'data': data.when(),
            'ss': _ss(data, plan, day)}


def _ss(data, plan, day):
    try:
        return re.sub(r'\s*total\s*$', '', mau.split_total(mau.grab(data.tim().doc(plan, 'TURNOVER', day), 'Chỉ Tiêu Doanh Số', 'Doanh Số MTD')[1])[1][1], flags=re.I).strip()
    except Exception:  # noqa: BLE001  chỉ là dòng tên ở đầu ảnh
        return 'SS'


def tieu_de(k):
    t = LOC[k['loai']].format(sp=k['nhan'].upper())
    return f"HV T{k['ngay'].month} {t}" + (f" TỪ {k['tu']} THÙNG" if k['tu'] else '') + (f" — TUYẾN THỨ {k['thu']}" if k['thu'] else '') + (' — ' + ', '.join(k['nv']).upper() if k['nv'] else ' — THEO NV')


def _tong(ds):
    return sum(x['ct'] for x in ds), sum(x['th'] for x in ds), sum(x['con'] for x in ds), sum(x['thung'] or 0 for x in ds)


def _ng(v):
    return mau.vn(v / 1000)


def _tr(v):
    return f'{v / 1e6:.1f}'.replace('.', ',')


def _th(x):
    return '–' if x['thung'] is None else '0' if not x['con'] else '<1' if not x['thung'] else mau.vn(x['thung'])


def _goc(k):
    return ('chỉ tiêu tháng trong file Tracking by STD của Công ty' if k['cty'] else 'chỉ tiêu App ước tính theo bình quân T6–T9, Công ty chưa có file') + f" ({'; '.join(k['sps'][:4])}{f' và {len(k["sps"]) - 4} SP khác' if len(k['sps']) > 4 else ''})"


def _gia_chu(k):
    g = sorted(set(k['gia'].values()))
    return '' if not g else f'Giá thùng {mau.vn(g[0])}đ' if len(g) == 1 else f'Giá thùng {mau.vn(g[0])}đ đến {mau.vn(g[-1])}đ tùy SP'


def chu(k, the):
    """Bảng chữ cho AI đọc; `the` che mã khách."""
    ds = k['ds']
    ct, th, con, thung = _tong(ds)
    ra = [f"{tieu_de(k)}: {len(ds)} KH. Tổng chỉ tiêu {mau.vn(ct)}đ, đã TH {mau.vn(th)}đ ({mau.vp(th / ct * 100 if ct else 0)}), còn lại {mau.vn(con)}đ = {mau.vn(thung)} thùng.", f'Cơ sở: {_goc(k)}. {_gia_chu(k)}.' + (f" Ngoài danh sách này còn {k['ngoai']} hội viên không có chỉ tiêu và cũng chưa mua." if k['ngoai'] and k['loai'] in ('chua_mua', 'chua_du', 'tat_ca') else ''), 'THEO NVBH (số KH | còn lại | thùng | đã TH / chỉ tiêu):']
    for n in dict.fromkeys(x['nv'] for x in ds):
        g = [x for x in ds if x['nv'] == n]
        a = _tong(g)
        ra.append(f'{n} | {len(g)} KH | {mau.vn(a[2])}đ | {mau.vn(a[3])} thùng | {mau.vp(a[1] / a[0] * 100)}')
    ra.append('KH CÒN NHIỀU NHẤT (mã | NVBH | chỉ tiêu | đã TH | còn lại | thùng | hội viên):')
    for x in sorted(ds, key=lambda x: -x['con'])[:40]:
        ra.append(f"{the(x['ma'])} | {x['nv']} | {mau.vn(x['ct'])}đ | {mau.vn(x['th'])}đ | {mau.vn(x['con'])}đ | {_th(x)} | {x['tt']}")
    return '\n'.join(ra) + '\nẢnh có đủ từng khách, xếp theo NVBH.'


def trang(k):
    """→ [HTML từng ảnh]"""
    ds, td, e = k['ds'], mau.td, render._esc
    ct, th, con, thung = _tong(ds)
    T = f"T{k['ngay'].month}"
    css = (mau.CSS + '.so{text-align:center;color:#c53030;font-weight:800;font-size:24px;margin-top:8px}th.v{background:#b7791f}th.d{background:#c53030}td.x{background:#fff5f5!important;color:#c53030;font-weight:700;font-size:17px}'
           'tr.t td.x{background:#1b365d!important}.hd{padding:10px}.ti{margin-top:10px}')
    h = (f'<table><tr><th rowspan=2>STT</th><th rowspan=2>NVBH</th><th rowspan=2>Mã KH</th><th rowspan=2>Tên KH</th><th rowspan=2>Thứ VT</th><th class="v" colspan=4>HỘI VIÊN {T} (triệu đồng)</th>'
         f'<th class="d" colspan=5>{e(k["nhan"].upper())} (nghìn đồng)</th></tr><tr><th>Target</th><th>Actual</th><th>% TH</th><th>Trạng thái HV</th><th>CT {T}</th><th>Đã TH</th><th>% TH</th><th>Còn lại</th><th>Số thùng<br>bán thêm</th></tr>')
    cum = [ds[i:i + DONG] for i in range(0, len(ds), DONG)]
    if len(cum) > 1 and len(cum[-1]) < 5:  # trang cuối lèo tèo vài dòng → gộp vào trang trước
        cum[-2:] = [cum[-2] + cum[-1]]
    ra, i = [], 0
    for j, g in enumerate(cum):
        b = ''
        for x in g:
            i += 1
            b += (f'<tr class="{"e" if i % 2 == 0 else ""}">' + td(i) + td(x['nv'], 'l') + td(x['ma']) + td(x['ten'], 'n') + td(x['thu']) + td(_tr(x['tg']), 'r') + td(_tr(x['ac']), 'r') + td(mau.vp(x['ac'] / x['tg'] * 100 if x['tg'] else 0))
                  + td(x['tt'], 'b', 'color:' + ('#22863a' if x['tt'] == 'Đạt' else '#c53030')) + td(_ng(x['ct']), 'r') + td(_ng(x['th']), 'r') + mau.tp(x['th'] / x['ct'] * 100, k['hv']['tg']) + td(_ng(x['con']), 'r') + td(_th(x), 'x') + '</tr>')
        if j == len(cum) - 1:
            b += '<tr class="t">' + td('') + td(f'TỔNG {len(ds)} KH', 'l', span=8) + td(_ng(ct), 'r') + td(_ng(th), 'r') + td(mau.vp(th / ct * 100 if ct else 0)) + td(_ng(con), 'r') + td(mau.vn(thung) if k['gia'] else '–', 'x', 'color:#fff') + '</tr>'
        so = f'{len(ds)} KH' + (f' · {mau.vn(thung)} THÙNG' if k['gia'] and con else '')
        tr = f' — Trang {j + 1}/{len(cum)}' if len(cum) > 1 else ''
        ra.append(f'<!doctype html><meta charset="utf-8"><style>{css}</style><div id="w"><div class="b"><div class="hd">SƯ ĐOÀN HCM4 - TRUNG ĐOÀN 10<b>TRACKING KPI ĐDKD - TEAM {e(k["ss"].upper())}</b></div>'
                  f'<div class="ti">{e(tieu_de(k) + tr)}</div><div class="so">{so}</div><div class="no" style="text-align:center;margin:4px 0 10px">Nguồn: {e(_goc(k))} · Data lúc {e(k["data"])} (đơn tới {k["ngay"]:%d/%m})' + (f' · {_gia_chu(k)}' if k['gia'] else '') + f'</div>{h}{b}</table>'
                  f'<div class="no">Đã TH = doanh số sau chiết khấu các SP trên (như file Công ty), mọi đơn không hủy, gồm cả đơn chờ giao. Còn lại = CT {T} − Đã TH. Số thùng bán thêm = Còn lại ÷ giá thùng, làm tròn xuống (&lt;1: còn thiếu chưa tới 1 thùng). '
                  f'NV1 = Actual ≥ 95% Target · NV2 = đủ điều kiện 4 nhãn trọng điểm. NV xếp theo tổng thùng cao → thấp. {e(mau.color_note(k["hv"]["tg"]))}</div></div></div>' + render.MEASURE)
    return ra
