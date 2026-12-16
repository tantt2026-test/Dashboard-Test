"""Máy tính của bộ não AI (Tân chốt 16/12/2026: bot phải tự xử lý được việc chưa code sẵn, ngang chat Claude trên máy Mac).
AI tự viết Python, chạy trên data thật của App.py (bảng đơn hàng, MCP, file Excel gốc, hàm của App), dựng bảng / biểu đồ / Excel tuỳ ý.

Hộp kín: chạy trong tiến trình con (fork, khỏi nạp lại data), hết giờ là tắt. Linux: seccomp chặn mọi kết nối mạng và lệnh hệ thống ở tầng nhân;
không bật được thì không chạy. Thêm lớp chặn đọc file ngoài data (mã đăng nhập, .git…) và chỉ cho ghi vào thư mục tạm của lượt đó.
HTML do AI viết bị gỡ script, link, ảnh ngoài trước khi đưa vào Chrome."""
import ast
import builtins
import contextlib
import datetime as dt
import html
import io
import json
import math
import os
import platform
import re
import signal
import struct
import sys
import time
import traceback

import loc
import query
import render

GIAY, DONG_XEM, MAX_ANH = 150, 80, 6  # giây tối đa 1 lần chạy; số dòng bảng in ra cho AI đọc; số ảnh tối đa 1 lần
MAU = ('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17')  # thứ tự cố định, đã kiểm người mù màu phân biệt được
RIENG = re.compile(r'địa chỉ|dia chi|address|phone|điện thoại|sđt|\btel\b|gps|birthday|sinh nhật|tax|mã số thuế|số nhà|shop_location|\bqr\b', re.I)  # cột riêng tư của khách: ảnh có, AI không đọc được

