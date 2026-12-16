"""Lọc thẳng data bằng SQL cho bộ não AI: những câu không có báo cáo dựng sẵn (vd 'hội viên đã mua 247 nhưng chưa đủ chỉ tiêu').
Nguồn = data tìm kiếm của App.py (tab 🔍 TÌM KIẾM), dựng thành bảng SQLite chỉ đọc, trong bộ nhớ. Không có tên, địa chỉ, SĐT khách và mã đơn:
chỉ có mã KH, ai.py che thành KH#n trước khi đưa ra ngoài."""
import json
import os
import re
import sqlite3
import threading
import time

import query

GIAY, MAX = 20, 1000  # giây tối đa 1 câu; số dòng tối đa lấy về
_KHO = {}  # (file, mtime) → (chuỗi data, hv)
_KHOA = threading.RLock()
CTY = set()  # mã SP có chỉ tiêu chính thức theo từng KH (HV_KEY_SKUS của App.py); ai.py gắn trước khi dùng

BANG = """
kh(ma, nv, kenh, loai, thu, mcp, la_hv) : khách. kenh 'Off Premise'/'On Premise'; thu = thứ đi tuyến ('2'..'7'); mcp 1 = đang trong tuyến; la_hv 1 = hội viên tháng này
hv(ma, nv, hang, nhom, ct, ds, nhan_chua_mua, ds_t1, ct_t1) : hội viên tháng này. ct/ds = chỉ tiêu / doanh số TỔNG mọi SP của hội viên; nhom 'A'..'G'; *_t1 = tháng trước
hv_sp(ma, nv, sp, nhan, ct, han_muc, ds, cty) : từng hội viên × từng SP trong danh mục tháng này. ct = chỉ tiêu SP đó của hội viên, han_muc = mức tối đa được tính thưởng, ds = đã mua; cty 1 = chỉ tiêu chính thức của Công ty, 0 = App ước tính. Chỉ tiêu 1 NHÃN của hội viên = SUM(ct) theo ma, nhan
ds(ma, nv, nhom_sp, nhan, nganh, thang, ds) : doanh số từng khách × nhóm SP × tháng, chỉ có dòng khác 0 (khách chưa mua thì KHÔNG có dòng → dùng LEFT JOIN / NOT IN)
kh_thang(ma, nv, thang, ds, so_don) : tổng doanh số, số đơn từng khách từng tháng
don(id, ma, nv, ngay, thang, tinh_trang, tien) : đơn hàng tháng trước và tháng này, ngay dạng '2026-12-05', nv = người bán đơn đó
don_sp(id, ma, nv, ngay, sp, thung, le, tien, km) : từng dòng hàng của đơn; km 1 = hàng tặng
nv_thang(nv, thang, ds, ct), nv_nganh(nv, nganh, thang, ds, ct), nv_nhom_sp(nv, nhom_sp, nhan, nganh, thang, ct) : chỉ tiêu, doanh số theo nhân viên
combo(ma, nv, chuong_trinh, trang_thai), trung_bay(ma, nv, chuong_trinh, muc, so_anh)"""

MO_TA = f"""Lọc / ghép / đếm thẳng trong data gốc bằng MỘT câu SQL SELECT (SQLite, chỉ đọc). Dùng cho MỌI câu mà tra_so không có sẵn hoặc có từ 2 điều kiện trở lên: hội viên + nhãn + chỉ tiêu, khách mua A mà chưa mua B, khách tụt so tháng trước, khách chưa có đơn tuần này, chỉ tiêu theo nhãn của từng khách, đếm khách theo điều kiện từng bạn…
CÁC BẢNG (tiền đều là ĐỒNG; nv = nhân viên phụ trách, đủ họ tên):{BANG}
CÁCH VIẾT
- Các tháng, nhãn, ngành đang có: ghi ở lời nhắc hệ thống; nhãn viết đúng y như danh sách. Tìm chữ gần đúng thì dùng kd(cột) LIKE '%khong dau%' (kd = chữ thường bỏ dấu).
- Đặt tên cột tiếng Việt dễ đọc bằng AS "…": cột mã khách luôn đặt "Mã KH" (hệ thống tự thêm cột tên khách vào ảnh), "NVBH", "Chỉ tiêu", "Đã mua", "Còn thiếu", "% đạt". Cột % nhân sẵn 100.0 và tên phải có ký tự %.
- Chia cho số 0 thì dùng NULLIF. Danh sách khách: sắp theo NVBH rồi % thấp đến cao, không LIMIT (tối đa {MAX} dòng).
- Kết quả có sẵn số dòng và tổng từng cột tiền; cứ dùng, khỏi cộng tay. Bảng dài chỉ thấy phần đầu, ảnh thì đủ dòng.
Trả về mã kết quả (K1…) để gửi ảnh bằng gui_anh."""


