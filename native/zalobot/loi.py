"""Cách nói chuyện của em bot với Anh (Tân chốt 14/12/2026): mềm mại, thân mật như người thật, luôn gọi 'Anh' xưng 'em';
Anh nói gửi sai → xin lỗi và hỏi lại cho rõ. Câu chữ soạn sẵn, chỉ thay lời dẫn: con số lấy nguyên từ kết quả tính."""
import datetime as dt
import random
import re

import ngay
import query

CHUA_HIEU = 'Dạ em chưa hiểu'
_vua = []  # các câu vừa dùng, để không lặp lại


def chon(ds):
    moi = [x for x in ds if x not in _vua] or ds
    x = random.choice(moi)
    _vua.append(x)
    del _vua[:-12]
    return x


def buoi(now=None):
    h = (now or dt.datetime.now()).hour
    return 'sáng' if h < 11 else 'trưa' if h < 13 else 'chiều' if h < 18 else 'tối'


# ---------- lời dẫn cho ảnh ----------
_DAN = ['Dạ, em gửi Anh {gi} {luc} đây ạ.', 'Dạ có ngay đây Anh, {gi} {luc} ạ.', 'Dạ Anh, em vừa tổng hợp xong {gi} {luc}, Anh xem giúp em nha.',
        'Dạ em đây ạ! {Gi} {luc} em để trong hình, Anh xem thong thả nha.', 'Dạ, {gi} {luc} em gom lại gọn gàng trong hình rồi, Anh xem nha.',
        'Dạ Anh chờ em xíu… xong rồi đây ạ, {gi} {luc}.', 'Dạ vâng, em mời Anh xem {gi} {luc} ạ.']
_DAU_BANG = ['Dẫn đầu là {ten} với {so}, làm đẹp lắm Anh ạ.', 'Người tỏa sáng nhất là {ten}, {so} đó Anh.', '{ten} đang chạy tốt nhất với {so}, Anh khen một câu cho có lửa nha.', 'Cao nhất là {ten}: {so} ạ.']
_CUOI_BANG = ['{ten} đang chậm nhất, mới {so}. Anh động viên thêm giúp em nha.', 'Thấp nhất lúc này là {ten} với {so}, Anh để mắt giúp em ạ.', '{ten} còn đuối nhất, {so}. Chắc cần Anh tiếp thêm chút sức ạ.', 'Em hơi lo cho {ten}, mới {so} thôi Anh ạ.']


def _luc(nhan, cap):
    today = dt.date.today()
    if m := re.fullmatch(r'(\d\d)/(\d\d)', nhan):
        d = (int(m[1]), int(m[2]))
        for k, t in ((0, 'hôm nay'), (1, 'hôm qua')):
            x = today - dt.timedelta(days=k)
            if d == (x.day, x.month):
                return f'{t} ({nhan})'
        return 'ngày ' + nhan
    if nhan.endswith('MTD'):
        m = re.search(r'\(tới (\d\d/\d\d)\)', cap)
        return 'từ đầu tháng' + (f' tới {m[1]}' if m else ' tới nay')
    if m := re.fullmatch(r'T(\d+)', nhan):
        return 'tháng ' + m[1]
    if m := re.match(r'(.+?) so (.+)', nhan):
        return f'{_luc(m[1], cap)} so với {_luc(m[2], cap)}'
    return nhan


_CHI_SO = {'Trưng bày': 'kết quả trưng bày', 'Doanh số': 'doanh số', '% TH Chỉ tiêu': 'tỷ lệ đạt chỉ tiêu', 'Chỉ tiêu DS': 'chỉ tiêu doanh số', 'Số đơn': 'số đơn hàng', 'Số KH mua': 'số khách mua', 'KH chưa mua': 'danh sách khách chưa mua',
           'KH rớt (kỳ trước có mua, kỳ này chưa)': 'danh sách khách rớt'}


def tach_ten(dong, cap=''):
    """'📊 Doanh số · Omachi · 14/12 · theo NV · % thấp → cao' → ('doanh số Omachi theo từng NV', 'hôm nay (14/12)') | None."""
    p = [x.strip() for x in re.sub(r'\s*\(tới [\d/]+\)\s*$', '', dong.lstrip('📊 ')).split(' · ')]
    if p[0] not in _CHI_SO:
        return None
    gi, luc = [_CHI_SO[p[0]]], ''
    for x in p[1:]:
        if re.fullmatch(r'(\d\d/\d\d|T\d+( MTD)?)( so (\d\d/\d\d|T\d+( MTD)?))?', x):
            luc = _luc(x, dong)
        elif x == 'các tháng':
            luc = 'qua các tháng'
        elif '→' in x or x in ('tất cả CT', 'theo KH'):
            continue
        elif x.startswith('NV '):
            gi.append('của ' + x[3:])
        elif x.startswith('theo '):
            gi.append(x.replace('theo NV', 'theo từng NV'))
        else:
            gi.append(x)
    return ' '.join(gi), luc


