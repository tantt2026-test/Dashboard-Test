"""Hiểu câu nhắn: báo cáo nào, nhân viên nào, ngày nào. Không dùng AI → không bịa."""
import datetime as dt
import re
import unicodedata

ALIAS = {  # cụm từ (không dấu) → mã báo cáo; cụm dài xét trước
    'TURNOVER': ['turnover', 'doanh so', 'ds'], 'PC_BT': ['pc bt', 'pc binh thuong', 'pc thuong', 'so don hang', 'don hang'],
    'LPPC': ['lppc', 'lppc tru meat', 'lppc tru thit'], 'LPPC_MEAT': ['lppc meat', 'lppc thit', 'lppc xuc xich'], 'ASO_ALL': ['aso all', 'aso tong', 'tong aso', 'do bao phu', 'bao phu', 'aso'],
    'ASO_FOCUS': ['aso focus', 'tran xanh'], 'ASO_FOCUS_2': ['aso focus 2', 'tran vang'],
    'PC_ON': ['pc on', 'pc kenh on', 'don hang on', 'don hang kenh on', 'don on'], 'NEW_OUTLET_ON': ['tao moi', 'mo moi', 'tao moi kenh on', 'mo moi kenh on', 'tao moi on', 'mo moi on', 'kh mo moi', 'kh tao moi', 'khach mo moi'], 'COMBO': ['don hang combo', 'dh combo', 'don combo', 'combo'],
    'SUMMARY': ['tong hop', 'tong hop kpi', 'kpi tong hop', 'tong quan', 'kpi'], 'VISIT': ['vieng tham', 'lich vieng tham', 'visit'],
    'MBS_BRAND': ['hoi vien', 'mbs', 'hv'], 'PERFORMANCE': ['hieu suat'], 'DISPLAY': ['bao cao trung bay', 'trung bay'],
    'PERF_CAT': ['performance'], 'WEEKLY_PREVIEW': ['weekly', 'weekly preview', 'bao cao tuan', 'tuan'], 'SUP_TLX': ['thap lua xuan', 'doi phieu'], 'MUC_TIEU_NGAY': ['muc tieu ngay', 'muc tieu'],
}
STOP = set('bao cao bc xem cho tao toi minh em anh chi cua la gi ngay thang hom nay bao nhieu so lieu gui di nha nhe voi bot'.split())

# tên gọi chung chung: câu có thêm tên báo cáo cụ thể hơn thì báo cáo đó thắng ("đơn hàng combo" = Combo, không phải Số đơn hàng)
CHUNG = {'doanh so', 'ds', 'don hang', 'so don hang', 'aso', 'bao phu', 'do bao phu', 'kpi', 'tong hop', 'tong quan', 'muc tieu', 'tuan'}
# ô 🔍 trả lời được câu hỏi về 2 loại số này → chỉ ra báo cáo khi gọi đúng tên, còn lại để hỏi tự do
HOI_DUOC = {'doanh so', 'ds', 'don hang', 'so don hang', 'trung bay', 'bao cao trung bay', 'muc tieu', 'tuan'}
# chữ đệm / chữ hỏi đi kèm tên báo cáo ("kết quả … như thế nào", "… ai thấp nhất") — không phải tên người
DEM = set('''ket qua tinh hinh nhu the nao ra sao roi vay a oi ha he hen nhi dau chi tiet coi check kiem tra giup ho dum gium can muon biet hoi ve
  team doi toan ca tong cong theo tung moi nv nvbh nhan vien ddkd ai nguoi ban dua nhat cao thap nhieu it tot te kem yeu gioi manh cham dung cuoi bang top bottom
  co khong ko chua da duoc dat phat sinh ra len dang con thieu hien tai gio moi den toi may luy ke mtd ty le phan tram
  doanh so ds don dh hang kh khach chi tieu target kpi ct bao cao ngay dang thuc hien lam an the va cung nua luon thi la gui cap nhat moi nhat ngon tien truoc gio xuat sac dan dau doi so het duoi tu khi nua vay kenh xep hang mo'''.split())

SP_THUONG = set('gia vi hoa my pham phuc long tra bia thit che bien trung bay tong hop aso dat chi tieu vung asm gsbh ddkd cv dau thung thuong'.split())  # có trong tên báo cáo thưởng nhưng không đủ để hiểu là hỏi thưởng
CAP = ('ASO_FOCUS', 'ASO_FOCUS_2')  # 2 trận đi chung 1 ảnh mẫu


def norm(s):
    s = unicodedata.normalize('NFD', str(s).lower().replace('đ', 'd'))
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9/]+', ' ', s)).strip()


def _cut(q, phrase):
    new = re.sub(rf'(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])', ' ', q, count=1)
    return (re.sub(r'\s+', ' ', new).strip(), True) if new != q else (q, False)


def parse_date(q, today):
    """→ (câu còn lại, date | None). Ném ValueError nếu ngày không có thật."""
    m = re.search(r'(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])', q)
    if m:
        d, mo, y = int(m[1]), int(m[2]), m[3]
        if y:
            day = dt.date(int(y) + (2000 if len(y) == 2 else 0), mo, d)
        else:
            day = dt.date(today.year, mo, d)
            if day > today:
                day = dt.date(today.year - 1, mo, d)
        return (q[:m.start()] + ' ' + q[m.end():]).strip(), day
    for w, k in (('hom qua', 1), ('hom kia', 2), ('hom nay', 0)):
        q, ok = _cut(q, w)
        if ok:
            return q, today - dt.timedelta(days=k)
    return q, None


