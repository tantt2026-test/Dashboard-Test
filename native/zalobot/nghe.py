"""Nghe câu nói ngoài đời: viết tắt, chữ đệm, khoảng trắng, lỗi gõ → câu chuẩn để các bước sau hiểu."""
import re

import query

_C = r'(?<![\w/%])(?:{})(?![\w/%])'
# viết tắt → chữ đủ (chỉ các chữ không trùng tên người / tên KH)
_TAT = [(r'h\.?\s?nay|hn|hnayy|hnai', 'hôm nay'), (r'h\.?\s?qua|hq', 'hôm qua'), (r'ntn|nt nào|như nào|nhu nao', 'như thế nào'), (r'bnh|bnhiu|bnhieu|bao nhiu|bao nhiu|bn|bao nhìu', 'bao nhiêu'),
        (r'đc|dc|đươc|đựơc|dươc', 'được'), (r'ko|kg|hok|hông|khong', 'không'), (r'kq', 'kết quả'), (r'nhìu|nhiu', 'nhiều'), (r'lun', 'luôn'), (r'rùi|rầu', 'rồi'), (r'sp', 'sản phẩm'),
        (r'nhân viên bán hàng|nvbh|ddkd|đdkd', 'nhân viên'), (r'ctiêu|c\.tiêu|chi tieu|chỉ tiu', 'chỉ tiêu'), (r'dso|d\.số|dthu|doanh sô|doanh sồ|doah số|doanh sốs', 'doanh số'), (r'đhàng|đh', 'đơn hàng'),
        (r'báo cao|bao cáo|b\.cáo', 'báo cáo'), (r'tphẩm', 'thực phẩm'), (r'hviên|hội viê?n', 'hội viên'), (r'tbay', 'trưng bày'), (r'tưởng|thưỡng|thửơng|thuởng|thưỏng|thưở|thửong|thưửng|thưng|thởng|thưởg|thưởn|htưởng|tưhởng|thởưng|thưnởg|thưởgn', 'thưởng'), (r'vthăm', 'viếng thăm')]
# luỹ kế trong tháng
_THANG = r'(?:tính |tinh )?(?:từ|tu) (?:đầu|dau) (?:tháng|thang)(?: (?:tới|đến|toi|den)(?: (?:nay|giờ|gio))?)?|(?:lũy|luỹ|luy) (?:kế|ke)(?: (?:tháng|thang)(?: (?:này|nay))?)?|(?:cộng|cong) (?:dồn|don)|mtd|(?:cả|ca|trong) (?:tháng|thang)(?: (?:này|nay))?'
_NGUOI = r'(?:anh|chị|chi|em|a|e|tao|tui|tôi|toi|mình|minh|bro|bot|sếp|sep)'
_DAU = re.compile(r'^(?:(?:dạ|da|alo|ê|hi|hello|này|ok|oke|à|uh|ừ|bot|em ơi|em oi|bro ơi|bro oi|bot ơi|bot oi|bro)[\s,.:!]+)+', re.I)
_XIN = re.compile(r'^(?!(?:em |bot )?(?:báo cáo|bao cao|bao phủ|bao phu|bao nhiêu|bao nhieu|cần thơ|hội viên|hoi vien|tổng hợp (?!giúp)|lấy lại)\b)(?:(?:em |bot )?(?:cho|check|chụp|chup|coi|xem|gửi|gui|gởi|goi|tìm|tim|lấy|lay|kiểm tra|kiem tra|báo|bao|tổng hợp giúp|muốn|muon|cần|can|hỏi|hoi(?! vien))'
                  rf'(?: (?:{_NGUOI[3:-1].replace('tao', 'tao(?! moi)')}|xem|coi|hỏi|hoi(?! vien)|biết|biet|gửi|gui|giúp|giup|giùm|gium|dùm|dum|hộ|ho|lại|lai|cái|cai))*\s+)', re.I)
_CUOI = re.compile(r'\s+(?:(?:(?:gửi|gui|gởi|cho|giúp|giup|giùm|gium|dùm|dum|hộ|ho)\s+)+(?:' + _NGUOI[3:-1] + r')(?:\s+(?:xem|coi))?|với|voi|nhỉ|nhi|nha|nhé|nhe|nhen|hen|hé|ha|hả|há|vậy|vay|thế|the(?= )|đi|di|em|bro|bot|nè|ne|ạ|luôn|luon|giùm|dùm|giúp|dum|gium|giup|ơi|oi|á|đó|do(?=$)|mà|ma|cơ|chứ|chu)$', re.I)
_TU_KHOA = re.compile(r'^(?:kh|khách|khach|khách hàng|khach hang|ch|cửa hàng|cua hang)\s', re.I)
_LENH = re.compile(r'^(?:hẹn|hen|đặt lịch|dat lich|cài lịch|cai lich|lịch$|lich$|lịch gửi$|xoá lịch|xóa lịch|xoa lich|thử lịch|thu lich|xem lịch|xem lich|bật|bat|tắt|tat|menu)\b', re.I)


def la_kh(text):
    """'kh Tạp Hóa 76/45/18' → đang tìm khách, số có gạch chéo không phải ngày."""
    return bool(_TU_KHOA.match(text))


def tim_kh(text):
    """Chỉ gõ tên / mã khách ('kh Cô Em', 'KH 2955754'), không phải hỏi về khách ('KH nào chưa mua…')."""
    return la_kh(text) and len(text.split()) <= 7 and not re.search(r'(?<!\w)(nào|nao|mua|chưa|chua|rớt|rot|bao|của|cua|lớn|lon|sao|trưng|trung|\?)(?!\w)|\?', text, re.I)