def _noi_bat(cap):
    """Câu nhận xét 1 người cao / thấp nhất, đọc từ phần tóm tắt đã có trong lời nhắn. Không chắc → ''."""
    m = re.search(r'(🏆|📉)([^\n]*):\n((?:(?:•|\d+\.) [^\n]+\n?)+)', cap)
    if not m or 'theo NV' not in cap.split('\n')[0] or 'Tăng' in m[2]:
        return ''
    theo_ds, ds = 'Doanh số' in m[2], []
    if ' | ' in m[3]:
        return ''
    for ln in m[3].strip().split('\n'):
        x = re.match(r'(?:•|\d+\.) ([^:]+): (.+)', ln)
        if not x:
            return ''
        ty = re.findall(r'(-?[\d.]+(?:,\d+)?)%', x[2])
        so = re.findall(r'-?[\d.]+(?:,\d+)?', x[2])
        v = (so if theo_ds or not ty else ty)
        if not v:
            return ''
        n = float(v[0 if theo_ds or not ty else -1].replace('.', '').replace(',', '.'))
        doc = re.sub(r' tr\b', ' triệu', re.sub(r' / CT ([\d.,]+) tr = ([\d.,]+%)', r', đạt \2 chỉ tiêu', x[2]))
        ds.append((n, x[1].strip(), doc))
    cao = m[1] == '🏆'
    n, ten, doc = (max if cao else min)(ds, key=lambda t: t[0])
    if sum(t[0] == n for t in ds) > 1 or cao and n <= 0:  # đồng hạng → không chọn đại 1 người
        return ''
    return chon(_DAU_BANG if cao else _CUOI_BANG).format(ten=ten, so=doc)


def chu_de(cap):
    """→ (đang nói về gì, lúc nào, phần còn lại của lời nhắn)."""
    dong, _, con = cap.partition('\n')
    con = con.strip('\n')
    if t := tach_ten(dong, cap):
        return *t, con
    if m := re.match(r'👤 (.+?)(?: • ngày (\d\d/\d\d))?$', dong):
        return f'kết quả của {m[1]}', _luc(m[2], '') if m[2] else '', con
    if dong.startswith('🏪'):
        return 'thông tin khách ' + re.sub(r'^🏪 (KH )?', '', dong), '', con
    if dong.startswith('🔎'):
        return 'những chỗ em tìm thấy', '', cap
    m = re.search(r'(?:ngày|tuyến) (\d\d/\d\d)', dong) or re.search(r'Ngày (\d\d/\d\d)', cap)
    ten = re.sub(r'^BÁO CÁO ', '', re.sub(r'^\W*(\d+\.)?\s*', '', dong.split(' • ')[0]).strip())
    cua = re.search(r'\nNgày [\d/]+ • (?!Cả team)([^•\n]+?) •', cap)
    return f'báo cáo {ten}' + (f' của {cua[1]}' if cua else ''), _luc(m[1], '') if m else '', cap


def dan(cap, chao=''):
    """Lời nhắn kèm ảnh → thêm lời dẫn như người nói."""
    gi, luc, than = chu_de(cap)
    s = chon(_DAN).format(gi=gi, Gi=gi[:1].upper() + gi[1:], luc=luc)
    s = re.sub(r' +([,.])', r'\1', re.sub(r' +', ' ', s))
    nb = _noi_bat(cap)
    return '\n\n'.join(x for x in ((chao + s).strip(), nb, than) if x)


# ---------- lời chữ ----------
_CH = ['Dạ em chưa hiểu ý Anh lắm ạ 🙏 Anh muốn xem báo cáo hay sản phẩm nào, của ai và ngày nào, Anh nhắn rõ thêm giúp em một chút nha.',
       'Dạ em chưa hiểu câu này, Anh thương em nói rõ hơn xíu nha 🙏 Anh đang hỏi về báo cáo nào, sản phẩm nào, hay của bạn NV nào ạ?',
       'Dạ em chưa hiểu hết ý Anh, em không dám đoán bừa kẻo gửi sai số ạ. Anh cho em thêm tên báo cáo (hoặc sản phẩm) và ngày nha Anh.']