MO_TA = f"""MÁY TÍNH RIÊNG của em: viết code Python (pandas) và chạy ngay trên data thật. Dùng khi Anh yêu cầu bất kỳ điều gì mà các công cụ khác chưa có sẵn: báo cáo mới, bảng thêm / bớt / đổi cột, gộp nhiều nguồn, so nhiều kỳ, theo ngày / tuần / tuyến / phường, dự báo cuối tháng, mô phỏng thưởng, biểu đồ, bảng theo ảnh mẫu Anh gửi, đọc file Anh gửi, xuất Excel. Tối đa {GIAY} giây; không có mạng. Code lỗi thì đọc lỗi, sửa rồi chạy lại. Mỗi lần chạy là bộ nhớ mới (biến lần trước không còn).
CÓ SẴN (khỏi import): pd, np, dt, re, math, json, hom_nay (ngày hôm nay), ngay_moi (ngày có data mới nhất), tien_do (% ngày bán đã qua), nv_team (họ tên NV trong team), TEP (đường dẫn file Anh gửi)
LẤY DATA
• sql("SELECT …") → DataFrame, đúng các bảng của loc_data (kh, hv, hv_sp, ds, kh_thang, don, don_sp, nv_thang, nv_nganh, nv_nhom_sp, combo, trung_bay). Nhanh, đã lọc team, khớp số App: ƯU TIÊN dùng trước.
• don(12) → bảng dòng đơn hàng gốc của tháng (phải khai tháng đó ở tham số `thang`; tháng này luôn có sẵn). Cột: 'Mã NVBH','Tên NVBH','Mã đơn hàng','Tình trạng đơn hàng','date' (ngày tạo đơn),'Ngày giao hàng thành công','Mã CH','Tên CH','Số nhà/ đường','Phường','Sub Division' (ngành),'Group STD SKU' (nhóm SP),'Mã sản phẩm','Tên sản phẩm','Đơn giá','SL Chẵn' (thùng),'SL lẻ','Thành tiền trước CK','Chiết khấu','Giá trị sau CK','Tổng tiền','Hàng KM','Giá trị hàng KM'. Có thể lẫn NV ngoài team: lọc theo nv_team.
• mcp() → danh sách khách theo tuyến ('Outlet_code','Outlet_name','SM name','L1','L2','Thứ','Frequency','Ward','Address','Type Outlet'…)
• bao_cao('PC ON', ngay=None, nv=None) → list các DataFrame của 1 báo cáo trên App (số dạng chữ Việt; so(x) đổi '1.234,5' hoặc '85,2%' ra số)
• App['tên_hàm'] → hàm / biến của App.py (vd App['kpi_drop_phuclong'](df), App['get_targets'], App['build_report'], App['_working_days_in_month'](2026,12)). Cần đúng quy tắc KPI thì dùng hàm của App, đừng tự chế.
• ds_file() → file Excel gốc từng tháng; doc('Thang12/Target_KPI.xlsx', sheet=0, header=0) → DataFrame. print(df.columns) để xem cột trước khi dùng.
XEM: print(...) hoặc để biểu thức ở dòng cuối; DataFrame in tối đa {DONG_XEM} dòng.
DỰNG KẾT QUẢ (mỗi lệnh anh / bang tạo 1 mã ảnh, gửi bằng gui_anh; ảnh tự có đầu trang chuẩn TRACKING KPI, 2K)
• bang(df, 'Tiêu đề', phu='ghi chú nhỏ', tong=True, mau=True, dong=36) → ảnh bảng chuẩn (cột STT tự thêm, dòng TỔNG tự cộng cột tiền / số lượng, cột có '%' tô màu theo tiến độ; cột 'Mã KH' tự thêm tên khách). Số để nguyên kiểu số, % nhân sẵn 100, tên cột tiếng Việt ngắn. Bảng theo NV có cột %: tự thêm dòng cuối tên 'TỔNG' với % tính lại từ tổng (không cộng %), và xếp % thấp → cao trừ khi Anh muốn khác.
• anh('Tiêu đề', khối1, khối2…, phu='') → ảnh ghép nhiều khối. Khối: khung(df, tong=True, mau=True) bảng; the([('Nhãn','số lớn','dòng nhỏ'),…]) thẻ số; chu('câu chữ', dam=False); cot(nhãn, {{'T11':[…],'T12':[…]}}, don_vi='tr') biểu đồ cột; ngang(nhãn, giá_trị, don_vi='%', moc=None) thanh ngang; duong(nhãn, {{'Team':[…]}}, don_vi='tr') biểu đồ đường; html('<table>…</table>') tự vẽ HTML + CSS khi cần giống hệt mẫu (không script, không ảnh ngoài).
• excel({{'Tên sheet': df}}, 'ten-file.xlsx') → file Excel gửi kèm câu trả lời.
QUY TẮC: tiền là ĐỒNG, muốn ra triệu thì chia 1e6. Doanh số = cột 'Giá trị sau CK' của đơn không hủy, hoặc ds trong sql; tự kiểm tổng với sql trước khi gửi. In ra các con số định nói trong câu trả lời."""


# ---------- dựng khối ảnh ----------
def _sach(h):
    """Gỡ mọi thứ có thể chạy lệnh hoặc gọi ra ngoài khỏi HTML do AI viết; lặp tới khi không còn gì để gỡ (thẻ lồng thẻ)."""
    for _ in range(20):
        moi = _sach1(h)
        if moi == h:
            return h
        h = moi
    return html.escape(h)


def _sach1(h):
    h = re.sub(r'(?is)<(script|iframe|object|embed|noscript|template)\b.*?(</\1\s*>|$)', '', h)
    h = re.sub(r'(?i)</?(?:script|iframe|object|embed|link|meta|base|img|image|video|audio|source|form|input|button|foreignobject|use|animate|set|a)\b[^>]*>', '', h)
    h = re.sub(r'(?i)[\s/"\']on\w+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', ' ', h)
    h = re.sub(r'(?i)\b(?:xlink:)?(?:href|src|srcset|action|data|poster)\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', '', h)
    return re.sub(r'(?i)@import[^;]*;?|url\s*\([^)]*\)?|javascript:|expression\s*\(|image-set\s*\(', '', h)


def _nhan(v):
    return '–' if v is None or v != v else loc._vn(v, 0 if abs(v) >= 100 or abs(v - round(v)) < 1e-9 else 1)


def _tron(v):
    """Mốc trục đẹp ≥ v."""
    if v <= 0:
        return 1
    b = 10 ** math.floor(math.log10(v))
    return next(b * k for k in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if b * k >= v * .9999)