def chuan(text):
    """Câu nhắn → câu chuẩn. Lệnh (hẹn, lịch, bật / tắt…) giữ nguyên."""
    t = re.sub(r'\s+', ' ', text.replace('’', "'").replace('“', '').replace('”', '').replace('"', '')).strip(' ,.;:!?…')
    if not t or _LENH.match(t):
        return t or text.strip()
    for p, s in _TAT:
        t = re.sub(_C.format(p), s, t, flags=re.I)
    t = re.sub(r'(?<!nước )(?<!nuoc )(?<!\w)(?:tương|tuong)(?= (?:bia|gia v[iị]|(?:tr[aà] )?ph[uú]c long|tr[uư]ng b[aà]y|hpc|thịt|thit|xúc xích|xuc xich|thắp|thap|đầu thùng|dau thung|h[oó][aá] (?:mỹ |my )?ph[aẩ]m)(?!\w))', 'thưởng', t, flags=re.I)  # 'tương bia' = thưởng bia
    t = re.sub(r'(?<!\w)((?:tổng|tong)(?: (?:hợp|hop))?) (?:tương|tuong)(?!\w)(?! (?:ớt|ot|cà|ca)\b)', r'\1 thưởng', t, flags=re.I)
    t = re.sub(_C.format(_THANG), 'tháng này', t, flags=re.I)
    goc = t
    t = _DAU.sub('', t) or goc
    ten = _TU_KHOA.match(t) and len(t.split()) <= 5 and not re.search(r'\b(nào|nao|mua|chưa|chua|bán|ban|rớt|rot|chụp|chup)\b', t, re.I)  # 'kh Cô Em': giữ trọn tên
    if not ten:
        for _ in range(6):
            m = _CUOI.sub('', t).strip(' ,.;:!?…')
            if m == t or len(m.split()) < 2:
                break
            t = m
        m = _XIN.sub('', t)
        if m and m != t:
            t = m
    return t.strip(' ,.;:!?…') or goc


# ---------- lỗi gõ ----------
def _lech1(a, b):
    """Khác nhau đúng 1 lần gõ (thiếu / thừa / sai 1 chữ, đảo 2 chữ kề)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:] or a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:]
    return a[i + 1:] == b[i:] if len(a) > len(b) else a[i:] == b[i + 1:]


def _bac(a, b):
    """Mức tin cậy khi sửa a → b: 0 đảo 2 chữ kề, 1 gõ thiếu 1 chữ, 2 gõ thừa / sai 1 chữ."""
    return 0 if len(a) == len(b) and sorted(a) == sorted(b) else 1 if len(a) < len(b) else 2


_THUONG = re.compile(r'\b(gia vi|bia|hpc|hoa pham|my pham|trung bay|phuc long|lua xuan|thit|xuc xich|tong hop|dau thung|aso)\b')


def sua_ten(text, nv):
    """Họ tên NV từ 3 chữ, lệch 1 phím ở đúng 1 chữ → sửa luôn trước khi hiểu ('Tương Hoàng Giang' → Trương, không phải nước tương)."""
    w = text.split()
    n = [query.norm(x) for x in w]
    for ten in nv:
        t = ten.split()
        tn = [query.norm(x) for x in t]
        for k in range(len(t), 2, -1):
            for i in range(len(w) - k + 1):
                lech = [j for j in range(k) if n[i + j] != tn[len(t) - k + j]]
                if len(lech) == 1 and len(n[i + lech[0]]) >= 3 and _lech1(n[i + lech[0]], tn[len(t) - k + lech[0]]):
                    w[i + lech[0]] = t[len(t) - k + lech[0]]
                    return ' '.join(w)
    return text


def sua_go(text, biet, cac_ten, nv=()):
    """Câu không hiểu: chữ lệch 1 phím với đúng 1 tên / từ khoá (≥ 5 chữ cái) → sửa. → câu mới | None."""
    w = text.split()
    n = [query.norm(x) for x in w]
    goc = list(w)
    # tên NV từ 2 chữ: đúng hết, chỉ lệch 1 chữ ("Đình Cương" → Đình Chương)
    for ten in nv:
        t = ten.split()
        tn = [query.norm(x) for x in t]
        for k in range(len(t), 1, -1):
            for i in range(len(w) - k + 1):
                lech = [j for j in range(k) if n[i + j] != tn[len(t) - k + j]]
                if len(lech) == 1 and len(n[i + lech[0]]) >= 3 and _lech1(n[i + lech[0]], tn[len(t) - k + lech[0]]):
                    j = lech[0]
                    w[i + j] = t[len(t) - k + j]
                    n[i + j] = tn[len(t) - k + j]
    cau, ten_nv = ' '.join(n), {query.norm(x) for t in nv for x in t.split()}
    for i, x in enumerate(n):
        if w[i] != goc[i] or x == 'thuong':
            continue
        if len(x) >= 4 and x not in ten_nv and _lech1(x, 'thuong') and 'thuong' not in n and (_THUONG.search(cau) or i and n[i - 1] in ('binh', 'tong') or not {y for y in n if not re.search(r'\d', y)} - {x} - query.STOP - query.DEM - ten_nv) and not (i and n[i - 1] == 'dau' and x == 'thung'):
            w[i], n[i] = ("thường" if i and n[i - 1] == "binh" else "thưởng"), "thuong"
        elif len(x) >= 5 and x.isalpha() and x not in biet:
            c = sorted((_bac(x, t), t) for t in cac_ten if len(t) >= 5 and _lech1(x, t))
            if c and sum(b == c[0][0] for b, _ in c) == 1:
                w[i] = c[0][1]
    return ' '.join(w) if w != goc else None