_VD = ['“nay ai bán Omachi nhiều nhất”', '“combo hôm qua sao rồi”', '“doanh số của Thơm hôm nay”', '“KH nào chưa mua nước mắm”', '“hội viên hôm nay”', '“ai đạt chỉ tiêu thấp nhất tháng này”']


def chu(s):
    """Tin chữ của bot → lời mềm hơn."""
    if s.strip() == CHUA_HIEU:
        return f'{chon(_CH)}\n\nVí dụ Anh nhắn: {" hoặc ".join(random.sample(_VD, 2))} là em hiểu liền.'
    if s.startswith('Dạ chưa có số: '):
        t = tach_ten(s[15:].rstrip('.'))
        if t:
            return chon(['Dạ Anh ơi, {gi} {luc} chưa ghi nhận số nào ạ. Có phát sinh là em báo Anh được ngay.', 'Dạ em tìm kỹ rồi mà {gi} {luc} vẫn còn trống Anh ạ, chưa có đơn nào.']).format(gi=t[0].replace(' theo từng NV', ''), luc=t[1])
    if s.startswith('📊 BÁO CÁO KPI'):
        return 'Dạ đây là những gì em xem được cho Anh ạ, Anh cần mục nào cứ nhắn em nha.\n\n' + s
    if m := re.match(r'📊 (\d+/\d+) NV chưa bán: (.+)', s):
        return f'Dạ Anh, còn {m[1]} bạn chưa bán {m[2].replace(" · ", " ")} ạ:' + s[m.end():]
    if m := re.match(r'Dạ cả (\d+) NV đều đã có bán: (.+)\.$', s):
        return f'Dạ Anh yên tâm, cả {m[1]} bạn đều đã bán được {m[2].replace(" · ", " ")} rồi ạ 🎉'
    if s.startswith('📊 '):
        dong, _, con = s.partition('\n')
        t = tach_ten(dong)
        return f'Dạ, {t[0]} {t[1]} đây Anh:\n{con}' if t else 'Dạ Anh, ' + s
    if s.startswith('🔎'):
        return 'Dạ em tìm được mấy kết quả gần giống, Anh xem đúng người nào thì nhắn lại giúp em nha.\n\n' + s
    return s


# ---------- trò chuyện ----------
def tro_chuyen(q, now=None):
    """Câu chào hỏi / khen / chúc → câu đáp; không phải → None. q: câu đã bỏ dấu."""
    w = set(q.split())
    b = buoi(now)
    if re.fullmatch(r'(em |bot |chao |hi |hello |alo |xin |anh |a |buoi |sang |trua |chieu |toi |bot oi|em oi|oi|e |good |morning )*(em|bot|chao|hi|hello|alo|xin chao|oi|morning|sang|trua|chieu|toi)', q) and w & {'chao', 'hi', 'hello', 'alo', 'oi', 'morning'}:
        return chon([f'Dạ em chào Anh buổi {b} ạ! Anh cần em xem số nào, Anh cứ nhắn nha.', f'Dạ em nghe đây Anh! Buổi {b} của Anh thế nào rồi ạ? Cần số gì Anh gọi em liền nha.', 'Dạ em đây ạ! Anh muốn xem doanh số, combo hay hội viên để em gửi nha.'])
    if re.search(r'\b(ngu ngon|di ngu|nghi som)\b', q) and not re.search(r'\b(ban|nam|ai|nao|ds|doanh)\b', q):  # 'Nam Ngư ngon nhất' không phải chúc ngủ ngon
        return chon(['Dạ Anh ngủ ngon nha! Mai 7:30 em gửi báo cáo đầu ngày cho Anh như mọi bữa ạ.', 'Dạ chúc Anh ngủ thật sâu, việc canh số cứ để em lo ạ.'])
    if re.search(r'\ban (com|sang|trua|toi|gi)( gi)? chua\b', q):
        return 'Dạ em chỉ ăn số liệu thôi Anh ơi 😄 Anh nhớ ăn uống đúng bữa nha!'
    if re.search(r'\b(khoe khong|khoe ko)\b', q):
        return chon(['Dạ em vẫn khỏe, cảm ơn Anh đã hỏi thăm em ạ. Anh cũng giữ sức nha!'])
    if re.fullmatch(r'(em|bot|may) (la ai|ten gi|ten la gi|lam duoc gi|biet lam gi|lam gi duoc)', q):
        return 'Dạ em là trợ lý số liệu của Anh ạ. Em lo phần doanh số, combo, ASO, hội viên, trưng bày, thưởng… Anh hỏi như nói chuyện bình thường là được, còn muốn xem danh sách thì Anh nhắn “menu” nha.'
    if re.fullmatch(r'(em |bot |qua |lam |tra loi |gioi |tot |hay |ngon |chinh xac |dung |roi |ok |oke |duoc |vay |the |moi |chuan |lam tot )*(gioi|tot|hay|ngon|chinh xac|dung|chuan|ok|oke|duoc|okie)( (qua|lam|roi|em|vay|do|day|nha|ghe))*', q):
        return chon(['Dạ được Anh khen em vui cả ngày luôn ạ 😊', 'Dạ em cảm ơn Anh! Cần gì nữa Anh cứ gọi em nha.', 'Dạ Anh! Đúng ý Anh là em mừng rồi ạ.'])
    return None


