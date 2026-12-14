"""Quy tắc Tân chốt 14/12/2026: mọi bảng bot gửi LUÔN xếp theo cột % từ thấp đến cao. Dòng Tổng ở cuối, đánh lại STT."""
import re

# cột % dùng để xếp, ưu tiên từ trên xuống; cùng loại có nhiều cột → lấy cột cuối (tháng này / tổng)
_COT = [r'%\s?(TH|MTD|[Đđ]ạt)(?![\wĐđ]| NV)', r'%±', r'% Đã chụp', r'%\s?ĐÃ CHỤP', r'Tỷ trọng']
MAX = 100  # bảng chi tiết dài hơn: giữ thứ tự của App


def _x(c):
    return ' '.join(str((c or {}).get('x') or '').split())


def so(s):
    """'1.330,4%' / '42.5%' / '+12,0%' → số; không phải % → None."""
    m = re.fullmatch(r'([+-]?)([\d.,]+)\s*%', s)
    if not m:
        return None
    v = m[2].replace('.', '').replace(',', '.') if ',' in m[2] or re.fullmatch(r'\d{1,3}(\.\d{3})+', m[2]) else m[2]
    try:
        return float(v) * (-1 if m[1] == '-' else 1)
    except ValueError:
        return None


def _cot(t, uu_tien):
    h = t.get('h') or []
    if len(h) == 2 and h[0] and re.match(r'(tổng|total)', _x(h[0][-1]), re.I) and _x(h[1][-1]).startswith('%'):
        return -1  # Performance NV × ngành: nhóm cột cuối là TỔNG
    if len(h) != 1:
        return None
    ten = [_x(c) for c in h[0]]
    if any(x in ('Tháng', 'Chỉ số', 'KPI') for x in ten[:2]):
        return None  # theo thời gian / danh sách KPI: giữ thứ tự
    for p in ([uu_tien] if uu_tien else []) + _COT:
        i = [i for i, x in enumerate(ten) if re.match(p, x)]
        if i:
            return i[-1]
    return None


def _tong(r):
    return any(_x(c).lower().startswith(('tổng', 'total')) for c in r[:3])


def xep(items, uu_tien=None):
    """Xếp tại chỗ mọi bảng trong items (cả trong hộp / mục mở rộng). → số bảng đã xếp."""
    n = 0
    for t in items:
        if t.get('ch'):
            n += xep(t['ch'], uu_tien)
        b = t.get('b')
        if t.get('t') != 'tbl' or not b or len(b) > MAX or any((c or {}).get('rs', 1) > 1 or (c or {}).get('cs', 1) > 1 for r in b for c in r):
            continue
        i = _cot(t, uu_tien)
        than = [r for r in b if not _tong(r)]
        if i is None or len({len(r) for r in b}) != 1 or len(than) < 2:
            continue
        v = [so(_x(r[i])) for r in than]
        if all(x is None for x in v):
            continue
        than = [r for _, r in sorted(zip(v, than), key=lambda p: (p[0] is None, p[0] or 0))]  # không có % → cuối bảng
        if _x(t['h'][0][0]).upper() in ('#', 'STT') and all(_x(r[0]).isdigit() for r in than):
            than = [[{**r[0], 'x': str(k + 1)}, *r[1:]] for k, r in enumerate(than)]
        t['b'] = than + [r for r in b if _tong(r)]
        n += 1
    return n