def _so(v):
    v = float(v) if v is not None else math.nan
    return None if math.isnan(v) or math.isinf(v) else v


def _bieu_do(nhan, nhom, don_vi, kieu):
    e, nhan = html.escape, [str(x) for x in nhan]
    nhom = {str(k): [_so(x) for x in v] for k, v in (nhom.items() if isinstance(nhom, dict) else {'': nhom}.items())}
    if len(nhom) > len(MAU):
        raise ValueError(f'tối đa {len(MAU)} nhóm màu trong 1 biểu đồ; gộp bớt hoặc tách biểu đồ')
    for k, v in nhom.items():
        if len(v) != len(nhan):
            raise ValueError(f'nhóm "{k}" có {len(v)} số nhưng có {len(nhan)} nhãn')
    tat = [x for v in nhom.values() for x in v if x is not None] or [0]
    top, day = _tron(max(tat)) if max(tat) > 0 else 0, -_tron(-min(tat)) if min(tat) < 0 else 0
    W, H, L, T, B = max(1100, len(nhan) * (26 * len(nhom) + 26) + 110), 470, 84, 40, 60 if max(map(len, nhan), default=0) <= 9 else 130
    y = lambda v: T + (top - v) / ((top - day) or 1) * (H - T - B)  # noqa: E731
    buoc = (W - L - 20) / max(len(nhan), 1)
    s = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;min-width:{W}px;display:block" xmlns="http://www.w3.org/2000/svg" font-family="inherit">']
    for i in range(5):
        v = day + (top - day) * i / 4
        s.append(f'<line x1="{L}" x2="{W - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e3e8ee"/><text x="{L - 8}" y="{y(v) + 5:.1f}" text-anchor="end" font-size="15" fill="#666">{_nhan(v)}</text>')
    for i, n in enumerate(nhan):
        x = L + buoc * (i + .5)
        s.append(f'<text x="{x:.1f}" y="{H - B + 24}" font-size="15" fill="#191919" ' + (f'text-anchor="middle">{e(n)}' if B == 60 else f'text-anchor="end" transform="rotate(-35 {x:.1f} {H - B + 24})">{e(n[:24])}') + '</text>')
    for k, (ten, v) in enumerate(nhom.items()):
        if kieu == 'cot':
            rong = min(46, (buoc - 14) / len(nhom) - 2)
            for i, a in enumerate(v):
                if a is None:
                    continue
                x = L + buoc * (i + .5) + (k - len(nhom) / 2) * (rong + 2) + 1
                s.append(f'<rect x="{x:.1f}" y="{min(y(a), y(0)):.1f}" width="{rong:.1f}" height="{max(abs(y(a) - y(0)), 1):.1f}" rx="3" fill="{MAU[k]}"/>')
                if rong >= 24:
                    s.append(f'<text x="{x + rong / 2:.1f}" y="{y(a) - 6 if a >= 0 else y(a) + 17:.1f}" text-anchor="middle" font-size="{15 if rong >= 34 else 12}" font-weight="700" fill="#191919">{_nhan(a)}</text>')
        else:
            p = [(L + buoc * (i + .5), y(a), a) for i, a in enumerate(v) if a is not None]
            s.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b, _ in p)}" fill="none" stroke="{MAU[k]}" stroke-width="2.5" stroke-linejoin="round"/>')
            ghi = {0, len(p) - 1, *(i for i, q in enumerate(p) if q[2] in (max(tat), min(tat)))} if len(p) * len(nhom) > 16 else set(range(len(p)))  # nhiều điểm: chỉ ghi đầu, cuối, cao nhất, thấp nhất
            for i, (a, b, c) in enumerate(p):
                s.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4.5" fill="{MAU[k]}" stroke="#fff" stroke-width="2"/>')
                if i in ghi:
                    s.append(f'<text x="{a:.1f}" y="{b - 11:.1f}" text-anchor="middle" font-size="14" font-weight="700" fill="#191919">{_nhan(c)}</text>')
    chu = ''.join(f'<span style="margin-right:22px;white-space:nowrap"><i style="display:inline-block;width:14px;height:14px;border-radius:3px;background:{MAU[k]};margin-right:6px;vertical-align:-2px"></i>{e(t)}</span>' for k, t in enumerate(nhom)) if len(nhom) > 1 else ''
    return {'t': 'html', 'x': f'<div style="font-size:16px;margin:6px 0">{chu}{"<span style=color:#666>Đơn vị: " + e(don_vi) + "</span>" if don_vi else ""}</div>' + ''.join(s) + '</svg>'}