def cam_on():
    return chon(['Dạ Anh!', 'Dạ Anh! Có gì Anh cứ gọi em nha.', 'Dạ Anh! Giúp được Anh là em vui rồi ạ.', 'Dạ Anh! Em luôn ở đây ạ.', 'Dạ Anh! Chúc Anh buổi {b} thật nhiều năng lượng nha.']).format(b=buoi())


# ---------- Anh nói gửi sai ----------
_SAI = re.compile(r'\b(?:(?:em |bot |may )?(?:gui|tra loi|hieu|lam|tinh|bao|lay|ra|chay|bi|dua|noi)? ?(?:sai|nham|lon)(?: (?:ket qua|bao cao|so lieu|so|ngay|ten|nguoi|nhan vien|nv|san pham|y|cau hoi|bet|het|be bet|roi|rui|cmnr|thang|y anh|cua anh|a|nha|kia|het roi))*'
                  r'|(?:khong|chua|dau co|dau) (?:dung|phai|trung)(?: (?:cai nay|cai do|bao cao nay|cau nay|vay|the|roi|y anh|y|dau|ket qua|so lieu|so|nay|nhu vay))*|lac de|tra loi (?:bay|tao lao|linh tinh|lung tung)|gui (?:bay|tao lao|linh tinh|lung tung))\b')
_DUOI = re.compile(r'(?:[\s,.!?]+(?:mà|ma|chứ|chu|cơ|co|nha|nhé|nhe|em|bro|bot|ạ|á|đi|di|vậy|vay|nè|ne|ơi|oi|thì sao|thi sao))+[\s,.!?]*$', re.I)
_NOI = re.compile(r'^(?:(?:roi|em|oi|a|ma|y|anh|bro|la|hoi|can|muon|noi|bao|xem|phai|gui|lai|cho|cai nay|cai kia|co|cai|do|di|nha|bot|khong|chu|cua|minh|tui|tao|kiem tra|coi|ky|sao|vay|the|nua|hoai|qua|ket qua|so|bao cao|dang|thi|moi|dung)\b\s*)+')


def phan_nan(text):
    """Anh nói bot gửi sai → phần yêu cầu đúng đi kèm ('' nếu Anh chưa nói rõ); không phải lời chê → None."""
    q = query.norm(text)
    m = _SAI.search(q)
    if not m or re.search(r'\b(ai|nv nao|bao nhieu|sai tuyen|sai lich|sai gps)\b', q[:m.start()]) or len(q[:m.start()].split()) > 5:
        return None
    tu, cat = text.split(), len(query.norm(q[:m.end()]).split())
    if len(query.norm(text).split()) != len([w for w in tu if query.norm(w)]):  # chữ dính dấu câu → cắt theo câu không dấu
        sau = q[m.end():].strip()
    else:
        sau = ' '.join([w for w in tu if query.norm(w)][cat:])
    return gon(sau)


def gon(sau):
    """'rồi em ơi, ý anh là hôm qua mà' → 'hôm qua'."""
    sau = ' '.join(w for w in sau.split() if query.norm(w))
    while k := _NOI.match(query.norm(sau) + ' '):
        sau = ' '.join(sau.split()[len(k[0].split()):])
        if not sau:
            break
    return _DUOI.sub('', sau).strip(' ,.:;!?')