def _nhan(ten, brs):
    t = query.norm(ten)
    if re.search(r'tea\s*365|bupnon|bup non', t):
        return next((b for b in brs if re.search('tea ?365|bupnon|bup non', query.norm(b))), 'Bupnon TEA365')
    return next((b for b in brs if re.search(rf'(?<!\w){re.escape(query.norm(b))}(?!\w)', t)), '')


def dung(file):
    """File data tìm kiếm → kết nối SQLite mới (chép từ bản đã dựng)."""
    k = (file, os.path.getmtime(file))
    with _KHOA:
        if k not in _KHO:
            _KHO.clear()
            _KHO[k] = _dung(file)
    return _KHO[k]


def _dung(file):
    with open(file, encoding='utf-8') as f:
        s = json.load(f)
    c = sqlite3.connect(':memory:', check_same_thread=False)
    for x in BANG.strip().split('\n'):
        for t, cot in re.findall(r'(\w+)\(([^()]+)\)', x.split(' : ')[0]):
            c.execute(f'CREATE TABLE {t}({cot})')
    ml = [m.split()[0] for m in s['ml']]
    grp, u = s['qa']['grp'], s.get('u', 1000)
    brs = sorted({b for b in [*s['br_cat'], *(g[1] for g in grp)] if b}, key=len, reverse=True)
    sp = {int(a): (n, _nhan(n, brs)) for a, n in (s.get('capn') or {}).items()}
    nam = int(s['asof'][-4:])
    them = lambda t, r: c.executemany(f"INSERT INTO {t} VALUES({','.join('?' * len(r[0]))})", r) if r else None  # noqa: E731
    kh, hv, hvsp, ds, kt, don, dsp, cb, i = [], [], [], [], [], [], [], [], 0
    for x in s['kh']:
        ma, nv, h = str(x['c']), x.get('nv') or '', x.get('hv')
        kh.append((ma, nv, x.get('l1'), x.get('ty'), str(x.get('th') or ''), x.get('mcp') or 0, int(bool(h))))
        if h:
            p = x.get('hvp') or {}
            hv.append((ma, nv, 'VIP Đại sứ' if 'DAISU' in h['mt'] else 'VIP' if 'VIP' in h['mt'] else h['mt'], h['g'], h['t'] * u, h['a'] * u, h['nb'], p.get('a', 0) * u, p.get('t', 0) * u))
            hvsp += [(ma, nv, *sp.get(a, (f'SP {a}', '')), round(b * u), round(m * u), round(v * u), int(a in CTY)) for a, b, m, v in x.get('cap') or []]
        for g, v in (x.get('g') or {}).items():
            n = grp[int(g)]
            ds += [(ma, nv, n[0], n[1], n[2], ml[j], y * u) for j, y in enumerate(v) if y]
        od = x.get('od') or [0] * len(ml)
        kt += [(ma, nv, ml[j], y * u, od[j]) for j, y in enumerate(x['a']) if y or od[j]]
        for j, ng, _ma_don, tt, tien, ban, dong in x.get('odl') or []:
            i += 1
            d, m = ng.split('/')
            ngay = f"{nam - (int(m) > int(s['asof'][3:5]))}-{m}-{d}"
            don.append((i, ma, ban, ngay, s['odm'][j], tt, tien * u))
            dsp += [(i, ma, ban, ngay, s['odp'][a], b, l, v * u, km) for a, b, l, v, km in dong]
        cb += [(ma, nv, s['cbp'][a][1], tt) for a, tt in (x.get('cb') or {}).get('p') or []]
    nt, nn, nh = [], [], []
    for x in s['nv']:
        nt += [(x['n'], ml[j], a * u, t * u) for j, (a, t) in enumerate(zip(x['a'], x['t']))]
        nn += [(x['n'], g, ml[j], a * u, t * u) for g, v in x['cat'].items() for j, (a, t) in enumerate(zip(v['a'], v['t']))]
        nh += [(x['n'], *grp[int(g)], ml[j], round(t * u)) for g, v in (x.get('gt') or {}).items() for j, t in enumerate(v) if t]
    tb = s['qa'].get('tb') or {}
    for t, r in (('kh', kh), ('hv', hv), ('hv_sp', hvsp), ('ds', ds), ('kh_thang', kt), ('don', don), ('don_sp', dsp), ('nv_thang', nt), ('nv_nganh', nn), ('nv_nhom_sp', nh), ('combo', cb),
                 ('trung_bay', [(str(r[0]), r[2], tb['p'][r[3]], r[4], r[5]) for r in tb.get('r') or []])):
        them(t, r)
    for t in ('hv_sp', 'ds', 'kh_thang', 'don', 'hv', 'kh'):
        c.execute(f'CREATE INDEX i_{t} ON {t}(ma)')
    c.commit()
    c.create_function('kd', 1, lambda v: query.norm(str(v or '')), deterministic=True)
    OK = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE)
    c.set_authorizer(lambda a, *_: sqlite3.SQLITE_OK if a in OK else sqlite3.SQLITE_DENY)
    return c, {'thang': ml, 'nhan': brs, 'nganh': sorted({g[2] for g in grp if g[2]}), 'asof': s['asof'], 'tg': s['tg']}