def cot(nhan, nhom, don_vi=''):
    return _bieu_do(nhan, nhom, don_vi, 'cot')


def duong(nhan, nhom, don_vi=''):
    return _bieu_do(nhan, nhom, don_vi, 'duong')


def ngang(nhan, gia_tri, don_vi='', moc=None):
    nhan, v = [str(x) for x in nhan], [_so(x) or 0 for x in gia_tri]
    if len(nhan) != len(v):
        raise ValueError('số nhãn và số giá trị không bằng nhau')
    top = max([*map(abs, v), moc or 0, 1e-9])
    dv = '%' if don_vi.strip() == '%' else (' ' + don_vi if don_vi else '')
    vach = f'<u style="position:absolute;top:-3px;bottom:-3px;width:2px;background:#191919;left:{moc / top * 78:.2f}%"></u>' if moc else ''
    r = ''.join(f'<div style="width:230px;text-align:right;padding-right:12px;white-space:nowrap">{html.escape(n)}</div><div style="position:relative;height:24px"><div style="position:absolute;top:2px;bottom:2px;left:0;width:{abs(x) / top * 78:.2f}%;background:{MAU[0] if x >= 0 else MAU[1]};border-radius:0 4px 4px 0"></div>{vach}'
                f'<b style="position:absolute;left:calc({max(abs(x), moc or 0 if moc and abs(abs(x) - moc) / top < .09 else 0) / top * 78:.2f}% + 8px);line-height:24px;white-space:nowrap">{_nhan(x)}{html.escape(dv)}</b></div>' for n, x in zip(nhan, v))
    return {'t': 'html', 'x': f'<div style="display:grid;grid-template-columns:auto 1fr;row-gap:7px;min-width:1000px;font-size:17px">{r}</div>' + (f'<div style="color:#666;font-size:15px;margin-top:8px">Vạch đen: mốc {_nhan(moc)}{html.escape(dv)}</div>' if moc else '')}


def chu(s, dam=False):
    return {'t': 'p', 'r': [{'x': str(s), 'b': int(bool(dam))}]}


def the(ds):
    return {'t': 'cards', 'it': [{'l': str(x[0]), 'v': str(x[1]), 's': [str(y) for y in x[2:]]} for x in ds]}


def tu_ve(h):
    return {'t': 'html', 'x': _sach(str(h))}


def _o(v):
    """1 ô pandas → kiểu thường của Python."""
    if hasattr(v, 'item') and not hasattr(v, 'shape') or getattr(v, 'shape', None) == ():
        with contextlib.suppress(Exception):
            v = v.item()
    if v is None or isinstance(v, float) and (math.isnan(v) or math.isinf(v)) or type(v).__name__ in ('NaTType', 'NAType'):
        return None
    if isinstance(v, bool):
        return 'Có' if v else 'Không'
    if isinstance(v, (dt.datetime, dt.date)):
        return f'{v:%d/%m/%Y}' + (f' {v:%H:%M}' if isinstance(v, dt.datetime) and (v.hour or v.minute) else '')
    return v if isinstance(v, (int, float, str)) else str(v)


def _phang(df):
    import pandas as pd
    if isinstance(df, pd.Series):
        df = df.to_frame(df.name if df.name is not None else 'Giá trị')
    if not isinstance(df, pd.DataFrame):
        df = pd.DataFrame(df)
    if not isinstance(df.index, pd.RangeIndex) and (df.index.nlevels > 1 or df.index.name is not None or df.index.dtype == object or str(df.index.dtype) in ('str', 'string')):
        trung = [n for n in df.index.names if n in df.columns]
        df = df.reset_index(drop=bool(trung))
    cot_ = [' / '.join(str(y) for y in c if str(y)) if isinstance(c, tuple) else str(c) for c in df.columns]
    return cot_, [[_o(v) for v in r] for r in df.itertuples(index=False, name=None)]