XIN_LOI = ['Dạ em xin lỗi Anh, em hiểu sai ý Anh rồi. Em gửi lại liền đây ạ.', 'Dạ lỗi của em, Anh bỏ qua cho em nha. Em làm lại đúng ý Anh đây ạ.', 'Dạ em xin lỗi Anh nhiều ạ, để em sửa ngay.']


def xin_loi_hoi(truoc, hieu):
    s = chon(['Dạ em xin lỗi Anh, em gửi chưa đúng ý Anh rồi ạ 🙏', 'Dạ lỗi của em, làm Anh mất công rồi. Em xin lỗi Anh nha 🙏', 'Dạ em xin lỗi Anh, chắc em hiểu nhầm mất rồi ạ 🙏'])
    if truoc:
        s += f'\n\nLúc nãy Anh hỏi “{truoc}”' + (f', em lại hiểu thành {hieu}.' if hieu else '.')
    return s + '\n\nAnh chỉ giúp em chỗ cần sửa nha:\n• Báo cáo hay sản phẩm nào ạ?\n• Của cả team hay của riêng bạn nào?\n• Số hôm nay, hôm qua hay từ đầu tháng?\n\nAnh nhắn lại một câu thôi (ví dụ “hôm qua” hoặc “của Thơm”) là em gửi lại liền ạ.'


_CON = re.compile(r'^(?:thế còn|the con|vậy còn|vay con|còn|con|thế|vậy)\s+|\s+(?:thì sao|thi sao|sao rồi|sao roi|thế nào|the nao|sao)$', re.I)


def noi_tiep(truoc, moi, names, sps, sau_sai=False):
    """Câu ngắn nối theo câu trước ('còn hôm qua?', 'của Thơm', 'còn Omachi thì sao') → câu đầy đủ; không phải → None."""
    if not truoc or len(moi.split()) > 8:
        return None
    today = dt.date.today()
    t = _DUOI.sub('', moi) or moi
    for _ in range(3):
        t = _CON.sub('', t).strip(' ,.?!')
    co_con = t != (_DUOI.sub('', moi) or moi).strip(' ,.?!') or bool(re.search(r'thì sao|thi sao', moi, re.I))
    r, d = ngay.tach(t, today)
    lk = ngay.luy_ke(t)
    if lk:
        r = re.sub(r'(?:của |cua )?(?:tháng|thang) (?:này|nay|trước|truoc|rồi|roi|\d+)|đến nay|den nay|mtd', ' ', t, flags=re.I)
    chu_ngay = f' {d:%d/%m/%Y}' if d else ''
    if lk:
        chu_ngay = ' ' + ' '.join(re.findall(r'(?:tháng|thang) (?:này|nay|trước|truoc|rồi|roi|\d+)|đến nay|den nay|mtd', t, flags=re.I)[:1])
    q = query.norm(r)
    sp = next((s for s in sps if query._cut(q, s)[1] and not (len(s.split()) == 1 and query.find_nv(q, names)[0] == '')), None)  # 'mì ly', 'Phúc Long' là SP, không phải bạn Lý, bạn Long
    if sp:
        for s in sps:  # 'tăng lực 247' = 2 cụm
            q = query._cut(q, s)[0]
    q, nvs = query.find_nv(q, names)
    if sp:
        sp_chu = re.sub(r'^(?:của|cua)\s+', '', r.strip()) if not nvs else sp
    if set(q.split()) - query.STOP - {'team', 'ca', 'thi', 'con', 'nv', 'nhan', 'vien', 'san', 'pham', 'tat'}:
        return None  # còn ý khác → là câu hỏi mới
    team = 'team' in q.split()
    if nvs or sp or team:
        if not (co_con or sau_sai or re.match(r'(của|cua) ', moi, re.I)) or len(nvs) > 1:
            return None
    elif not (d or lk):
        return None
    goc, d0 = ngay.tach(truoc, today)
    if chu_ngay:
        goc = _bo_thang(goc)
    elif d0:
        chu_ngay = f' {d0:%d/%m/%Y}'
    che = {}  # che tên SP: 'Phúc Long', 'mì ly' không phải tên NV Long, Lý
    for s in sps:
        w = goc.split()
        for i in range(len(w)):
            for n in range(1, len(s.split()) + 1):
                if query.norm(' '.join(w[i:i + n])) == s and s not in ('ly', 'long'):
                    che[f'zq{len(che)}q'] = ' '.join(w[i:i + n])
                    w[i:i + n] = [f'zq{len(che) - 1}q']
        goc = ' '.join(w)
    if nvs or team:
        for n in names:
            w = query.norm(n).split()
            for k in range(len(w)):
                goc, ok = _bo(goc, ' '.join(w[k:]))
                if ok:
                    break
        goc = re.sub(r'(?<!\w)(?:của|cua)\s*$', '', goc.strip())
        if nvs:
            goc = re.sub(r'(?<!\w)(?:ai|nv nào|nv nao|bạn nào|ban nao|nhân viên nào|nhan vien nao|đứa nào|dua nao|em nào|em nao|theo nv|từng nv|tung nv|(?:nhiều|nhieu|ít|it|cao|thấp|thap|tốt|tot|giỏi|gioi|mạnh|manh|yếu|yeu|kém|kem|tệ|te|ngon) (?:nhất|nhat)|cả team|ca team)(?!\w)', ' ', goc, flags=re.I)
        goc = f'{nvs[0]} {goc}' if nvs else goc + ' theo NV'
    for a, b in reversed(che.items()):
        goc = goc.replace(a, b)
    if sp:
        for s in sps:
            goc, _ = _bo(goc, s)
        goc = re.sub(r'\s+', ' ', goc).strip()
        co = re.search(r'\b(ban|mua|doanh so|ds|lay|phu)\b', query.norm(goc))
        cu = nvs or query.find_nv(query.norm(goc), names)[1]
        goc = f'{goc} {sp_chu}' if co else f'doanh số {sp_chu}' + (f' của {cu[0]}' if len(cu) == 1 else '')
    return re.sub(r'\s+', ' ', goc + chu_ngay).strip()