def _alias():
    """(tên gọi, mã báo cáo): tên cụ thể trước tên chung, dài trước ngắn."""
    return sorted(((a, c) for c, v in ALIAS.items() for a in v), key=lambda x: (x[0] in CHUNG, -len(x[0])))


def _thuong(q):
    """Hỏi báo cáo thưởng ('thưởng bia'), không phải 'PC bình thường'."""
    return _cut(re.sub(r'\b(binh|pc) thuong\b', ' ', q), 'thuong')[1]


def find_report(q, reports):
    """→ (câu còn lại, report | None). reports: [{'code','name'}] theo menu App.py tháng đó."""
    by = {r['code']: r for r in reports}
    m = re.match(r'^(?:bao cao |bc )?(?:so )?(\d{1,2})(?= |$)', q)
    if m:
        for r in reports:
            if r['name'].startswith(m[1] + '.'):
                return q[m.end():].strip(), r
    # báo cáo thưởng đổi tên mỗi tháng → dò theo chữ trong tên ("thưởng bia", "thưởng gia vị")
    if _thuong(q):
        for w in ('tong hop thuong', 'tong thuong'):
            rest, ok = _cut(q, w)
            if ok:
                return rest, by.get('SUP_TONG')
        rest = _cut(re.sub(r'\b(xuc xich|meat)\b', 'thit', re.sub(r'\b(hpc|hoa pham)\b', 'hoa my pham', re.sub(r'\bdau thung\b', ' ', q))), 'thuong')[0]
        best = None
        for r in reports:
            if not r['code'].startswith('SUP_') or r['code'] == 'SUP_TONG':
                continue
            words = set(norm(r['name']).split()) - {'thuong', 'ddkd', 'gsbh', 'cv', 'dau', 'thung', 'vung', 'dat', 'chi', 'tieu'}
            hit = [w for w in rest.split() if w in words and w not in STOP]
            if not set(hit) - DEM:  # 'thưởng ai thấp nhất' không phải 'Thắp lửa xuân'
                continue
            if {'phuc', 'long'} <= set(hit):  # 'Long thưởng Phúc Long': chỉ lấy cụm 'phúc long', chừa tên bạn Long
                hit = ['tra', 'phuc', 'long'] if _cut(rest, 'tra phuc long')[1] else ['phuc', 'long'] if _cut(rest, 'phuc long')[1] else hit
            if hit and (best is None or len(hit) > len(best[1])):
                best = (r, hit)
        if best:
            rest, ok = _cut(rest, ' '.join(best[1]))  # liền nhau thì cắt cả cụm ('Bảo Long thưởng Phúc Long' không mất tên Long)
            for w in [] if ok else best[1]:
                rest = _cut(rest, w)[0]
            return rest, best[0]
        return rest, by.get('SUP_TONG')
    for al, code in _alias():
        if code in by:
            rest, ok = _cut(q, al)
            if ok:
                for a in sorted((a for c in (CAP if code in CAP else (code,)) for a in ALIAS[c]), key=len, reverse=True):
                    if a not in CHUNG:  # "ASO Focus Trận Xanh - Trận Vàng": các tên khác của cùng báo cáo
                        rest = _cut(rest, a)[0]
                return rest, by[code]
    # tên chương trình không có chữ "thưởng" ("thắp lửa xuân") → cần khớp từ 2 chữ trở lên
    if len(q.split()) >= 2:
        for r in reports:
            if r['code'].startswith('SUP_'):
                hit = [w for w in norm(r['name']).split() if len(w) > 1 and w in q.split() and w not in STOP | SP_THUONG]
                if len(hit) >= 2:
                    for w in hit:
                        q = _cut(q, w)[0]
                    return q, r
    return q, None


def find_nv(q, names):
    """→ (câu còn lại, [tên khớp]) — khớp phần đuôi tên dài nhất ('bích trâm' → Nguyễn Thị Bích Trâm)."""
    best, hits = 0, []
    for n in names:
        w = norm(n).split()
        for i in range(len(w)):
            tail = ' '.join(w[i:])
            if _cut(q, tail)[1]:
                k = len(w) - i
                if k > best:
                    best, hits, cut = k, [n], tail
                elif k == best:
                    hits.append(n)
                break
    return (_cut(q, cut)[0] if hits else q), hits


def leftover(q):
    return [w for w in q.split() if w not in STOP]


def goi_ten(q, reports):
    """Câu nói có nhắc tên 1 báo cáo mà ô 🔍 không trả lời được ("kết quả ĐH Combo … như thế nào") → được bỏ qua chữ đệm."""
    if _thuong(q):
        return True
    co = {r['code'] for r in reports}
    al = next((a for a, c in _alias() if c in co and _cut(q, a)[1]), None)
    return bool(al) and al not in HOI_DUOC


def nhieu_bao_cao(q, reports):
    """Gọi từ 2 báo cáo trong 1 câu ("gửi Combo và ASO Focus hôm nay") → [(câu riêng từng báo cáo)]; còn lại → []."""
    co, ten, rest = {r['code'] for r in reports}, [], q
    if _thuong(q):
        return []
    for _ in range(6):
        al, code = next(((a, c) for a, c in _alias() if c in co and a not in CHUNG | HOI_DUOC and _cut(rest, a)[1]), (None, None))
        if not al:
            break
        ten.append(al)
        rest = find_report(rest, [r for r in reports if r['code'] == code])[0]
    return [f'{a} {rest}'.strip() for a in ten] if len(ten) > 1 else []


def chua_hieu(left):
    """Chữ còn lại sau khi tách câu hỏi mà bot không biết nghĩa."""
    return [w for w in left.split() if w not in STOP and w not in DEM and not w.isdigit()]