# ---------- hộp kín ----------
_CAM = {'aarch64': (198, 199, 200, 201, 202, 203, 206, 211, 221, 281, 129, 130, 117, 425, 101, 104, 105, 106, 270, 271, 272), 'x86_64': (41, 42, 43, 44, 46, 49, 50, 53, 59, 322, 62, 200, 101, 425, 310, 311)}
# socket, socketpair, bind, listen, accept, connect, sendto, sendmsg, execve(at), kill, tkill, ptrace, io_uring, process_vm_*


def _khoa_mang():
    """seccomp: mở mạng / chạy lệnh khác → báo lỗi quyền, kể cả từ thư viện C. Phải bật được thì mới cho chạy code."""
    import ctypes
    so = _CAM[platform.machine()]
    f = [(0x20, 0, 0, 0)] + [(0x15, len(so) - i, 0, n) for i, n in enumerate(so)] + [(0x06, 0, 0, 0x7fff0000), (0x06, 0, 0, 0x00050001)]
    b = ctypes.create_string_buffer(b''.join(struct.pack('HBBI', *x) for x in f))

    class P(ctypes.Structure):
        _fields_ = [('n', ctypes.c_ushort), ('p', ctypes.c_void_p)]
    c = ctypes.CDLL(None, use_errno=True)
    if c.prctl(38, 1, 0, 0, 0) or c.prctl(22, 2, ctypes.byref(P(len(f), ctypes.addressof(b))), 0, 0):
        raise RuntimeError('không bật được hộp kín')