def _bo_thang(t):
    return re.sub(r'(?<!\w)(?:(?:tháng|thang) (?:này|nay|trước|truoc|rồi|roi|\d+)|t\d{1,2}|đến nay|den nay|mtd)(?!\w)', ' ', t, flags=re.I)


def _bo(text, cum):
    """Bỏ cụm từ (không dấu) khỏi câu, giữ nguyên dấu các chữ còn lại."""
    w, k = text.split(), len(cum.split())
    for i in range(len(w)):
        for n in range(1, k + 1):  # "b'fast" là 1 chữ gõ nhưng 2 chữ khi bỏ dấu
            if query.norm(' '.join(w[i:i + n])) == cum:
                return ' '.join(w[:i] + w[i + n:]), True
    return text, False


def giu_ngay(truoc, moi):
    """Anh chê sai rồi nói lại mà không nhắc ngày → vẫn là ngày của câu trước."""
    today = dt.date.today()
    d = ngay.tach(truoc or '', today)[1]
    if d and not ngay.luy_ke(moi) and not ngay.tach(moi, today)[1] and not re.search(r'\bT\d{1,2}\b', moi, re.I):
        return f'{moi} {d:%d/%m/%Y}'
    return moi


class Em:
    """Bọc Zalo cho tin Anh hỏi trực tiếp: lời dẫn trước ảnh đầu tiên, câu chữ mềm. Nhớ lại đã trả lời gì (self.hieu)."""

    def __init__(self, z, chao=''):
        self.z, self.typing, self.file, self.name = z, z.typing, z.file, getattr(z, 'name', '')
        self.chao, self.hieu, self.n, self.kq = chao, '', 0, ''

    def photo(self, chat, path, cap):
        dau = not re.match(r'Trang \d', cap) and not re.search(r' • [2-9]/\d', cap.split('\n')[0])
        goc, cap = cap, dan(cap, self.chao if not self.n else '') if dau else cap
        if dau:
            self.hieu = self.hieu or ' '.join(chu_de(goc)[:2]).strip()
        self.n, self.kq = self.n + 1, 'anh'
        return self.z.photo(chat, path, cap)

    def text(self, chat, s):
        self.kq = self.kq or ('hieu' if s.strip() != CHUA_HIEU else 'chua')
        if s.strip() == CHUA_HIEU and getattr(self, 'ai_hong', False):  # không phải Anh nói khó hiểu: em đang trục trặc
            return self.z.text(chat, 'Dạ em xin lỗi Anh, câu này em hiểu mà đường truyền của em đang trục trặc nên chưa tra kịp. Anh chờ em vài phút rồi nhắn lại giúp em nha.')
        return self.z.text(chat, chu(s))