def chay(file, sql, most=MAX):
    """→ (tên cột, các dòng, còn dòng nữa không)"""
    c, _ = dung(file)
    if not re.match(r'\s*(select|with)\b', sql, re.I):
        raise ValueError('chỉ nhận câu SELECT')
    het = time.time() + GIAY
    with _KHOA:
        c.set_progress_handler(lambda: time.time() > het, 20000)
        try:
            cur = c.execute(sql.strip().rstrip(';'))
            r = cur.fetchmany(most + 1)
            cot = [d[0] for d in cur.description]
        except sqlite3.Error as e:
            raise ValueError(f'SQL lỗi: {e}') from None
        finally:
            c.set_progress_handler(None, 0)
    return cot, r[:most], len(r) > most


def _vn(v, le=0):
    return f'{v:,.{le}f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def o(v, cot=''):
    """1 ô → chữ kiểu Việt: 99.600; % và số lẻ 1 chữ số thập phân."""
    if v is None:
        return '–'
    if isinstance(v, str):
        return v
    if '%' in cot:
        return _vn(v, 1) + '%'
    return _vn(v) if abs(v - round(v)) < 1e-9 or abs(v) >= 1000 else _vn(v, 1)


def tong(cot, dong):
    """Tổng các cột số cộng được (bỏ %, mã, bình quân)."""
    ra = {}
    for i, n in enumerate(cot):
        v = [d[i] for d in dong if d[i] is not None]
        if v and all(isinstance(x, (int, float)) for x in v) and not re.search(r'%|mã|bình quân|bq|stt|thứ|hạng|/', n, re.I):
            ra[i] = sum(v)
    return ra


_tong = tong


def items(cot, dong, ten_kh, tg, n=60, tong=True, cuoi=False):
    """Bảng ảnh cùng khuôn màu với các bảng khác của bot; có cột mã khách → thêm cột tên. cuoi: dòng cuối đã là dòng tổng; tg None: không tô màu %."""
    chan, dong = (dong[-1], dong[:-1]) if cuoi else (None, dong)
    T = {'bg': '#1b365d', 'fg': '#ffffff', 'b': 1, 'al': 'c'}
    i_kh = next((i for i, _ in enumerate(cot) if dong and all(isinstance(d[i], str) and d[i] in ten_kh for d in dong)), None)

    le = {i for i, n_ in enumerate(cot) if '%' not in n_ for v in [[d[i] for d in dong if isinstance(d[i], (int, float))]]
          if v and max(map(abs, v)) < 100_000 and any(abs(x - round(x)) >= .05 for x in v)}  # cột có số lẻ → cả cột 1 số lẻ cho đều

    def so(v, i):
        return _vn(v, 1) if i in le and isinstance(v, (int, float)) else o(v, cot[i])

    def ve(d, i):
        v, x = d[i], {'x': so(d[i], i), 'al': 'l' if isinstance(d[i], str) and i != i_kh else 'c'}
        if tg is not None and '%' in cot[i] and isinstance(v, (int, float)) and re.search('đạt|th|ct|chỉ tiêu', cot[i], re.I):
            bg, fg = ('#e9d8fd', '#553c9a') if v >= 100 else ('#c6f6d5', '#22543d') if v >= tg else ('#fed7d7', '#742a2a')
            x.update(bg=bg, fg=fg, b=1)
        return [x] + ([{'x': ten_kh[v], 'al': 'l'}] if i == i_kh else [])
    h = [[{'x': 'STT', **T}] + [{'x': t, **T} for i, n_ in enumerate(cot) for t in ([n_, 'Tên KH'] if i == i_kh else [n_])]]
    b = [[{'x': str(k + 1), 'al': 'c'}] + [c for i in range(len(cot)) for c in ve(d, i)] for k, d in enumerate(dong)]
    if chan:
        b.append([{'x': '', **T}] + [c for i in range(len(cot)) for c in [{'x': so(chan[i], i) if chan[i] is not None else '', **T}] + ([{'x': '', **T}] if i == i_kh else [])])
    t = _tong(cot, dong) if tong else {}
    if len(dong) > 1 and t:
        r, dau = [{'x': '', **T}], True
        for i in range(len(cot)):
            r.append({'x': so(t[i], i) if i in t else 'TỔNG' if dau else '', **T})
            dau = False
            if i == i_kh:
                r.append({'x': '', **T})
        b.append(r)
    return [{'t': 'tbl', 'h': h, 'b': b[i:i + n], 'du': 1} for i in range(0, len(b), n)]