def _khoa_file(repo, nha, ra_dir, doc_them):
    that = os.path.realpath
    doc = [that(x) for x in (os.path.join(repo, 'data'), os.path.join(repo, 'App.py'), os.path.join(repo, 'native', 'pipeline'), os.path.join(repo, 'native', 'zalobot'), sys.prefix, sys.base_prefix, ra_dir, *doc_them)]
    doc += ['/usr/lib', '/usr/share/zoneinfo', '/etc/localtime', '/proc/meminfo', '/proc/cpuinfo', '/dev/null', '/dev/urandom', '/System/Library', '/Library/Frameworks', '/private/var/db/timezone']
    ghi = [that(ra_dir), '/dev/null']
    trong = lambda p, ds: any(p == d or p.startswith(d + os.sep) for d in ds)  # noqa: E731
    dang = [False]

    def canh(ev, a):
        if dang[0]:
            return
        dang[0] = True
        try:
            if ev == 'open':
                p, mode, co = a
                if isinstance(p, int):
                    return
                p = that(os.fsdecode(p))
                viet = isinstance(mode, str) and re.search('[wax+]', mode) or isinstance(co, int) and co & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
                if not trong(p, ghi if viet else doc) or os.sep + '.git' in p:
                    raise PermissionError('hộp kín: không được mở file này')
            elif ev in ('os.listdir', 'os.scandir'):
                if not trong(that(os.fsdecode(a[0] if a and a[0] is not None else '.')), doc):
                    raise PermissionError('hộp kín: không được xem thư mục này')
            elif ev in ('os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'os.link', 'os.symlink', 'os.truncate', 'os.chmod', 'os.chown', 'os.utime', 'shutil.rmtree', 'shutil.move', 'shutil.copyfile'):
                if not trong(that(os.fsdecode(a[0])), ghi) or ev in ('os.link', 'os.symlink'):
                    raise PermissionError('hộp kín: không được đổi file này')
            elif ev.startswith(('socket.', 'subprocess.', 'ctypes.', 'os.exec', 'os.posix_spawn', 'os.fork', 'os.system', 'os.kill', 'os.putenv', 'pty.', 'mmap.', 'urllib.', 'ftplib.', 'http.', 'smtplib.', 'gc.', 'signal.')) and ev != 'socket.gethostname':
                raise PermissionError('hộp kín: không có mạng và lệnh hệ thống')
        finally:
            dang[0] = False
    sys.addaudithook(canh)


# ---------- trong tiến trình con ----------
def _luoi(t):
    """Bảng báo cáo (tiêu đề nhiều tầng, ô gộp) → DataFrame chữ."""
    import pandas as pd

    def trai(hang):
        giu, ra = {}, []
        for r in hang:
            d, i, it = [], 0, iter(r)
            while True:
                if i in giu and giu[i][0] > 0:
                    giu[i][0] -= 1
                    d.append(giu[i][1])
                    i += 1
                    continue
                c = next(it, None)
                if c is None:
                    break
                x = str((c or {}).get('x') or ''.join(str(q.get('x') or '') for q in (c or {}).get('r') or []))
                for _ in range(int(c.get('cs') or 1)):
                    if int(c.get('rs') or 1) > 1:
                        giu[i] = [int(c['rs']) - 1, x]
                    d.append(x)
                    i += 1
            ra.append(d)
        return ra
    h, b = trai(t.get('h') or []), trai(t.get('b') or [])
    n = max(map(len, h + b), default=0)
    ten = [' / '.join(dict.fromkeys(r[i] for r in h if i < len(r) and r[i])) or f'cột {i + 1}' for i in range(n)]
    dem, cot_ = {}, []
    for x in ten:
        dem[x] = dem.get(x, 0) + 1
        cot_.append(x if dem[x] == 1 else f'{x} ({dem[x]})')
    return pd.DataFrame([r + [''] * (n - len(r)) for r in b], columns=cot_)


def _con(code, kho, ra_dir):
    """Chạy code; ghi ra_dir/kq.json {'in': […], 'anh': […], 'tep': […], 'loi': str}."""
    import numpy as np
    import pandas as pd
    kq = {'in': [], 'anh': [], 'tep': [], 'loi': ''}
    ns, plan, data = kho['ns'], kho['plan'], kho['data']

    def in_(*a, sep=' ', end='\n', **_):
        if len(kq['in']) > 400:
            raise RuntimeError('in quá nhiều, gom lại rồi in')
        x = []
        for v in a:
            if isinstance(v, (pd.DataFrame, pd.Series)):
                if x:
                    kq['in'].append(sep.join(x))
                    x = []
                c, d = _phang(v)
                kq['in'].append({'cot': c, 'dong': d[:DONG_XEM], 'n': len(d)})
            else:
                x.append(str(v)[:4000])
        if x:
            kq['in'].append(sep.join(x))

    def khung(df, tong=True, mau=True, dong=36):
        c, d = _phang(df)
        if not d:
            raise ValueError('bảng trống, kiểm lại điều kiện lọc')
        co = any(isinstance(v, str) and re.match(r'(tổng|total|cả team)\b', v.strip(), re.I) for v in d[-1])
        return loc.items(c, d[:600], kho['kh'], kho['tg'] if mau else None, dong, tong=tong and not co, cuoi=co)

    def anh(tieu_de, *khoi, phu=''):
        if len(kq['anh']) >= MAX_ANH:
            raise ValueError(f'tối đa {MAX_ANH} ảnh mỗi lần chạy')
        ds = []
        for k in khoi:
            ds += k if isinstance(k, list) else [k if isinstance(k, dict) and k.get('t') else khung(k) if isinstance(k, (pd.DataFrame, pd.Series)) else chu(k)]
        ds = [y for x in ds for y in (x if isinstance(x, list) else [x])]
        if not ds:
            raise ValueError('ảnh chưa có khối nào')
        kq['anh'].append({'tit': str(tieu_de), 'phu': str(phu), 'items': ds})

    def bang(df, tieu_de, phu='', tong=True, mau=True, dong=36):
        anh(tieu_de, khung(df, tong, mau, dong), phu=phu)

    def excel(sheets, ten='bao-cao.xlsx'):
        ten = re.sub(r'[^\w .()-]', '-', str(ten)).strip('. ')[:80]
        ten = ten if ten.lower().endswith('.xlsx') else ten + '.xlsx'
        p = os.path.join(ra_dir, ten)
        with pd.ExcelWriter(p, engine='xlsxwriter', engine_kwargs={'options': {'strings_to_formulas': False, 'strings_to_urls': False, 'in_memory': True, 'nan_inf_to_errors': True}}) as w:
            for n, df in (sheets.items() if isinstance(sheets, dict) else [('Báo cáo', sheets)]):
                c, d = _phang(df)
                n = re.sub(r'[\[\]:*?/\\]', '-', str(n))[:31] or 'Sheet'
                pd.DataFrame(d, columns=c).to_excel(w, sheet_name=n, index=False)
                f, s = w.book.add_format({'bold': 1, 'bg_color': '#1b365d', 'font_color': '#ffffff', 'border': 1, 'align': 'center', 'valign': 'vcenter', 'text_wrap': 1}), w.sheets[n]
                tien = w.book.add_format({'num_format': '#,##0.##'})
                for i, x in enumerate(c):
                    s.write(0, i, x, f)
                    so_ = any(isinstance(r[i], (int, float)) for r in d[:50])
                    s.set_column(i, i, min(45, max([len(x), *(len(str(r[i] if r[i] is not None else '')) for r in d[:200])]) + 3), tien if so_ else None)
                s.freeze_panes(1, 0)
                s.autofilter(0, 0, max(len(d), 1), max(len(c) - 1, 0))
        kq['tep'].append({'p': p, 'ten': ten})

    def sql(q):
        c, d, nua = loc.chay(kho['f_tim'], q, 200_000)
        if nua:
            in_('⚠ kết quả bị cắt ở 200.000 dòng')
        return pd.DataFrame(d, columns=c)

    def don(thang=None):
        mk = f'Thang{int(thang or plan["month"]):02d}'
        if mk not in kho['don']:
            raise ValueError(f'chưa nạp {mk}: gọi lại chay_python với thang=[{int(thang)}]. Tháng có data: {", ".join(data.months())}')
        return kho['don'][mk].copy()

    def so(x):
        s = re.sub(r'[^\d,.+-]', '', str(x))
        with contextlib.suppress(ValueError):
            return float(s.replace('.', '').replace(',', '.') if ',' in s or re.fullmatch(r'[+-]?\d{1,3}(\.\d{3})+', s) else s)
        return math.nan

    def bao_cao(ten, ngay=None, nv=None):
        reps = [r for r in plan['reports'] if r['group'] in ('kpi', 'sup')]
        rep = next((r for r in reps if r['code'] == ten or r['name'] == ten), None) or query.find_report(query.norm(str(ten)), reps)[1]
        if not rep:
            raise ValueError('không có báo cáo này. Có: ' + ', '.join(r['name'] for r in reps))
        if rep['code'] in ('PERFORMANCE', 'WEEKLY_PREVIEW') and not nv:
            raise ValueError('báo cáo này tính mất nhiều phút, dùng tra_so hoặc tự tính từ sql')
        its, ra = data.report(plan, rep, str(ngay)[:10] if ngay else plan['default_date'], nv), []

        def di(ds):
            for x in ds:
                if x.get('t') == 'tbl':
                    ra.append(_luoi(x))
                di(x.get('ch') or [])
        di(its)
        return ra

    goc = os.path.join(data.root, 'data')

    def ds_file():
        return pd.DataFrame([(m, f) for m in data.months() for f in sorted(os.listdir(os.path.join(goc, m))) if not f.startswith(('.', '~'))], columns=['thang', 'file'])

    def doc(p, sheet=0, header=0, **k):
        p = p if os.path.isabs(str(p)) else os.path.join(goc, str(p))
        return pd.read_csv(p, header=header, **k) if p.lower().endswith('.csv') else pd.read_excel(p, sheet_name=sheet, header=header, engine='calamine', **k)
    G = {'pd': pd, 'np': np, 'dt': dt, 're': re, 'math': math, 'json': json, 'hom_nay': dt.date.today(), 'ngay_moi': dt.date.fromisoformat(plan['data_max_date']), 'tien_do': kho['tg'], 'nv_team': list(plan['nv']), 'TEP': kho['tep'],
         'sql': sql, 'don': don, 'mcp': lambda: ns['mcp'].copy(), 'App': ns, 'bao_cao': bao_cao, 'so': so, 'ds_file': ds_file, 'doc': doc, 'print': in_, 'display': in_,
         'bang': bang, 'anh': anh, 'khung': khung, 'the': the, 'chu': chu, 'cot': cot, 'ngang': ngang, 'duong': duong, 'html': tu_ve, 'excel': excel, '__builtins__': builtins, '__name__': '__main__'}
    try:
        cay = ast.parse(code)
        cuoi = cay.body.pop().value if cay.body and isinstance(cay.body[-1], ast.Expr) else None
        exec(compile(cay, '<code>', 'exec'), G)  # noqa: S102  trong hộp kín
        if cuoi is not None:
            v = eval(compile(ast.Expression(cuoi), '<code>', 'eval'), G)  # noqa: S307
            if v is not None and not (isinstance(v, (dict, list)) and v and isinstance(v if isinstance(v, dict) else v[0], dict) and 't' in (v if isinstance(v, dict) else v[0])):
                in_(v)
    except BaseException as e:  # noqa: BLE001
        dong = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == '<code>']
        kq['loi'] = f'{type(e).__name__}: {str(e)[:500]}' + (f' (dòng {dong[-1]}: {code.splitlines()[dong[-1] - 1].strip()[:160]})' if dong and dong[-1] <= len(code.splitlines()) else '')
    with open(os.path.join(ra_dir, 'kq.json'), 'w', encoding='utf-8') as f:
        json.dump(kq, f, ensure_ascii=False, default=str)


def chay(code, kho, ra_dir, repo, nha, giay=GIAY):
    """kho: ns, plan, data, don {tháng: df}, f_tim, kh {mã: tên}, tg, tep. → dict kết quả."""
    loc.dung(kho['f_tim'])  # dựng sẵn ở tiến trình chính, khỏi dựng lại mỗi lần
    import numpy, pandas, python_calamine, xlsxwriter  # noqa: E401,F401  nạp trước khi khoá
    sys.stdout.flush()
    pid = os.fork()
    if not pid:
        ma = 1
        try:
            os.setpgid(0, 0)
            for s in (signal.SIGTERM, signal.SIGINT):
                signal.signal(s, signal.SIG_DFL)
            sys.stdout = sys.stderr = sys.__stdout__ = sys.__stderr__ = io.StringIO()
            os.chdir(repo)  # hàm của App.py đọc 'data/…' theo thư mục repo
            for k in [k for k in os.environ if re.search('token|key|secret|pass|askpass', k, re.I)]:
                del os.environ[k]
            os.environ['TMPDIR'] = ra_dir
            import tempfile
            tempfile.tempdir = ra_dir
            with contextlib.suppress(Exception):
                import resource
                resource.setrlimit(resource.RLIMIT_FSIZE, (60_000_000, 60_000_000))
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            if sys.platform == 'linux':
                _khoa_mang()
            _khoa_file(repo, nha, ra_dir, [kho['f_tim'], *kho['tep']])
            _con(code, kho, ra_dir)
            ma = 0
        except BaseException as e:  # noqa: BLE001
            with contextlib.suppress(BaseException), open(os.path.join(ra_dir, 'kq.json'), 'w', encoding='utf-8') as f:
                json.dump({'in': [], 'anh': [], 'tep': [], 'loi': f'{type(e).__name__}: {str(e)[:300]}'}, f)
        finally:
            os._exit(ma)
    het = time.time() + giay
    while time.time() < het:
        if os.waitpid(pid, os.WNOHANG)[0]:
            break
        time.sleep(.05)
    else:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        return {'in': [], 'anh': [], 'tep': [], 'loi': f'chạy quá {giay} giây, đã tắt. Viết gọn lại (ưu tiên sql).'}
    try:
        with open(os.path.join(ra_dir, 'kq.json'), encoding='utf-8') as f:
            kq = json.load(f)
    except (OSError, ValueError):
        return {'in': [], 'anh': [], 'tep': [], 'loi': 'máy tính bị tắt giữa chừng (có thể hết bộ nhớ), thử cách gọn hơn'}
    goc = os.path.realpath(ra_dir) + os.sep
    kq['tep'] = [t for t in kq['tep'] if os.path.realpath(t['p']).startswith(goc) and os.path.isfile(t['p'])]
    for a in kq['anh']:  # kiểm lại ở ngoài hộp kín
        for x in a['items']:
            if x.get('t') == 'html':
                x['x'] = _sach(str(x.get('x') or ''))
    return kq
