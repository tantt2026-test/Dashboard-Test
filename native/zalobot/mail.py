"""Mail Outlook (Outlook Web chạy ngầm bằng phiên Anh đăng nhập sẵn, chỉ ĐỌC) → AI tóm tắt → gửi riêng Anh Tân → Anh nhắn "duyệt N" → chụp Công văn gửi nhóm Công Văn.

Tân chốt 01/01/2027. Không gửi gì vào nhóm khi Anh chưa duyệt. Mọi file cấu hình / khoá chỉ nằm trên máy bot (HOME), không có trong repo:
  mail.json        {chat (chat riêng của Anh), nhom (nhóm Công Văn), bat, moc, so, ds{N: thư}}
  owa_state.json   phiên Outlook Web (cookie) Anh đăng nhập trên Mac rồi chép sang — chmod 600, không bao giờ in ra
  mail_token.json  khoá truy cập Outlook lấy từ Outlook Web (~24h)
  mail/<N>/        file đính kèm + nội dung thư đã tải
KHI BỊ OUT (cách làm đã chốt 01/01/2027):
  1. Microsoft chỉ hỏi "Chọn tài khoản" / "Duy trì đăng nhập?" → bot TỰ BẤM (_tu_dang_nhap), Anh không phải làm gì.
  2. Microsoft hỏi mật khẩu / xác thực 2 bước → bot nhắn riêng Anh. Anh cắm F-51C vào Mac, nhờ Claude chạy
     ~/.kpi_work/owa_pw/bin/python ~/.kpi_work/tools/owa_login.py  → Chrome mở Outlook, Anh tự đăng nhập + bấm "Duy trì đăng nhập",
     script chép phiên mới sang máy bot (owa_state.json). Bot không bao giờ lưu / gõ mật khẩu.
Hỏi tự do trong chat riêng ("có mail mới chưa đọc không?") → não AI dùng công cụ mail_tim / mail_doc / mail_dua_duyet (TOOLS dưới đây).
Lệnh (chat riêng): mail · đăng nhập mail · xem N · duyệt N · bỏ N · tắt mail · bật mail
Lệnh (trong nhóm Công Văn, tag bot): đặt nhóm công văn
"""
import base64
import contextlib
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import query

HOME = os.environ.get('KPI_BOT_HOME') or os.path.expanduser('~/.kpi_work/zalobot')
CFG, TOK, STATE, DIR = (os.path.join(HOME, f) for f in ('mail.json', 'mail_token.json', 'owa_state.json', 'mail'))
API = 'https://outlook.office.com/api/v2.0'
GIA_HAN = 8 * 3600  # mở lại Outlook Web ít nhất 8 tiếng/lần để Microsoft gia hạn phiên đăng nhập
CHU_KY = 180          # giây giữa 2 lần xem hộp thư
MAX_TEP = 25_000_000  # byte / file đính kèm
MAX_TRANG = 15        # trang / file PDF khi chụp
GIU = 60              # số thư giữ lại trong danh sách
KHOA = threading.RLock()
LICH = ('da huy', 'canceled', 'cancelled', 'da chap nhan', 'accepted', 'da tu choi', 'declined', 'du dinh', 'tentative', 'chap nhan tam thoi')  # thư trả lời / huỷ lịch họp
_log = print
_z = None


# ---------- file ----------
def _load(p, d):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def _save(p, v):
    tmp = p + '.tmp'
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False)
    os.replace(tmp, p)


def cfg():
    return _load(CFG, {})


def _sua(**kw):
    with KHOA:
        c = cfg()
        c.update(kw)
        _save(CFG, c)
        return c


# ---------- Outlook Web ----------
class HetPhien(Exception):
    """Phiên Outlook Web hết hạn / bị đăng xuất → Anh đăng nhập lại (trên Mac, nhờ Claude)."""


UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36'  # giống Chrome lúc Anh đăng nhập


def _http(url, data=None, headers=None, method=None, timeout=60, raw=False):
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            return (r.status, b) if raw else (r.status, json.loads(b or b'{}'))
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b or b'{}')
        except ValueError:
            return e.code, {'error': str(e.code)}


def _het_han(t):
    with contextlib.suppress(Exception):
        return json.loads(base64.urlsafe_b64decode(t.split('.')[1] + '=='))['exp']
    return time.time() + 3000


def mo_owa():
    """Mở Outlook Web chạy ngầm bằng phiên đã lưu (owa_state.json) → khoá truy cập Outlook (~24h) + lưu lại phiên vừa được Microsoft gia hạn."""
    st = _load(STATE, None)
    if not st:
        raise HetPhien('chưa có phiên')
    import render
    from playwright.sync_api import sync_playwright
    tok = {}
    with sync_playwright() as p:
        b = p.chromium.launch(**({'executable_path': render.CHROME} if os.path.exists(render.CHROME) else {'channel': 'chrome'}), args=render.CHROME_ARGS)
        try:
            ctx = b.new_context(storage_state=st, user_agent=UA)
            pg = ctx.new_page()

            def bat(r):
                a = r.headers.get('authorization', '')
                if a.startswith('Bearer ') and re.match(r'https://outlook\.(cloud\.microsoft|office\.com)/(owa|api)/', r.url):
                    tok.setdefault('t', a[7:])
            pg.on('request', bat)
            pg.goto('https://outlook.office.com/mail/', timeout=120000)
            het, tu_bam = time.time() + 120, False
            while 't' not in tok and time.time() < het:
                if 'login.' in pg.url:
                    tu_bam = True
                    if not _tu_dang_nhap(pg):
                        break
                pg.wait_for_timeout(1000)
            url = pg.url
            if tu_bam and tok:
                _log('mail: Microsoft hỏi lại, em tự bấm chọn tài khoản / duy trì đăng nhập xong')
            if tok:
                pg.wait_for_timeout(3000)
                _save(STATE, ctx.storage_state())
        finally:
            b.close()
    if not tok:
        raise HetPhien('bị đăng xuất' if 'login' in url else 'không lấy được khoá')
    _save(TOK, {'access': tok['t'], 'exp': _het_han(tok['t']) - 1800, 'luc': time.time()})
    _log('mail: đã mở Outlook Web, lấy khoá mới')
    return tok['t']


def _tu_dang_nhap(pg):
    """Microsoft hỏi lại như lúc Onetech: màn 'Chọn tài khoản' / 'Duy trì đăng nhập?' → tự bấm (không cần mật khẩu).
    Màn hỏi MẬT KHẨU hoặc XÁC THỰC 2 bước → False (dừng, nhắn Anh đăng nhập lại; bot không bao giờ gõ mật khẩu)."""
    for _ in range(15):
        if 'login.' not in pg.url:
            return True
        pg.wait_for_timeout(2500)
        with contextlib.suppress(Exception):
            if pg.locator('input[type=password]:visible, #idTxtBx_SAOTCC_OTC:visible, #idDiv_SAOTCAS_Title:visible, #idDiv_SAOTCC_Title:visible').count():
                return False
            the = pg.locator('#tilesHolder [data-test-id]:visible, #tilesHolder .table[role=button]:visible, [data-test-id$=".com"]:visible')
            if the.count():
                the.first.click()
                continue
            if pg.locator('#KmsiDescription, #KmsiCheckboxField, #idBtn_Back').count() and pg.locator('#idSIButton9:visible').count():
                with contextlib.suppress(Exception):
                    pg.locator('#KmsiCheckboxField').check(timeout=2000)
                pg.locator('#idSIButton9').click()
                continue
    return 'login.' not in pg.url


def _access(moi=False):
    t = _load(TOK, {})
    if not moi and t.get('access') and time.time() < t.get('exp', 0) and time.time() - t.get('luc', 0) < GIA_HAN:
        return t['access']
    return mo_owa()


def _thuong(v):
    """Outlook REST trả khoá kiểu PascalCase (Subject, From…) → đổi về kiểu Graph (subject, from…) cho phần còn lại dùng chung."""
    if isinstance(v, dict):
        return {(k[0].lower() + k[1:] if k[:1].isupper() else k): _thuong(x) for k, x in v.items()}
    return [_thuong(x) for x in v] if isinstance(v, list) else v


def _api(path, raw=False, lan=0):
    url = path if path.startswith('http') else API + path
    st, j = _http(url, headers={'Authorization': 'Bearer ' + _access(lan > 0), 'Accept': 'application/json',
                                'Prefer': 'outlook.body-content-type="html"'}, raw=raw, timeout=120)
    if st == 401 and lan == 0:
        return _api(path, raw, 1)
    if st != 200:
        raise RuntimeError(f"Outlook {st} {(j.get('error') or {}).get('code') if isinstance(j, dict) and isinstance(j.get('error'), dict) else ''}")
    return j if raw else _thuong(j)


def dang_nhap(z, chat):
    c = cfg()
    _sua(chat=chat, bat=True, **({} if c.get('moc') else {'moc': _bay_gio()}))
    if os.path.exists(STATE):
        try:
            _access(True)
            return z.text(chat, '✅ Phiên Outlook Web vẫn tốt, em đọc được hộp thư. Có mail mới em tóm tắt gửi Anh ở đây.')
        except HetPhien:
            pass
        except Exception as e:  # noqa: BLE001
            return z.text(chat, f'⚠️ Em chưa mở được Outlook Web ({type(e).__name__}), em thử lại sau 3 phút.')
    z.text(chat, '🔐 Phiên Outlook Web của bot đã hết. Anh mở Claude trên Mac nhắn "đăng nhập lại mail bot", '
                 'Claude mở cửa sổ cho Anh đăng nhập + duyệt xác thực (1 phút) rồi chép phiên sang máy bot.')


def _bay_gio():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------- đọc thư ----------
class _Chu(HTMLParser):
    BO = {'script', 'style', 'head', 'title'}
    XUONG = {'br', 'p', 'div', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'table'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.an = [], 0

    def handle_starttag(self, tag, a):
        self.an += tag in self.BO
        if tag in self.XUONG:
            self.out.append('\n')
        elif tag in ('td', 'th'):
            self.out.append(' | ')

    def handle_endtag(self, tag):
        self.an -= tag in self.BO and self.an > 0

    def handle_data(self, d):
        if not self.an:
            self.out.append(d)


def chu(h):
    p = _Chu()
    with contextlib.suppress(Exception):
        p.feed(h or '')
    s = re.sub(r'[ \t\xa0]+', ' ', ''.join(p.out))
    return re.sub(r'\n\s*\n+', '\n\n', s).strip()


def _ten_tep(s):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', s or 'tep').strip(' .') or 'tep'
    return s[-120:]


def _tai(n, m):
    """Tải thư m về mail/<n>/: noi_dung.html + file đính kèm (không lấy ảnh nhúng trong thân thư)."""
    d = os.path.join(DIR, str(n))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'noi_dung.html'), 'w', encoding='utf-8') as f:
        f.write((m.get('body') or {}).get('content') or '')
    tep = []
    if m.get('hasAttachments'):
        ds = _api(f"/me/messages/{m['id']}/attachments?$select=Id,Name,ContentType,Size,IsInline").get('value', [])
        for a in ds:
            if a.get('isInline') or 'itemattachment' in a.get('@odata.type', '').lower():
                continue
            if (a.get('size') or 0) > MAX_TEP:
                tep.append({'ten': a.get('name'), 'bo': 'quá nặng'})
                continue
            b = base64.b64decode(_api(f"/me/messages/{m['id']}/attachments/{a['id']}").get('contentBytes') or '')
            if not b:
                continue
            ten = _ten_tep(a.get('name'))
            p = os.path.join(d, ten)
            with open(p, 'wb') as f:
                f.write(b)
            tep.append({'ten': ten, 'p': p, 'trang': so_trang(p)})
    return tep


def so_trang(p):
    if not p.lower().endswith('.pdf') or not shutil.which('pdfinfo'):
        return None
    with contextlib.suppress(Exception):
        r = subprocess.run(['pdfinfo', p], capture_output=True, text=True, timeout=30)
        return int(re.search(r'^Pages:\s+(\d+)', r.stdout, re.M).group(1))
    return None


# ---------- AI tóm tắt ----------
HE = """Em là trợ lý của Anh Tân (SS Trương Thanh Tân, Masan, team HCM4, NPP Minh Phát Thành). Em tóm tắt 1 email công việc (kèm file đính kèm nếu có) để Anh đọc nhanh trên Zalo.
Viết tiếng Việt có dấu, câu ngắn kiểu "tác chiến", KHÔNG dùng markdown (không **, không #), tối đa 4 gạch đầu dòng "• ", mỗi dòng ≤ 140 ký tự (đi kèm ảnh chụp thư nên chỉ nêu ý chính):
• Đây là gì (nếu là công văn: số CV, ngày, ai ban hành, áp dụng khu vực/kênh nào, thời gian hiệu lực)
• Nội dung chính / thay đổi so với trước
• Con số quan trọng (chỉ tiêu, mức thưởng, giá, % ...) — GIỮ ĐÚNG số trong mail/file, không tự tính, không bịa
• Hạn chót / mốc khoá sổ
• Việc Anh cần làm (nếu có)
Dòng cuối: "Mức độ: Gấp / Quan trọng / Để biết" (chọn 1). Chỉ viết phần tóm tắt, không chào hỏi."""


def _kem(tep):
    ra = []
    for t in tep:
        p = t.get('p') or ''
        with contextlib.suppress(Exception):
            if p.lower().endswith('.pdf') and os.path.getsize(p) < 15_000_000:
                with open(p, 'rb') as f:
                    ra.append({'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': base64.b64encode(f.read()).decode()}})
            elif p.lower().endswith(('.png', '.jpg', '.jpeg')):
                import io
                from PIL import Image
                im = Image.open(p).convert('RGB')
                im.thumbnail((1800, 1800))
                b = io.BytesIO()
                im.save(b, 'JPEG', quality=88)
                ra.append({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.b64encode(b.getvalue()).decode()}})
        if len(ra) >= 4:
            break
    return ra


def tom_tat(m, noi, tep):
    import ai
    de = (f"Người gửi: {_tu(m)}\nTiêu đề: {m.get('subject') or '(không tiêu đề)'}\nNgày: {_gio(m)}\n"
          f"File đính kèm: {', '.join(t['ten'] for t in tep) or 'không'}\n\nNỘI DUNG THƯ:\n{noi[:14000]}")
    if not ai.san_sang(HOME):
        return None
    kem = _kem(tep)
    if kem:
        de = json.dumps({'type': 'user', 'message': {'role': 'user', 'content': [*kem, {'type': 'text', 'text': de}]}}, ensure_ascii=False) + '\n'
    cmd = [ai.CLAUDE, '-p', *(['--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose'] if kem else ['--output-format', 'json']),
           '--model', 'sonnet', '--tools', '', '--system-prompt', HE, '--setting-sources', '', '--disable-slash-commands', '--no-session-persistence']
    with tempfile.TemporaryDirectory(prefix='kpimail') as d:
        try:
            r = subprocess.run(cmd, input=de, capture_output=True, text=True, timeout=300, cwd=d, env=ai._moi_truong())
        except subprocess.TimeoutExpired:
            _log('mail: AI quá giờ')
            return None
    dong = [x for x in map(ai._doc_dong, reversed(r.stdout.splitlines())) if x.get('type') == 'result'] if kem else [ai._doc_dong(r.stdout)]
    j = dong[0] if dong else {}
    if j.get('is_error') or not (j.get('result') or '').strip():
        _log('mail: AI lỗi', str(j.get('result') or j.get('subtype') or r.stderr[-200:])[:200])
        return None
    return re.sub(r'\*\*|^#+\s*', '', j['result'].strip(), flags=re.M)


# ---------- hiển thị ----------
def _tu(m):
    e = (m.get('from') or {}).get('emailAddress') or {}
    return f"{e.get('name') or ''} <{e.get('address') or ''}>".strip()


def _gio(m):
    with contextlib.suppress(Exception):
        return dt.datetime.fromisoformat(m['receivedDateTime'].replace('Z', '+00:00')).astimezone().strftime('%H:%M %d/%m/%Y')
    return ''


def _dong_tep(tep):
    return ', '.join(t['ten'] + (f" ({t['trang']} tr)" if t.get('trang') else '') + (f" — {t['bo']}" if t.get('bo') else '') for t in tep)


def tin(x):
    return (f"📩 Mail #{x['n']} • {x['gio']}\nTừ: {x['tu']}\nTiêu đề: {x['tieu_de']}\n"
            + (f"📎 {_dong_tep(x['tep'])}\n" if x['tep'] else '')
            + f"\n{x['tom']}\n\n👉 Nhắn \"duyệt {x['n']}\" để gửi nhóm Công Văn · \"xem {x['n']}\" xem ảnh trước · \"bỏ {x['n']}\" bỏ qua.")


# ---------- vòng lặp ----------
def _lich(m):
    return (m.get('subject') or '').split(':')[0].strip() and query.norm((m.get('subject') or '').split(':')[0]) in LICH and ':' in (m.get('subject') or '')


def xem_hop_thu(z):
    c = cfg()
    if not (c.get('bat') and c.get('chat') and os.path.exists(STATE)):
        return 0
    moc = c.get('moc') or _bay_gio()
    q = urllib.parse.quote(f'ReceivedDateTime ge {moc}')
    ds = _api(f"/me/mailFolders/inbox/messages?$filter={q}&$orderby=ReceivedDateTime%20asc&$top=15"
              "&$select=Id,Subject,From,ReceivedDateTime,HasAttachments,Body,Importance").get('value', [])
    da = set(c.get('da_xem') or [])
    moi = [m for m in ds if m['id'] not in da and not _lich(m)]
    if len(moi) < len([m for m in ds if m['id'] not in da]):  # thư lịch họp (huỷ / chấp nhận…) bỏ qua, chỉ đánh dấu đã xem
        _sua(da_xem=((cfg().get('da_xem') or []) + [m['id'] for m in ds if _lich(m)])[-300:])
    for m in moi:
        _nhan(z, m)
    return len(moi)


def gui_thu_moi(z, chat, x):
    """Thư mới → ảnh chụp giống Outlook (Tân chốt 01/01/2027) + chú thích ngắn: tóm tắt + lệnh duyệt / bỏ. Chụp lỗi → gửi chữ như cũ."""
    out = os.path.join(DIR, 'moi')
    try:
        ps, _ = chup(x['id'], out)
        cap = (f"📩 Mail #{x['n']} • {x['tu'].split('<')[0].strip()} • {x['gio'][:11]}\n{x['tom'][:700]}\n\n"
               f"👉 \"duyệt {x['n']}\" gửi nhóm Công Văn · \"bỏ {x['n']}\" bỏ qua")
        for k, p in enumerate(ps):
            z.photo(chat, p, cap if k == len(ps) - 1 else f"📩 Mail #{x['n']} • Phần {k + 1}/{len(ps)}")
    except Exception as e:  # noqa: BLE001
        _log('mail: chụp thư mới lỗi', type(e).__name__, str(e)[:120])
        z.text(chat, tin(x))
    finally:
        shutil.rmtree(out, ignore_errors=True)


def _nhan(z, m):
    """1 thư → tải file, AI tóm tắt, thêm vào danh sách chờ duyệt, nhắn riêng Anh → số #N."""
    with KHOA:
        c = cfg()
        n = int(c.get('so', 0)) + 1
        _sua(so=n)
    tep = _tai(n, m)
    noi = chu((m.get('body') or {}).get('content'))
    tom = tom_tat(m, noi, tep) or ('(Em chưa tóm tắt được bằng AI, đây là đoạn đầu thư)\n' + noi[:600])
    x = {'n': n, 'id': m['id'], 'gio': _gio(m), 'tu': _tu(m), 'tieu_de': (m.get('subject') or '(không tiêu đề)')[:300],
         'tep': tep, 'tom': tom[:1400], 'trang_thai': 'cho'}
    with KHOA:
        c = cfg()
        dsx = c.get('ds') or {}
        dsx[str(n)] = x
        for k in sorted(dsx, key=int)[:-GIU]:
            dsx.pop(k)
            shutil.rmtree(os.path.join(DIR, k), ignore_errors=True)
        moc = max(c.get('moc') or '', m.get('receivedDateTime') or '')
        _sua(ds=dsx, moc=moc, da_xem=((c.get('da_xem') or []) + [m['id']])[-300:])
    gui_thu_moi(z, cfg()['chat'], x)
    _log(f'mail: thư mới #{n}')
    return x


# ---------- công cụ cho não AI (chỉ chat riêng của Anh) ----------
MA = {}  # M1 → Id thư Outlook (mã ngắn cho AI gọi lại)
CHO_ANH = {}  # chat → [Id thư] chờ chụp gửi sau câu trả lời của AI (Tân chốt 01/01/2027: mỗi mail chưa đọc gửi kèm ảnh chi tiết)
MAX_ANH = 20
CHO_HOI = {}  # chat → {'ds': [{'p','ten','trang'}], 'nhom', 'luc'} công văn chờ Anh chọn (sau câu trả lời AI mới hỏi)
CHON = {}     # chat → danh sách đã hỏi, chờ Anh nhắn 'tất cả' / '1, 3' / 'bỏ'
TEPMA = {}    # F1 → {'p': file PDF đã tải, 'ten': tên file, 'so': số CV, 'vv': dòng V/v, 'trang': số trang}
MAX_TRANG_CV = 200  # 1 mail CV tháng ~27 file / ~160 trang
SEL = '$select=Id,Subject,From,ReceivedDateTime,IsRead,HasAttachments,BodyPreview,Importance'
TOOLS = [
    {'name': 'mail_tim', 'description': 'Tìm / liệt kê mail Outlook công ty của Anh (chỉ đọc). Dùng khi Anh hỏi về mail, email, thư, công văn gửi qua mail, "có mail mới không", '
     '"mail nào chưa đọc", "ai gửi mail về ...", "tìm mail giá / CTKM / khoá sổ ...". Trả về danh sách có mã M1, M2… để đọc kỹ bằng mail_doc.',
     'inputSchema': {'type': 'object', 'properties': {
         'chua_doc': {'type': 'boolean', 'description': 'true = chỉ thư CHƯA ĐỌC trong Hộp thư đến'},
         'tu_khoa': {'type': 'string', 'description': 'từ khoá tìm trong tiêu đề / nội dung / người gửi (vd "CTKM", "giá NET", "Tuyết"); bỏ trống = không lọc'},
         'so_ngay': {'type': 'integer', 'description': 'chỉ thư trong N ngày gần đây (mặc định 7; "hôm nay" = 1)'},
         'so_luong': {'type': 'integer', 'description': 'tối đa bao nhiêu thư (mặc định 10, tối đa 25)'}}, 'additionalProperties': False}},
    {'name': 'mail_doc', 'description': 'Đọc đầy đủ 1 mail theo mã (M1…) từ mail_tim: người gửi, người nhận, nội dung, danh sách file đính kèm và chữ trong file PDF đính kèm.',
     'inputSchema': {'type': 'object', 'properties': {'ma': {'type': 'string'}}, 'required': ['ma'], 'additionalProperties': False}},
    {'name': 'mail_chup', 'description': 'Chụp ảnh chi tiết các mail (mã M…) gửi kèm sau câu trả lời. Mail CHƯA ĐỌC tìm bằng mail_tim (chua_doc=true) đã tự được chụp, chỉ dùng thêm khi Anh muốn xem ảnh mail đã đọc.',
     'inputSchema': {'type': 'object', 'properties': {'ma': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['ma'], 'additionalProperties': False}},
    {'name': 'mail_tep', 'description': 'Liệt kê file PDF công văn đính kèm của 1 mail (mã M…): mã F1, F2…, tên file, số CV, dòng "V/v" (nội dung CV), số trang. Dùng trước mail_chup_cv.',
     'inputSchema': {'type': 'object', 'properties': {'ma': {'type': 'string'}}, 'required': ['ma'], 'additionalProperties': False}},
    {'name': 'mail_doc_tep', 'description': 'Đọc KỸ TOÀN BỘ 1 file PDF công văn (mã F… từ mail_tep): trả về đủ chữ cả file; file scan thì trả ảnh các trang để em nhìn. '
     'Dùng khi Anh hỏi nội dung / điều kiện / mức thưởng / so sánh công văn.',
     'inputSchema': {'type': 'object', 'properties': {'f': {'type': 'string'}, 'trang': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'chỉ khi file scan: các trang cần xem'}},
                     'required': ['f'], 'additionalProperties': False}},
    {'name': 'mail_chup_cv', 'description': 'Chuẩn bị chụp công văn PDF đính kèm mail (MỖI TRANG 1 ẢNH). Sau câu trả lời hệ thống hỏi Anh chọn gửi toàn bộ hay CV nào rồi mới gửi. LUÔN dùng khi Anh bảo gửi / chụp / xem công văn, CVKM, CV trưng bày… trong mail '
     '(KHÔNG tự dựng bảng tóm tắt bằng chay_python cho loại câu này). ten = chú thích ảnh theo NỘI DUNG CV, ngắn gọn, tiếng Việt có dấu: CV khuyến mại bắt đầu bằng "CVKM" (vd "CVKM Combo", '
     '"CVKM Mã Z SMVL"), loại khác bắt đầu bằng "CV" (vd "CV Trưng bày Kệ sắt Meat", "CV Thưởng ĐDKD Bia", "CV Sampling Vivant", "CV Cuộc thi ảnh Cà phê"). Bỏ trống tep = mọi file PDF của mail.',
     'inputSchema': {'type': 'object', 'properties': {'tep': {'type': 'array', 'items': {'type': 'object', 'properties': {'f': {'type': 'string', 'description': 'mã F… từ mail_tep'}, 'ten': {'type': 'string'}},
                                                                                             'required': ['f', 'ten'], 'additionalProperties': False}}, 'ma': {'type': 'string', 'description': 'mã M… (khi lấy mọi file)'},
                                    'nhom': {'type': 'boolean', 'description': 'true khi Anh bảo gửi vào nhóm Công Văn (mặc định gửi riêng cho Anh)'}},
                     'additionalProperties': False}},
    {'name': 'mail_dua_duyet', 'description': 'Đưa 1 mail (mã M…) vào danh sách chờ duyệt gửi nhóm Công Văn: em tóm tắt + nhắn Anh "📩 Mail #N". KHÔNG tự gửi nhóm; '
     'Anh phải tự nhắn "duyệt N". Chỉ dùng khi Anh bảo gửi / chuyển mail đó vào nhóm Công Văn.',
     'inputSchema': {'type': 'object', 'properties': {'ma': {'type': 'string'}}, 'required': ['ma'], 'additionalProperties': False}},
]
HUONG_DAN_AI = """

MAIL OUTLOOK CỦA ANH (chỉ trong chat riêng này; công cụ mail_tim, mail_doc, mail_dua_duyet)
- Anh hỏi về mail / email / thư / công văn qua mail → gọi mail_tim (chưa đọc, từ khoá, số ngày hợp với câu hỏi), cần chi tiết thì mail_doc. Không đoán, không bịa nội dung thư.
- Anh hỏi mail CHƯA ĐỌC → mail_tim với chua_doc=true; mỗi mail CHƯA ĐỌC trong kết quả đó sẽ tự được chụp ảnh chi tiết gửi ngay sau câu trả lời (không cần gọi gui_anh); cuối câu trả lời ghi 1 dòng "Em gửi kèm ảnh N mail chưa đọc bên dưới ạ."
- Trả lời ngắn, KHÔNG theo khuôn Bottom 3: dòng 1 nêu số thư; rồi mỗi thư 1 dòng "• HH:MM dd/mm – Người gửi – Tiêu đề: ý chính". Thư quan trọng (CTKM, giá, khoá sổ, lương thưởng, hạn chót) đưa lên đầu. Không cần ảnh.
- Anh bảo gửi / chụp / xem CÔNG VĂN (CVKM, CV trưng bày, thưởng, sampling…) trong mail → mail_tim tìm mail, mail_tep lấy danh sách file, rồi mail_chup_cv với ten cho TỪNG file theo nội dung "V/v" (CVKM … / CV …; Anh bảo gửi nhóm Công Văn thì nhom=true). KHÔNG tự gửi ảnh: hệ thống sẽ gửi danh sách đánh số và hỏi Anh chọn toàn bộ hay CV nào (Anh chốt 01/01/2027). Câu trả lời chỉ 1 dòng, vd "Dạ mail chị Tuyết 19:38 31/12 có 4 CVKM, Anh chọn giúp em bên dưới ạ." KHÔNG liệt kê lại, không dựng bảng tóm tắt, không gửi ảnh khác.
- Anh hỏi NỘI DUNG công văn (điều kiện, mức KM, thưởng, so sánh tháng…) → mail_tim, mail_tep, rồi mail_doc_tep từng file cần đọc; trả lời đúng số trong CV. Chỉ hỏi nội dung thì KHÔNG gọi mail_chup_cv (không gửi danh sách chọn ảnh), trừ khi Anh bảo gửi / chụp.
- Anh bảo gửi mail nào vào nhóm Công Văn → mail_dua_duyet, rồi nhắc Anh nhắn "duyệt N". Em không tự gửi nhóm."""


def co_the(chat):
    c = cfg()
    return bool(chat and chat == c.get('chat') and os.path.exists(STATE))


def _ma(i):
    for k, v in MA.items():
        if v == i:
            return k
    k = f'M{len(MA) + 1}'
    MA[k] = i
    return k


def _id(a):
    k = str(a.get('ma') or '').strip().upper().lstrip('#')
    if k not in MA:
        raise ValueError(f'không có mã {k}; gọi mail_tim trước. Mã đang có: {", ".join(MA) or "chưa có"}')
    return MA[k]


def _pdf_chu(p, n=5000):
    with contextlib.suppress(Exception):
        r = subprocess.run(['pdftotext', '-layout', '-l', '6', p, '-'], capture_output=True, text=True, timeout=60)
        return re.sub(r'[ \t]{3,}', '  ', r.stdout)[:n]
    return ''


THU_NHO = ("<script>var n=document.querySelector('.nd');if(n&&n.scrollWidth>n.clientWidth+4)"  # bảng trong thư rộng hơn khung → thu nhỏ cho vừa, không bị cắt cột
           "{n.style.zoom=(n.clientWidth/n.scrollWidth).toFixed(3)}</script>")
CSS_CT = """.tt{display:grid;grid-template-columns:110px 1fr;gap:4px 12px;font-size:19px;color:#333;margin-top:10px}.tt i{font-style:normal;color:#0b6b3a;font-weight:bold}
.nd{max-height:4200px;overflow:hidden;overflow-wrap:break-word}#w{width:auto!important;min-width:1100px;max-width:1900px}.nd table{table-layout:auto!important;width:auto!important;max-width:100%!important}.nd td,.nd th{width:auto!important;min-width:70px;white-space:normal!important;font-size:16px;word-break:normal}.nd col,.nd colgroup{width:auto!important}.hd .moi{color:#fff}.nd *{box-sizing:border-box;white-space:normal!important}.nd img,.nd div,.nd p{max-width:100%!important}.het{margin-top:14px;padding:10px 14px;background:#f3f3f3;border-radius:8px;color:#555;font-size:18px}.moi{display:inline-block;background:#c8102e;color:#fff;border-radius:6px;padding:2px 10px;font-size:17px;margin-left:10px;vertical-align:middle}"""


def _ds_nguoi(v, n=6):
    ten = [(x.get('emailAddress') or {}).get('name') or (x.get('emailAddress') or {}).get('address') or '' for x in v or []]
    return ', '.join(ten[:n]) + (f' và {len(ten) - n} người khác' if len(ten) > n else '')


OUT_CSS = """body{margin:0;background:#fff}#w{display:inline-block;min-width:1100px;max-width:1900px;font:20px/1.45 'Segoe UI',Arial,sans-serif;color:#242424}
.b{padding:26px 34px 30px}.sj{font-size:29px;font-weight:600;color:#242424;margin:0 0 22px;line-height:1.3}
.kh{border:1px solid #e1e1e1;border-radius:10px;padding:20px 24px 24px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.ng{display:flex;align-items:center;gap:16px}.av{width:56px;height:56px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:21px;font-weight:600;flex:none}
.tn{flex:1;font-size:21px;font-weight:600;color:#0f6cbd}.tg{color:#616161;font-size:18px;white-space:nowrap}
.dk{display:flex;flex-wrap:wrap;gap:12px;margin:22px 0 8px}.tp{display:flex;align-items:center;gap:12px;border:1px solid #e1e1e1;border-radius:8px;padding:10px 16px;min-width:260px;max-width:420px}
.ic{width:30px;height:36px;border-radius:4px;color:#fff;font-size:11px;font-weight:700;display:flex;align-items:flex-end;justify-content:center;padding-bottom:4px;box-sizing:border-box;flex:none}
.tf{overflow:hidden}.tf b{display:block;font-weight:400;font-size:18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:360px}.tf span{font-size:14px;color:#616161}
.sl{color:#616161;font-size:16px;margin:6px 0 0}.nd{margin-top:26px;max-height:4200px;overflow:hidden;overflow-wrap:break-word}
.nd table{table-layout:auto!important;width:auto!important;max-width:100%!important}.nd td,.nd th{width:auto!important;min-width:60px;white-space:normal!important}
.nd col,.nd colgroup{width:auto!important}.nd *{box-sizing:border-box;white-space:normal!important}.nd img,.nd div,.nd p{max-width:100%!important}
.nd img[src^=http],.nd img[src^=cid]{display:none}.het{margin-top:14px;padding:10px 14px;background:#f3f3f3;border-radius:8px;color:#555;font-size:17px}"""
CSP_THU = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">"""  # chỉ ảnh nhúng sẵn, không tải gì từ ngoài
_MAU_AV = ('#c7e0f4', '#f4d7c7', '#d4ecd4', '#eadcf4', '#f9e6b3', '#cfe9ec')
_LOAI = {'pdf': ('#d13438', 'PDF'), 'xls': ('#107c41', 'XLS'), 'xlsx': ('#107c41', 'XLS'), 'csv': ('#107c41', 'CSV'), 'doc': ('#185abd', 'DOC'), 'docx': ('#185abd', 'DOC'),
         'ppt': ('#c43e1c', 'PPT'), 'pptx': ('#c43e1c', 'PPT'), 'zip': ('#8a6a00', 'ZIP'), 'rar': ('#8a6a00', 'RAR'), 'png': ('#6b4fbb', 'IMG'), 'jpg': ('#6b4fbb', 'IMG'), 'jpeg': ('#6b4fbb', 'IMG')}


def _anh_ngoai(nd, toi_da=6):
    """Ảnh trong thư để trên mạng (logo chữ ký…) → tải về nhúng vào trang (Chrome chụp không tải gì từ ngoài). Ảnh lỗi / quá 1MB thì ẩn."""
    da = {}
    for u in list(dict.fromkeys(re.findall(r'src=["\'](https://[^"\'\s>]{10,2000})["\']', nd)))[:toi_da]:
        with contextlib.suppress(Exception):
            req = urllib.request.Request(html.unescape(u), headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=8) as r:
                loai = (r.headers.get('Content-Type') or '').split(';')[0]
                b = r.read(1_000_001)
            if loai.startswith('image/') and len(b) <= 1_000_000:
                da[u] = f'data:{loai};base64,{base64.b64encode(b).decode()}'
    for u, v in da.items():
        nd = nd.replace(u, v)
    return nd


def _gio_vn(m):
    """Giờ kiểu Outlook tiếng Việt: 'T6 01/01/2027 5:55 CH'."""
    with contextlib.suppress(Exception):
        t = dt.datetime.fromisoformat(m['receivedDateTime'].replace('Z', '+00:00')).astimezone()
        thu = ('T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN')[t.weekday()]
        h = t.hour % 12 or 12
        return f"{thu} {t:%d/%m/%Y} {h}:{t:%M} {'SA' if t.hour < 12 else 'CH'}"
    return ''


def _kb(n):
    n = n or 0
    return f'{n / 1048576:.1f} MB'.replace('.', ',') if n >= 1048576 else f'{max(1, round(n / 1024))} KB'


def chup(i, out):
    """1 mail → ảnh giống khung đọc thư của Outlook (tiêu đề, người gửi, giờ, file đính kèm, nội dung; ẨN dòng Tới / Cc — Tân chốt 01/01/2027) → ([PNG], thư)."""
    import render
    m = _api(f'/me/messages/{i}?$select=Id,Subject,From,ReceivedDateTime,Body,HasAttachments,IsRead,Importance')
    dk = _api(f'/me/messages/{i}/attachments?$select=Id,Name,Size,IsInline,ContentType').get('value', []) if m.get('hasAttachments') or 'cid:' in str(m.get('body')) else []
    tep = [a for a in dk if not a.get('isInline')]
    e = html.escape
    ng = (m.get('from') or {}).get('emailAddress') or {}
    ten = ng.get('name') or ng.get('address') or ''
    tu = [w for w in re.split(r'[\s._@-]+', ten) if w]
    ky = ((tu[0][0] + tu[-1][0]) if len(tu) > 1 else ten[:2]).upper()
    mau = _MAU_AV[sum(map(ord, ten)) % len(_MAU_AV)]

    def the(a):
        duoi = str(a.get('name') or '').rsplit('.', 1)[-1].lower()
        c, nhan = _LOAI.get(duoi, ('#616161', duoi[:3].upper() or 'FILE'))
        return (f'<div class="tp"><div class="ic" style="background:{c}">{e(nhan)}</div><div class="tf"><b>{e(a.get("name") or "")}</b>'
                f'<span>{_kb(a.get("size"))}</span></div></div>')
    ds_tep = ''
    if tep:
        ds_tep = (f'<div class="dk">{"".join(the(a) for a in tep[:8])}</div>'
                  f'<div class="sl">{len(tep)} tệp đính kèm ({_kb(sum(a.get("size") or 0 for a in tep))})' + (f' • còn {len(tep) - 8} tệp khác' if len(tep) > 8 else '') + '</div>')
    nd = _sach((m.get('body') or {}).get('content'))
    tong = 0
    for a in dk:  # ảnh nhúng (logo, chữ ký, bảng dán ảnh) → nhúng thẳng vào trang như Outlook hiện
        if a.get('isInline') and 'cid:' in nd and str(a.get('contentType') or '').startswith('image/') and tong + (a.get('size') or 0) < 4_000_000:
            with contextlib.suppress(Exception):
                x = _api(f"/me/messages/{i}/attachments/{a['id']}")
                cid = str(x.get('contentId') or '').strip('<>')
                if cid and f'cid:{cid}' in nd:
                    nd = nd.replace(f'cid:{cid}', f"data:{a['contentType']};base64,{x.get('contentBytes') or ''}")
                    tong += a.get('size') or 0
    nd = _anh_ngoai(nd)
    dai = len(chu(nd)) > 5000
    doc = (f'<!doctype html><meta charset="utf-8">{CSP_THU}<style>{OUT_CSS}</style><div id="w"><div class="b">'
           f'<div class="sj">{e(m.get("subject") or "(không tiêu đề)")}</div><div class="kh">'
           f'<div class="ng"><div class="av" style="background:{mau};color:#1f3b57">{e(ky)}</div><div class="tn">{e(ten)}</div><div class="tg">{e(_gio_vn(m))}</div></div>'
           f'{ds_tep}<div class="nd">{nd}</div>' + ('<div class="het">… Thư còn dài, Anh hỏi em đọc kỹ mail này hoặc mở Outlook để xem hết.</div>' if dai else '')
           + f'</div></div></div>{THU_NHO}{render.MEASURE}')
    os.makedirs(out, exist_ok=True)
    d = tempfile.mkdtemp(dir=out)
    return _cat_trang(render.shoot([doc], d)[0]), m


def _cat_trang(png, cao=3600):
    """Ảnh thư dài → cắt thành nhiều ảnh (mỗi ảnh ≤ cao px) để Zalo không bóp mờ."""
    import render
    try:
        from PIL import Image
        im = Image.open(render.goc(png))
    except Exception:  # noqa: BLE001  thiếu Pillow: gửi nguyên ảnh
        return [png]
    if im.height <= cao * 1.15:
        return [png]
    ra = []
    n = -(-im.height // cao)
    buoc = -(-im.height // n)  # chia đều, không để mẩu cuối quá ngắn
    for k, y in enumerate(range(0, im.height, buoc)):
        q = png[:-4] + f'_{k + 1}.png'
        im.crop((0, y, im.width, min(im.height, y + buoc))).save(q)
        render.nhe(q)
        ra.append(q)
    return ra


def gui_anh_cho(z, chat):
    """Sau câu trả lời của AI: chụp + gửi từng mail đang chờ (mỗi mail 1 ảnh)."""
    ids = CHO_ANH.pop(chat, [])[:MAX_ANH]
    if CHO_HOI.get(chat):
        ids = []  # Anh xin công văn → chỉ gửi ảnh từng trang CV, không gửi thêm ảnh thân mail
    out = os.path.join(DIR, 'chup')
    shutil.rmtree(out, ignore_errors=True)
    for k, i in enumerate(ids):
        try:
            ps, m = chup(i, out)
            for j, p in enumerate(ps):
                z.photo(chat, p, (f"📧 Mail {k + 1}/{len(ids)} • {_gio(m)[:11]} • {_tu(m).split('<')[0].strip()}" if j == 0 else '')
                        + (f"{chr(10) if j == 0 else ''}Phần {j + 1}/{len(ps)}" if len(ps) > 1 else ''))
        except Exception as e:  # noqa: BLE001
            _log('mail: chụp lỗi', type(e).__name__, str(e)[:120])
    shutil.rmtree(out, ignore_errors=True)
    h = CHO_HOI.pop(chat, None)
    if h and h['ds']:
        hoi_chon(z, chat, h['ds'], h['nhom'])
    return len(ids)


def ten_cv(p, ten_f):
    """Tên CV tự đặt theo nội dung (khi không có AI đặt): 'CVKM Đơn Hàng Combo', 'CV Cuộc Thi Ảnh Ngành Hàng Mì', 'CV Thưởng ĐDKD (BIA)'…"""
    so, vv = _vv(p)
    km = re.search(r'khuy[eế]n m[aạ]i|ctkm', vv + ' ' + ten_f, re.I)
    duoi = re.sub(r'\.pdf$', '', ten_f, flags=re.I)
    duoi = re.split(r'_\d{4}-\d{4}_', duoi)[-1].replace('_', ' ').strip()  # phần sau mốc ngày 0101-3101: "CTKM COMBO", "DDKD BIA"
    t = re.sub(r'(?i)^ch[uư][oơ]ng tr[iì]nh\s*', '', vv)
    t = re.sub(r'(?i)[\s_–-]*(th[aá]ng|qu[yý])\s*\d{1,2}[./]\d{4}.*$', '', t)
    t = re.sub(r'\s*[–_]\s*', ' ', re.sub(r'["“”]', '', t)).strip(' -')
    if km:
        t = re.sub(r'(?i)^khuy[eế]n m[aạ]i\s*', '', t).strip()
    if t and sum(ch.isupper() for ch in t) > 0.6 * sum(ch.isalpha() for ch in t):
        t = t.title()
    t = re.sub(r'(?i)đại diện kinh doanh', 'ĐDKD', t)
    if not t or re.search(r'(?i)ĐDKD$|khách hàng thường xuyên$', t):
        d2 = re.sub(r'(?i)^(CTKM|DDKD)\s*', '', duoi) or (re.search(r'_(MBD|MSC|MCN)_', ten_f) or [None, ''])[1]
        t = f'{t} ({d2})'.strip() if t and d2 else (t or d2)
    return (('CVKM ' if km else 'CV ') + t).strip()[:100]


def hoi_chon(z, chat, ds, nhom=False, x=None):
    """Hỏi Anh gửi toàn bộ hay CV nào trước khi gửi ảnh (Tân chốt 01/01/2027: không tự gửi hết)."""
    CHON[chat] = {'ds': ds, 'nhom': nhom, 'luc': time.time(), 'x': x}
    _luu_chon()
    z.text(chat, f"📎 {len(ds)} công văn ({sum(d['trang'] for d in ds)} trang)" + (' sẽ gửi vào NHÓM CÔNG VĂN' if nhom else '') + ':\n'
           + '\n'.join(f"{k + 1}. {d['ten']} ({d['trang']} tr)" for k, d in enumerate(ds))
           + '\n\n👉 Anh muốn gửi toàn bộ hay CV nào? Nhắn "gửi tất cả", "gửi 1, 3", "gửi hết trừ CV 2"'
           + ('' if nhom else '; thêm "nhóm" để gửi vào nhóm Công Văn (vd "gửi tất cả vào nhóm", "gửi nhóm bỏ CV 2")') + '; hẹn giờ: "gửi vào nhóm lúc 07:00 ngày mai"; "bỏ" để thôi.')


_CHU_CHON = {'gui', 'cv', 'so', 'va', 'voi', 'nha', 'nhe', 'anh', 'em', 'di', 'cho', 'toi', 'minh', 'thoi', 'cong', 'van', 'trang', 'vao', 'nhom', 'group', 'den',
             'giup', 'la', 'ok', 'duoc', 'roi', 'ca', 'lai', 'nay', 'chi', 'giu', 'de', 'dum', 'luon', 'nua', 'sang', 'qua', 'trong', 'danh', 'sach', 'ra', 'con'}
_TAT_CA = r'(?<![a-z])(tat ca|het|toan bo|all|ca bo|full|moi cv|ca danh sach)(?![a-z])'
_BO = r'(?<![a-z])(bo|tru|loai|ngoai tru|khong gui|khong lay|bo ra|loai ra|tru ra)(?![a-z])'


def _so_chon(tu):
    """Các số CV trong dãy chữ (hiểu '2 đến 4' = 2,3,4)."""
    ra = []
    for k, w in enumerate(tu):
        if w.isdigit():
            if k >= 2 and tu[k - 1] == 'den' and tu[k - 2].isdigit():
                ra += range(int(tu[k - 2]) + 1, int(w) + 1)
            else:
                ra.append(int(w))
    return list(dict.fromkeys(ra))


_GIO = re.compile(r'(?:v[aà]o\s+)?(?:l[uú]c\s+)?(\d{1,2})\s*(?::|gi[oờ]|h|g)\s*(\d{2})?(?:\s*(?:ph[uú]t|p))?(?![\d/])', re.I)


def _hen_gio(text):
    """'lúc 07:00 ngày mai', '7h sáng mai', '15h30 hôm nay', '8:00 ngày 03/01' → (datetime | None, chữ còn lại đã bỏ phần giờ)."""
    t = text
    m = _GIO.search(t)
    if not m:
        return None, text
    h, p = int(m.group(1)), int(m.group(2) or 0)
    t = t[:m.start()] + ' ' + t[m.end():]
    q = query.norm(t)
    if re.search(r'\b(chieu|toi)\b', q) and h < 12:
        h += 12
    if h > 23 or p > 59:
        return None, text
    hom = dt.date.today()
    d = re.search(r'(?:ng[aà]y\s+)?(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?', t)
    if d:
        nam = int(d.group(3)) if d.group(3) else hom.year
        nam += 2000 if nam < 100 else 0
        with contextlib.suppress(ValueError):
            hom = dt.date(nam, int(d.group(2)), int(d.group(1)))
        t = t[:d.start()] + ' ' + t[d.end():]
    elif re.search(r'\b(ngay mai|sang mai|chieu mai|toi mai|mai)\b', q):
        hom += dt.timedelta(days=1)
    elif re.search(r'\b(ngay kia|mot)\b', q):
        hom += dt.timedelta(days=2)
    t = re.sub(r'(?i)\b(ngày mai|sáng mai|chiều mai|tối mai|hôm nay|ngày kia|ngày|mai|sáng|chiều|tối|trưa)\b', ' ', t)
    return dt.datetime.combine(hom, dt.time(h, p)), t


def _luu_chon():
    with contextlib.suppress(Exception):
        _sua(chon=CHON)  # khởi động lại bot (cập nhật code) vẫn nhớ danh sách đang chờ Anh chọn


def chon(z, chat, text):
    """Anh trả lời câu hỏi chọn CV → gửi đúng CV đã chọn. → True nếu tin này là câu chọn.
    Hiểu (Tân chốt 01/01/2027): "gửi tất cả / gửi hết / gửi all", "1, 3", "2-4", "gửi CV 3",
    "gửi tất cả bỏ CV số 2", "gửi hết trừ CV 2", "gửi tất cả vào nhóm", "gửi nhóm trừ CV 1", "gửi nhóm loại CV số 3", "bỏ" = thôi."""
    if not CHON and cfg().get('chon'):
        CHON.update(cfg()['chon'])
    c = CHON.get(chat)
    if not c or time.time() - c['luc'] > 3600:
        return False
    luc, text = _hen_gio(text)
    q = query.norm(re.sub(r'\s*[-–]\s*', ' den ', text))
    if q in ('bo', 'thoi', 'huy', 'khong', 'bo qua', 'khong gui', 'thoi khoi', 'khoi', 'dung', 'thoi khong gui', 'huy bo', 'khong can'):
        CHON.pop(chat, None)
        _luu_chon()
        z.text(chat, 'Dạ em không gửi nữa ạ.')
        return True
    tu = q.split()
    la_chu = set(_CHU_CHON) | {'tat', 'het', 'toan', 'bo', 'all', 'full', 'moi', 'tru', 'loai', 'ngoai', 'khong', 'lay', 'luc', 'hen', 'gio', 'rieng', 'sau', 'hom', 'nay'}
    if luc and not tu:
        tu, q = ['gui', 'tat', 'ca'], 'gui tat ca'  # chỉ nói giờ ("gửi lúc 7h mai") → cả danh sách
    if not tu or not all(w.isdigit() or w in la_chu for w in tu):
        return False  # câu khác (hỏi số, hỏi mail…) → để bot hiểu như thường
    nhom = c['nhom'] or 'nhom' in tu or 'group' in tu
    n = len(c['ds'])
    m = re.search(_BO, q)
    dau, sau = (q[:m.start()], q[m.end():]) if m else (q, '')
    lay, bo = _so_chon(dau.split()), _so_chon(sau.split())
    tat = re.search(_TAT_CA, dau) or (m and not lay) or (not lay and not bo and ('nhom' in tu or 'group' in tu) and 'gui' in tu) or (luc and not lay and not bo)
    if m and not bo:
        return False  # "bỏ" mà không nói bỏ CV nào → không đoán
    if not tat and not lay:
        return False
    chon_so = [k + 1 for k in range(n)] if tat else lay
    chon_so = [k for k in chon_so if k not in bo]
    sai = [k for k in lay + bo if k < 1 or k > n]
    if sai or not chon_so:
        z.text(chat, f'Dạ danh sách chỉ có CV số 1 đến {n} thôi Anh, Anh nhắn lại giúp em nha.' if sai else 'Dạ vậy là không còn CV nào để gửi ạ. Anh nhắn lại giúp em nha.')
        return True
    idx = [k - 1 for k in chon_so]
    nc = cfg().get('nhom')
    if luc and not nhom and 'rieng' not in tu:
        nhom = True  # hẹn giờ gửi thì hiểu là gửi vào nhóm Công Văn (gửi riêng Anh thì xem ngay được)
    if nhom and not nc:
        z.text(chat, 'Dạ em chưa biết nhóm Công Văn. Anh thêm bot vào nhóm, tag bot nhắn "đặt nhóm công văn" rồi nhắn lại lựa chọn giúp em nha.')
        return True
    ds = [c['ds'][i] for i in idx]
    if luc:
        if luc <= dt.datetime.now():
            z.text(chat, f'Dạ {luc:%H:%M %d/%m} đã qua rồi Anh, Anh nhắn lại giờ khác giúp em nha.')
            return True
        CHON.pop(chat, None)
        _luu_chon()
        with KHOA:
            hen = cfg().get('hen') or []
            so = max([h['so'] for h in hen] + [0]) + 1
            hen.append({'so': so, 'luc': luc.isoformat(), 'nhom': bool(nhom), 'chat': chat, 'x': c.get('x'), 'ds': [{'p': d['p'], 'ten': d['ten'], 'trang': d['trang']} for d in ds]})
            _sua(hen=hen)
        thu = ('Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật')[luc.weekday()]
        _log(f'mail: hẹn gửi {len(ds)} CV lúc {luc:%H:%M %d/%m}')
        z.text(chat, f"⏰ Dạ em hẹn gửi {len(ds)} CV ({sum(d['trang'] for d in ds)} trang) " + ('vào nhóm Công Văn' if nhom else 'cho Anh')
               + f" lúc {luc:%H:%M} {thu} {luc:%d/%m} (hẹn số {so}):\n" + '\n'.join(f"• {d['ten']}" for d in ds)
               + '\nAnh nhắn "lịch CV" để xem, "huỷ hẹn ' + str(so) + '" để huỷ.')
        return True
    CHON.pop(chat, None)
    _luu_chon()
    z.text(chat, f"Dạ em gửi {len(ds)} CV ({sum(d['trang'] for d in ds)} trang)" + (' vào nhóm Công Văn' if nhom else '') + '…')
    gui_trang_cv(z, nc if nhom else chat, [(d['p'], d['ten']) for d in ds], bao=chat)
    if nhom:
        if c.get('x'):
            x = (cfg().get('ds') or {}).get(str(c['x']))
            if x:
                x.update(trang_thai='da', luc_gui=dt.datetime.now().strftime('%H:%M %d/%m'))
                _luu_thu(x)
        _log(f'mail: đã gửi {len(ds)} CV vào nhóm Công Văn')
        z.text(chat, f'✅ Đã gửi {len(ds)} CV vào nhóm Công Văn.')
    return True


def gui_trang_cv(z, chat, cv, bao=None):
    """Mỗi trang công văn 1 ảnh, chú thích = tên CV theo nội dung (vd "CVKM Combo", "CV Trưng bày Kệ sắt Meat")."""
    import render
    out = os.path.join(DIR, 'cv_anh')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    da = 0
    for k, (p, ten) in enumerate(cv):
        if da >= MAX_TRANG_CV:
            z.text(bao or chat, f'Dạ còn {len(cv) - k} công văn nữa em chưa chụp (quá {MAX_TRANG_CV} trang một lượt). Anh nhắn em gửi tiếp nha.')
            break
        cts = []
        with contextlib.suppress(Exception):
            cts = tach_chuong_trinh(p, os.path.join(out, f'{k:02d}_ct'))
        if cts:  # CV nhiều chương trình → mỗi chương trình 1 ảnh: thời gian đăng ký + nội dung + hình thức sắp xếp
            for j, (ten_ct, anh) in enumerate(cts):
                for a_, q in enumerate(anh):
                    render.nhe(q)
                    z.photo(chat, q, f'{ten} • CT {j + 1}/{len(cts)}: {ten_ct}' + (f' (phần {a_ + 1}/{len(anh)})' if len(anh) > 1 else ''))
            da += len(cts)
            continue
        goc = os.path.join(out, f'{k:02d}')
        het = trang_can_gui(p)  # CV lương KPI: chỉ tới hết phần MOQ, bỏ phần quy định chung / thanh toán (Tân chốt 01/01/2027)
        subprocess.run(['pdftoppm', '-png', '-r', '170', '-l', str(min(60, MAX_TRANG_CV - da, het or 999)), p, goc], capture_output=True, timeout=600)  # CV dài (Visibility 35 tr) vẫn gửi đủ
        ds = [os.path.join(out, f) for f in sorted(f for f in os.listdir(out) if f.startswith(f'{k:02d}-') and f.endswith('.png'))]
        if la_slide(p):  # file trình chiếu (PPT xuất PDF): mỗi slide 1 ảnh (Tân chốt 01/01/2027)
            for j, q in enumerate(ds):
                render.nhe(q)
                z.photo(chat, q, ten + (f' • Slide {j + 1}/{len(ds)}' if len(ds) > 1 else ''))
            da += len(ds)
            continue
        phan = gom_trang(ds, os.path.join(out, f'{k:02d}_gom'))  # Tân chốt 01/01/2027: gom các trang 1 CV thành 1 ảnh dài (CV dài thì vài phần)
        for j, (q, a, b) in enumerate(phan):
            render.nhe(q)
            z.photo(chat, q, ten + (f' • Phần {j + 1}/{len(phan)} (tr {a}–{b}/{len(ds)})' if len(phan) > 1 else (f' • {len(ds)} trang' if len(ds) > 1 else '')))
        da += len(ds)
    shutil.rmtree(out, ignore_errors=True)


PHAN_CT = (('dk', 'THỜI GIAN ĐĂNG KÝ', r'đăng ký|đăng kí|thời gian đại diện'), ('nd', 'NỘI DUNG CHƯƠNG TRÌNH', r'nội dung chương trình|nội dung khuyến|mức thưởng'),
           ('sx', 'HÌNH THỨC SẮP XẾP', r'hình thức sắp xếp|hình thức trưng bày|cách sắp xếp'))


def _ten_ct(t):
    """'MSC_BEV_Chương trình TBTL_Tủ mát Trạm Dừng Chân_HCM_All2027_T01' → 'Tủ mát Trạm Dừng Chân'."""
    t = re.sub(r'\s+', ' ', t or '').strip()
    t = re.sub(r'(?i)^.*?ch[uư][oơ]ng\s*tr[iì]nh\s*', '', t) or t
    t = re.sub(r'^(TBTL|TBTN|TBTA|TB|TL|KM)[_\s]+', '', t)
    t = re.sub(r'[_\s]+(HCM|MIEN|MIỀN).*$', '', t)
    return t.replace('_', ' ').strip() or '(chưa rõ tên)'


def tach_chuong_trinh(p, out, rong=1800, cao_max=5200):
    """CV có nhiều chương trình (bảng có cột STT) → mỗi chương trình 1 ảnh (dài quá thì vài phần) gồm đúng 3 phần:
    thời gian đăng ký, nội dung chương trình, hình thức sắp xếp — cắt từ các bảng trong PDF (Tân chốt 01/01/2027).
    → [(tên CT, [PNG])] ; [] nếu CV không theo mẫu này (gửi kiểu gom trang)."""
    try:
        import pdfplumber
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return []
    ct = {}  # STT → {'ten', 'dk'|'nd'|'sx': [(trang, khung đầu bảng, khung dòng)]}
    with pdfplumber.open(p) as pdf:
        for pn, pg in enumerate(pdf.pages):
            for t in pg.find_tables():
                rows, bx = t.extract(), t.rows
                if not rows or len(rows[0]) < 4 or (t.bbox[2] - t.bbox[0]) < 0.6 * pg.width or not re.match(r'(?i)stt', (rows[0][0] or '').strip()):
                    continue
                dau = next((k for k, r in enumerate(rows) if re.fullmatch(r'\d{1,2}', (r[0] or '').strip())), None)
                if dau is None:
                    continue
                chu_dau = ' '.join(' '.join(c or '' for c in r) for r in rows[:dau]).lower()
                loai = next((k for k, _, m in PHAN_CT if re.search(m, chu_dau)), None)
                if not loai:
                    continue
                khung_dau = (t.bbox[0], t.bbox[1], t.bbox[2], bx[dau].bbox[1])
                stt, nhom = None, {}
                for r, b in zip(rows[dau:], bx[dau:]):
                    o = (r[0] or '').strip()
                    if re.fullmatch(r'\d{1,2}', o):
                        stt = int(o)
                        ten = next((c for c in r[1:] if c and len(c.strip()) > 6), '')
                        ct.setdefault(stt, {'ten': ''})
                        if ten and not ct[stt]['ten']:
                            ct[stt]['ten'] = ten
                    if stt is None:
                        continue
                    y0, y1 = nhom.get(stt, (b.bbox[1], b.bbox[3]))
                    nhom[stt] = (min(y0, b.bbox[1]), max(y1, b.bbox[3]))
                for k, (y0, y1) in nhom.items():
                    ct[k].setdefault(loai, []).append((pn, khung_dau, (t.bbox[0], y0, t.bbox[2], y1)))
    # Tân chốt 01/01/2027: CV TB có mục nào trong 3 mục thì gửi đúng mục đó (chỉ 1 mục → 1, 2 mục → 2)
    so_muc = {k: sum(1 for x, *_ in PHAN_CT if v.get(x)) for k, v in ct.items()}
    la_tb = False
    with contextlib.suppress(Exception):
        f_ = os.path.basename(p)
        la_tb = not re.search(r'(?i)_DDKD_|_MBTA_|cu[ộo]c thi', f_) and bool(re.search(r'(?i)_(TBTN|TBTL|MBTB)_', f_) or re.search(r'(?i)tr[ưu]ng\s*b[àa]y', _vv(p)[1]))
    ct = {k: v for k, v in ct.items() if so_muc[k] >= (1 if la_tb or max(so_muc.values(), default=0) >= 2 else 2)}
    if len(ct) < 1:
        return []
    os.makedirs(out, exist_ok=True)
    dpi, trang = 200, {}

    def anh_trang(pn):
        if pn not in trang:
            goc = os.path.join(out, f'p{pn}')
            subprocess.run(['pdftoppm', '-png', '-r', str(dpi), '-f', str(pn + 1), '-l', str(pn + 1), '-singlefile', p, goc], capture_output=True, timeout=120)
            trang[pn] = Image.open(goc + '.png').convert('RGB')
        return trang[pn]

    def cat(pn, k):
        im, s_ = anh_trang(pn), dpi / 72
        return im.crop((max(0, int(k[0] * s_) - 4), max(0, int(k[1] * s_) - 2), min(im.width, int(k[2] * s_) + 4), min(im.height, int(k[3] * s_) + 3)))

    f_ = None
    for ff in ('/usr/share/fonts/opentype/inter/Inter-Bold.otf', '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/Library/Fonts/Arial Bold.ttf'):
        if os.path.exists(ff):
            f_ = ff
            break
    font = (lambda n: ImageFont.truetype(f_, n)) if f_ else (lambda n: ImageFont.load_default())

    def thanh(chu, mau, cao, co):
        im = Image.new('RGB', (rong, cao), mau)
        ImageDraw.Draw(im).text((28, cao // 2), chu, fill='white', font=font(co), anchor='lm')
        return im
    ra = []
    for k in sorted(ct):
        v, khoi = ct[k], []
        ten = _ten_ct(v['ten'])
        khoi.append(Image.new('RGB', (rong, 8), 'white'))  # Tân 01/01/2027: không thanh tiêu đề, tên CT nằm ở chú thích ảnh
        for loai, nhan, _ in PHAN_CT:
            if not v.get(loai):
                continue
            khoi.append(Image.new('RGB', (rong, 16), 'white'))  # Tân 01/01/2027: bỏ thanh tiêu đề đỏ từng phần
            da_dau = False
            for pn, kd, kr in v[loai]:
                for c in ([cat(pn, kd)] if not da_dau else []) + [cat(pn, kr)]:
                    khoi.append(c.resize((rong, max(1, round(c.height * rong / c.width))), Image.LANCZOS))
                da_dau = True
        phan, cur, h = [], [], 0
        for b in khoi:
            if cur and h + b.height > cao_max and len(cur) > 2:
                phan.append(cur)
                cur, h = [], 0
            cur.append(b)
            h += b.height
        phan.append(cur)
        anh = []
        for j, ps in enumerate(phan):
            im = Image.new('RGB', (rong, sum(b.height for b in ps)), 'white')
            y = 0
            for b in ps:
                im.paste(b, (0, y))
                y += b.height
            q = os.path.join(out, f'ct{k}_{j + 1}.png')
            im.save(q)
            anh.append(q)
        ra.append((ten, anh))
    return ra


CAT_LUONG = r'M[ỘO]T S[ỐO] QUY [ĐD][ỊI]NH CHUNG|QUY TR[ÌI]NH THANH TO[ÁA]N L[ƯU][ƠO]NG'


def trang_can_gui(p):
    """CV lương / xét KPI ĐDKD → số trang cuối cần gửi (trước mục 'Một số quy định chung'); CV khác → None (gửi hết)."""
    with contextlib.suppress(Exception):
        so, vv = _vv(p)
        if not re.search(r'(?i)l[ưu][ơo]ng|KPI', vv + ' ' + os.path.basename(p)):
            return None
        n = so_trang(p) or 0
        for pg in range(2, n + 1):
            t = subprocess.run(['pdftotext', '-f', str(pg), '-l', str(pg), p, '-'], capture_output=True, text=True, timeout=30).stdout
            m = re.search(CAT_LUONG, t, re.I)
            if m:
                return pg - 1 if len(t[:m.start()].strip()) < 0.3 * len(t.strip()) else pg  # mục mới ở đầu trang → dừng ở trang trước
    return None


def la_slide(p):
    """PDF xuất từ PowerPoint / trang khổ ngang 16:9, 4:3 kiểu slide → True."""
    with contextlib.suppress(Exception):
        r = subprocess.run(['pdfinfo', p], capture_output=True, text=True, timeout=30).stdout
        if re.search(r'(?im)^(creator|producer):.*power\s*point', r):
            return True
        m = re.search(r'Page size:\s*([\d.]+)\s*x\s*([\d.]+)', r)
        if m and float(m.group(1)) / float(m.group(2)) > 1.5:  # A4 ngang = 1.41, slide 16:9 = 1.78
            return True
    return False


def gom_trang(ds, goc, rong=1800, cao_max=4800):
    """Ảnh từng trang → ghép dọc thành ảnh dài (cắt lề trắng, vạch ngăn trang). Quá cao_max px thì tách phần để Zalo không làm mờ.
    → [(file, trang đầu, trang cuối)]"""
    from PIL import Image, ImageChops, ImageDraw
    tr = []
    for f in ds:
        im = Image.open(f).convert('RGB')
        nen = Image.new('RGB', im.size, (255, 255, 255))
        hop = ImageChops.difference(im, nen).convert('L').point(lambda v: 255 if v > 18 else 0).getbbox()
        if hop:
            l, t, r, b = hop
            im = im.crop((max(0, l - 24), max(0, t - 24), min(im.width, r + 24), min(im.height, b + 24)))
        if im.width != rong:
            im = im.resize((rong, max(1, round(im.height * rong / im.width))), Image.LANCZOS)
        tr.append(im)
    phan, cur = [], []
    for k, im in enumerate(tr):
        if cur and sum(x.height + 30 for _, x in cur) + im.height > cao_max:
            phan.append(cur)
            cur = []
        cur.append((k + 1, im))
    if cur:
        phan.append(cur)
    ra = []
    for j, ps in enumerate(phan):
        h = sum(x.height for _, x in ps) + 30 * (len(ps) - 1)
        anh = Image.new('RGB', (rong, h), (255, 255, 255))
        y = 0
        ve = ImageDraw.Draw(anh)
        for n, (_, x) in enumerate(ps):
            anh.paste(x, (0, y))
            y += x.height
            if n < len(ps) - 1:
                ve.rectangle((0, y + 12, rong, y + 17), fill=(200, 200, 200))
                y += 30
        q = f'{goc}_{j + 1}.png'
        anh.save(q)
        ra.append((q, ps[0][0], ps[-1][0]))
    return ra


def _vv(p):
    """Trang 1 của CV → (số CV, dòng V/v)."""
    t = _pdf_chu(p, 4000) if p.lower().endswith('.pdf') else ''
    t1 = subprocess.run(['pdftotext', '-l', '1', p, '-'], capture_output=True, text=True, timeout=60).stdout if t else ''
    so = re.search(r'S[ốo]\s*:\s*(\d{1,4}\s*[–-]\s*\d{6}/[\w/-]+)', t1) or re.search(r'(?i)_SO (\d{3})', os.path.basename(p))
    vv = re.search(r'V/v\s*[:.]?\s*(.+?)(?:\n\s*\n|Kính gửi|$)', t1, re.S | re.I)
    return (so.group(1).strip() if so else ''), (re.sub(r'\s+', ' ', vv.group(1)).strip()[:200] if vv else '')


def _anh_trang(v, trang=None):
    """PDF không có chữ (scan) → ảnh các trang (JPEG nhẹ) để AI tự đọc."""
    import io
    from PIL import Image
    ds = [int(x) for x in (trang or [])][:6] or list(range(1, min(v['trang'] or 1, 5) + 1))
    ra = [{'type': 'text', 'text': f"FILE {v['ten']} ({v['trang']} trang) là bản scan, không có lớp chữ. Đây là ảnh trang {', '.join(map(str, ds))}"
                                   + (' (muốn xem trang khác thì gọi lại với trang=[…])' if (v['trang'] or 0) > len(ds) else '') + ':'}]
    with tempfile.TemporaryDirectory() as d:
        for n in ds:
            subprocess.run(['pdftoppm', '-jpeg', '-r', '110', '-f', str(n), '-l', str(n), v['p'], os.path.join(d, 'x')], capture_output=True, timeout=120)
            f = next((os.path.join(d, x) for x in sorted(os.listdir(d)) if x.startswith('x')), None)
            if not f:
                continue
            im = Image.open(f).convert('RGB')
            im.thumbnail((1600, 1600))
            b = io.BytesIO()
            im.save(b, 'JPEG', quality=80)
            os.remove(f)
            ra.append({'type': 'image', 'data': base64.b64encode(b.getvalue()).decode(), 'mimeType': 'image/jpeg'})
    return ra


def ai(ten, a, z, chat):
    """Công cụ mail cho não AI → chữ kết quả."""
    if not co_the(chat):
        raise ValueError('mail chỉ dùng trong chat riêng của Anh Tân, và bot phải đang có phiên Outlook Web')
    if ten == 'mail_tim':
        n = max(1, min(int(a.get('so_luong') or 10), 25))
        ngay = max(1, min(int(a.get('so_ngay') or 7), 60))
        tu = (dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=ngay - 1)).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        kw = re.sub(r'["\\]', ' ', str(a.get('tu_khoa') or '')).strip()
        if kw:
            ds = _api('/me/messages?$search=' + urllib.parse.quote(f'"{kw}"') + f'&$top=50&{SEL}').get('value', [])
            ds = [m for m in ds if (m.get('receivedDateTime') or '') >= tu and (not a.get('chua_doc') or not m.get('isRead'))]
            ds = sorted(ds, key=lambda m: m.get('receivedDateTime') or '', reverse=True)[:n]
        else:
            f = f'ReceivedDateTime ge {tu}' + (' and IsRead eq false' if a.get('chua_doc') else '')
            ds = _api('/me/mailfolders/inbox/messages?$filter=' + urllib.parse.quote(f) + f'&$orderby=ReceivedDateTime%20desc&$top={n}&{SEL}').get('value', [])
        hop = _api('/me/mailfolders/inbox?$select=UnreadItemCount,TotalItemCount')
        if a.get('chua_doc'):  # Anh hỏi mail CHƯA ĐỌC → mỗi mail chưa đọc 1 ảnh gửi kèm sau câu trả lời (câu hỏi khác thì không)
            cho = CHO_ANH.setdefault(chat, [])
            cho += [m['id'] for m in ds if not m.get('isRead') and m['id'] not in cho]
        dong = [f"{_ma(m['id'])} | {_gio(m)} | {_tu(m)} | {m.get('subject') or '(không tiêu đề)'} | {'CHƯA ĐỌC' if not m.get('isRead') else 'đã đọc'}"
                + (' | có file đính kèm' if m.get('hasAttachments') else '') + (' | quan trọng' if m.get('importance') == 'High' else '')
                + f" | {(m.get('bodyPreview') or '').strip()[:220]}" for m in ds]
        return (f"Hộp thư đến: {hop.get('unreadItemCount', '?')} thư chưa đọc / {hop.get('totalItemCount', '?')} thư. "
                f"Tìm {'từ khoá "' + kw + '", ' if kw else ''}{'chưa đọc, ' if a.get('chua_doc') else ''}{ngay} ngày gần đây: {len(ds)} thư\n" + ('\n'.join(dong) or '(không có thư nào)'))
    if ten == 'mail_doc':
        i = _id(a)
        m = _api(f'/me/messages/{i}?$select=Id,Subject,From,ToRecipients,CcRecipients,ReceivedDateTime,HasAttachments,Body,IsRead')
        ng = lambda k: ', '.join((x.get('emailAddress') or {}).get('name') or '' for x in m.get(k) or [])[:400]  # noqa: E731
        ra = [f"Tiêu đề: {m.get('subject')}\nTừ: {_tu(m)} • {_gio(m)} • {'đã đọc' if m.get('isRead') else 'CHƯA ĐỌC'}\nGửi: {ng('toRecipients')}\nCC: {ng('ccRecipients')}",
              'NỘI DUNG:\n' + chu((m.get('body') or {}).get('content'))[:7000]]
        if m.get('hasAttachments'):
            with tempfile.TemporaryDirectory() as d:
                for k, at in enumerate(_api(f'/me/messages/{i}/attachments?$select=Id,Name,Size,IsInline').get('value', [])):
                    if at.get('isInline'):
                        continue
                    ra.append(f"FILE ĐÍNH KÈM: {at.get('name')} ({(at.get('size') or 0) // 1024} KB)")
                    if str(at.get('name', '')).lower().endswith('.pdf') and k < 3 and (at.get('size') or 0) < MAX_TEP:
                        p = os.path.join(d, f'{k}.pdf')
                        with open(p, 'wb') as f:
                            f.write(base64.b64decode(_api(f"/me/messages/{i}/attachments/{at['id']}").get('contentBytes') or ''))
                        ra.append('CHỮ TRONG PDF (đoạn đầu):\n' + _pdf_chu(p, 3000))
            ra.append('Cần đọc kỹ 1 file PDF nào thì gọi mail_tep rồi mail_doc_tep (đọc đủ cả file).')
        return '\n\n'.join(ra)
    if ten == 'mail_chup':
        cho = CHO_ANH.setdefault(chat, [])
        for k in a.get('ma') or []:
            i = _id({'ma': k})
            if i not in cho:
                cho.append(i)
        return f'Đã ghi nhận, {len(cho)} mail sẽ được chụp gửi kèm ngay sau câu trả lời. Viết câu trả lời đầy đủ.'
    if ten == 'mail_tep':
        i = _id(a)
        d = os.path.join(DIR, 'tep', re.sub(r'\W', '', i)[-24:])
        os.makedirs(d, exist_ok=True)
        dong = []
        for at in _api(f'/me/messages/{i}/attachments?$select=Id,Name,Size,IsInline').get('value', []):
            ten_f = str(at.get('name') or '')
            if at.get('isInline') or not ten_f.lower().endswith('.pdf') or (at.get('size') or 0) > MAX_TEP:
                if not at.get('isInline'):
                    dong.append(f"(không phải PDF: {ten_f})")
                continue
            p = os.path.join(d, _ten_tep(ten_f))
            if not os.path.exists(p):
                with open(p, 'wb') as f:
                    f.write(base64.b64decode(_api(f"/me/messages/{i}/attachments/{at['id']}").get('contentBytes') or ''))
            so, vv = _vv(p)
            k = next((x for x, v in TEPMA.items() if v['p'] == p), None) or f'F{len(TEPMA) + 1}'
            TEPMA[k] = {'p': p, 'ten': ten_f, 'so': so, 'vv': vv, 'trang': so_trang(p)}
            dong.append(f"{k} | {ten_f} | Số: {so or '?'} | V/v: {vv or '(không đọc được, đoán theo tên file)'} | {TEPMA[k]['trang'] or '?'} trang")
        return f'{len(dong)} file:\n' + '\n'.join(dong)
    if ten == 'mail_doc_tep':
        v = TEPMA.get(str(a.get('f') or '').upper().strip())
        if not v:
            raise ValueError(f"không có file {a.get('f')}; gọi mail_tep trước. Đang có: {', '.join(TEPMA) or 'chưa có'}")
        t = subprocess.run(['pdftotext', '-layout', v['p'], '-'], capture_output=True, text=True, timeout=120).stdout
        t = re.sub(r'[ \t]{3,}', '  ', t).strip()
        if len(re.sub(r'\s', '', t)) > 200:
            return f"FILE {v['ten']} ({v['trang']} trang) — toàn bộ chữ:\n" + t[:24000] + ('\n…(còn nữa)' if len(t) > 24000 else '')
        return _anh_trang(v, a.get('trang'))  # PDF scan (không có lớp chữ) → đưa ảnh trang cho em đọc
    if ten == 'mail_chup_cv':
        ds = a.get('tep') or []
        if not ds and a.get('ma'):
            ai('mail_tep', {'ma': a['ma']}, z, chat)
            ds = [{'f': k, 'ten': 'CV ' + (v['vv'] or v['ten'][:-4])[:90]} for k, v in TEPMA.items()]
        chon = []
        for x in ds:
            v = TEPMA.get(str(x.get('f') or '').upper())
            if not v:
                raise ValueError(f"không có file {x.get('f')}; gọi mail_tep trước")
            if all(v['p'] != c['p'] for c in chon):
                chon.append({'p': v['p'], 'ten': str(x.get('ten') or ten_cv(v['p'], v['ten']))[:120], 'trang': v['trang'] or 1})
        cu = CHO_HOI.get(chat) or {'ds': [], 'nhom': False}  # gọi nhiều lần trong 1 lượt (nhiều mail) → gộp chung 1 danh sách
        chon = cu['ds'] + [c for c in chon if all(c['p'] != d['p'] for d in cu['ds'])]
        CHO_HOI[chat] = {'ds': chon, 'nhom': bool(a.get('nhom')) or cu['nhom'], 'luc': time.time()}
        return (f'Đã ghi nhận {len(chon)} công văn ({sum(c["trang"] for c in chon)} trang). CHƯA gửi ảnh: ngay sau câu trả lời, hệ thống tự gửi danh sách đánh số và hỏi Anh muốn gửi toàn bộ hay CV nào. '
                'Câu trả lời chỉ 1 dòng (mail nào, bao nhiêu CV), KHÔNG liệt kê lại danh sách.')
    if ten == 'mail_dua_duyet':
        i = _id(a)
        m = _api(f'/me/messages/{i}?$select=Id,Subject,From,ReceivedDateTime,HasAttachments,Body')
        x = next((v for v in (cfg().get('ds') or {}).values() if v.get('id') == i), None) or _nhan(z, m)
        return f"Thư đã nằm trong danh sách chờ duyệt: #{x['n']} ({x['tieu_de'][:120]}). Anh nhắn \"duyệt {x['n']}\" để gửi nhóm Công Văn."
    raise ValueError('không có công cụ này')


def chay_hen(z):
    """Tới giờ hẹn → gửi CV (gọi mỗi 30 giây từ luồng mail)."""
    with KHOA:
        hen = cfg().get('hen') or []
        toi = [h for h in hen if dt.datetime.fromisoformat(h['luc']) <= dt.datetime.now()]
        if not toi:
            return
        _sua(hen=[h for h in hen if h not in toi])  # xoá trước khi gửi: bot có chết giữa chừng cũng không gửi lặp
    for h in toi:
        try:
            tre = (dt.datetime.now() - dt.datetime.fromisoformat(h['luc'])).total_seconds()
            if tre > 6 * 3600:  # bot tắt quá lâu → không gửi muộn, báo Anh
                z.text(h['chat'], f"⚠️ Hẹn số {h['so']} ({len(h['ds'])} CV lúc {h['luc'][11:16]} {h['luc'][8:10]}/{h['luc'][5:7]}) em lỡ giờ (bot tắt), chưa gửi. Anh nhắn lại giúp em nha.")
                continue
            nc = cfg().get('nhom')
            ds = [d for d in h['ds'] if os.path.exists(d['p'])]
            if h['nhom'] and not nc:
                z.text(h['chat'], f"⚠️ Tới giờ hẹn số {h['so']} nhưng em chưa biết nhóm Công Văn, chưa gửi được ạ.")
                continue
            gui_trang_cv(z, nc if h['nhom'] else h['chat'], [(d['p'], d['ten']) for d in ds], bao=h['chat'])
            _log(f"mail: đã gửi hẹn số {h['so']} ({len(ds)} CV)")
            z.text(h['chat'], f"✅ Đã gửi {len(ds)} CV " + ('vào nhóm Công Văn' if h['nhom'] else '') + f" theo hẹn {h['luc'][11:16]}." + (f" ({len(h['ds']) - len(ds)} file không còn trên máy)" if len(ds) < len(h['ds']) else ''))
            if h.get('x') and h['nhom']:
                x = (cfg().get('ds') or {}).get(str(h['x']))
                if x:
                    x.update(trang_thai='da', luc_gui=dt.datetime.now().strftime('%H:%M %d/%m'))
                    _luu_thu(x)
        except Exception as e:  # noqa: BLE001
            _log('mail: gửi hẹn lỗi', type(e).__name__, str(e)[:150])


def lenh_hen(z, chat, q):
    """'lịch CV' / 'huỷ hẹn 2' → True nếu đã xử lý."""
    hen = cfg().get('hen') or []
    if q in ('lich cv', 'lich cong van', 'hen cv', 'lich hen cv', 'xem hen', 'lich gui cv', 'ds hen'):
        z.text(chat, ('⏰ Lịch gửi CV đã hẹn:\n' + '\n'.join(f"{h['so']}. {h['luc'][11:16]} {h['luc'][8:10]}/{h['luc'][5:7]} • {len(h['ds'])} CV • " + ('nhóm Công Văn' if h['nhom'] else 'riêng Anh')
                                                          + ''.join(f"\n   – {d['ten']}" for d in h['ds'][:6]) for h in hen) + '\n\nHuỷ: nhắn "huỷ hẹn <số>".') if hen else 'Dạ hiện không có hẹn gửi CV nào ạ.')
        return True
    m = re.fullmatch(r'(?:huy|bo|xoa)\s+(?:hen|lich)(?:\s+(?:cv|so))*\s*(\d+|het|tat ca)?', q)
    if not m:
        return False
    if not m.group(1):
        z.text(chat, 'Dạ Anh muốn huỷ hẹn số mấy? Nhắn "lịch CV" để xem số hẹn ạ.') if len(hen) != 1 else None
        if len(hen) != 1:
            return True
    bo = hen if m.group(1) in ('het', 'tat ca') else [h for h in hen if str(h['so']) == (m.group(1) or str(hen[0]['so']))]
    if not bo:
        z.text(chat, f'Dạ không có hẹn số {m.group(1)} ạ.')
        return True
    _sua(hen=[h for h in hen if h not in bo])
    z.text(chat, f"✅ Đã huỷ {len(bo)} hẹn gửi CV.")
    return True


def _chay(z):
    bao_het = 0
    while True:
        try:
            xem_hop_thu(z)
            if cfg().get('loi'):
                _sua(loi=0)
        except HetPhien as e:
            c = cfg()
            if c.get('bat') and c.get('chat') and time.time() - bao_het > 12 * 3600:
                bao_het = time.time()
                _log('mail: hết phiên', e)
                z.text(c['chat'], '⚠️ Phiên Outlook Web của bot đã hết hạn, em tạm chưa đọc được mail. '
                                  'Anh mở Claude trên Mac nhắn "đăng nhập lại mail bot" (1 phút) nha.')
        except Exception as e:  # noqa: BLE001  mạng chập chờn: lần sau thử lại
            n = int(cfg().get('loi', 0)) + 1
            _sua(loi=n)
            _log('mail: lỗi', type(e).__name__, str(e)[:150])
        for _ in range(CHU_KY // 30):  # giữa 2 lần xem hộp thư: 30 giây kiểm hẹn gửi CV 1 lần
            with contextlib.suppress(Exception):
                chay_hen(z)
            time.sleep(30)


def bat_dau(z, log):
    """Gọi 1 lần lúc bot khởi động: chạy luồng xem hộp thư ngầm (không làm chậm trả lời tin Zalo)."""
    global _log, _z
    _log, _z = log, z
    threading.Thread(target=_chay, args=(z,), daemon=True, name='mail').start()


# ---------- chụp ảnh Công văn ----------
CSS_THU = """body{margin:0;background:#fff}#w{display:inline-block;width:1100px;font:21px/1.5 Arial,sans-serif;color:#111}
.b{padding:28px 36px}.hd{border-bottom:3px solid #0b6b3a;padding-bottom:12px;margin-bottom:12px}.hd b{font-size:27px;color:#0b6b3a;display:block}
.hd span{color:#555;font-size:18px}.nd img{max-width:100%}.nd img[src^=http],.nd img[src^=cid]{display:none}.nd table{border-collapse:collapse;max-width:100%}.nd td,.nd th{border:1px solid #bbb;padding:3px 6px}"""


def _sach(h):
    h = re.sub(r'(?is)<(script|style|iframe|object|embed|link|meta|base|form)\b.*?(</\1>|>)', '', h or '')
    h = re.sub(r'(?i)\son\w+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', '', h)
    return re.sub(r'(?i)(href|src)\s*=\s*("|\')\s*javascript:[^"\']*\2', '', h)


def anh_thu(x, out):
    """Không có PDF / ảnh đính kèm → chụp nội dung thư."""
    import render
    with open(os.path.join(DIR, str(x['n']), 'noi_dung.html'), encoding='utf-8') as f:
        nd = _sach(f.read())
    doc = (f'<!doctype html><meta charset="utf-8">{render.CSP}<style>{CSS_THU}</style><div id="w"><div class="b">'
           f'<div class="hd"><b>{html.escape(x["tieu_de"])}</b><span>Từ: {html.escape(x["tu"])} • {html.escape(x["gio"])}</span></div>'
           f'<div class="nd">{nd}</div></div></div>{render.MEASURE}')
    return render.shoot([doc], out)


def anh_cv(x):
    """→ ([ảnh], [file khác]) để gửi nhóm. PDF: mỗi trang 1 ảnh; ảnh đính kèm: gửi nguyên; không có → chụp thân thư."""
    import render
    out = os.path.join(DIR, str(x['n']), 'anh')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    anh, khac = [], []
    for i, t in enumerate(x['tep']):
        p = t.get('p')
        if not p or not os.path.exists(p):
            continue
        if p.lower().endswith('.pdf'):
            goc = os.path.join(out, f'{i:02d}')
            subprocess.run(['pdftoppm', '-png', '-r', '170', '-l', str(MAX_TRANG), p, goc], capture_output=True, timeout=300)
            for f in sorted(x for x in os.listdir(out) if x.startswith(f'{i:02d}-') and x.endswith('.png')):
                render.nhe(os.path.join(out, f))
                anh.append(os.path.join(out, f))
        elif p.lower().endswith(('.png', '.jpg', '.jpeg')):
            q = os.path.join(out, f'{i:02d}-anh.png')
            from PIL import Image
            Image.open(p).convert('RGB').save(q)
            render.nhe(q)
            anh.append(q)
        else:
            khac.append(t)
    if not anh:
        anh = anh_thu(x, out)
    return anh, khac


def gui_cv(z, chat, x, nhom=None):
    """nhom=None: gửi xem trước vào chat riêng; có nhom: gửi vào nhóm Công Văn."""
    noi = nhom or chat
    anh, khac = anh_cv(x)
    ten = x['tieu_de'][:200]
    for i, a in enumerate(anh):
        cap = (f"📄 {ten}\nTừ: {x['tu'].split('<')[0].strip()} • {x['gio']}" if i == 0 else '') + (f"\nTrang {i + 1}/{len(anh)}" if len(anh) > 1 else '')
        z.photo(noi, a, cap.strip())
    for t in khac:
        z.file(noi, t['p'], t['ten'])
    return len(anh), len(khac)


# ---------- lệnh ----------
def lenh(z, chat, text):
    """Lệnh mail trong chat riêng → True nếu đã xử lý."""
    if chat.startswith('zgr-'):
        return False
    if chon(z, chat, text):
        return True
    if lenh_hen(z, chat, query.norm(text)):
        return True
    q, goc = query.norm(text), text.strip()
    c = cfg()
    if q in ('dang nhap mail', 'login mail', 'dang nhap outlook', 'ket noi mail', 'dang nhap lai mail'):
        dang_nhap(z, chat)
        return True
    if q in ('tat mail', 'ngung mail', 'dung mail', 'bat mail', 'mo mail'):
        bat = q.startswith(('bat', 'mo'))
        _sua(bat=bat, **({'moc': _bay_gio()} if bat and not c.get('bat') else {}))
        z.text(chat, '✅ Đã bật đọc mail, có thư mới em gửi Anh.' if bat else '✅ Đã tắt đọc mail. Nhắn "bật mail" để chạy lại.')
        return True
    if q in ('mail', 'mail moi', 'check mail', 'kiem tra mail', 'xem mail', 'ds mail', 'danh sach mail', 'cong van', 'ds cong van'):
        ds = [x for x in (c.get('ds') or {}).values() if x.get('trang_thai') == 'cho']
        tt = ('chưa có phiên Outlook Web (nhờ Claude trên Mac đăng nhập)' if not os.path.exists(STATE) else 'đang tắt' if not c.get('bat') else 'đang chạy, 3 phút xem 1 lần')
        nhom = 'đã có' if c.get('nhom') else 'CHƯA có (vào nhóm tag bot nhắn "đặt nhóm công văn")'
        z.text(chat, f"📬 Mail Outlook: {tt}\n• Nhóm Công Văn: {nhom}\n"
                     + (f"• {len(ds)} thư chờ duyệt:\n" + '\n'.join(f"  #{x['n']} {x['gio'][:11]} {x['tieu_de'][:80]}" for x in sorted(ds, key=lambda x: x['n'])[-15:])
                        if ds else '• Không có thư chờ duyệt.')
                     + ('\n\nNhắn "duyệt N" / "xem N" / "bỏ N".' if ds else ''))
        return True
    m = re.fullmatch(r'(duyet|xem|xem truoc|bo|bo qua|huy)(?: cv| thu| mail)? ?(?:so )?(\d+)( lai)?', q)
    if not m:
        return False
    x = (c.get('ds') or {}).get(m.group(2))
    if not x and m.group(1) != 'duyet':
        return False  # "xem 7"... không phải số thư → để bot hiểu như câu hỏi thường
    if not x:
        z.text(chat, f'Dạ em không thấy thư #{m.group(2)}. Nhắn "mail" để xem danh sách.')
        return True
    loai = m.group(1)
    if loai.startswith(('bo', 'huy')):
        x['trang_thai'] = 'bo'
        _luu_thu(x)
        z.text(chat, f"Đã bỏ qua thư #{x['n']}.")
        return True
    if loai.startswith('xem'):
        z.text(chat, f"Dạ em chụp thư #{x['n']} cho Anh xem trước…")
        a, k = gui_cv(z, chat, x)
        z.text(chat, f"Bản xem trước: {a} ảnh" + (f", {k} file" if k else '') + f". Nhắn \"duyệt {x['n']}\" để gửi nhóm Công Văn.")
        return True
    if not c.get('nhom'):
        z.text(chat, 'Dạ em chưa biết nhóm Công Văn. Anh thêm bot vào nhóm, tag bot nhắn "đặt nhóm công văn" rồi duyệt lại nha.')
        return True
    if x.get('trang_thai') == 'da':
        z.text(chat, f"Thư #{x['n']} đã gửi nhóm lúc {x.get('luc_gui', '')} rồi ạ. Nhắn \"duyệt {x['n']} lại\" nếu muốn gửi lần nữa.")
        if not q.endswith('lai'):
            return True
    pdf = [t for t in x['tep'] if (t.get('p') or '').lower().endswith('.pdf') and os.path.exists(t['p'])]
    if len(pdf) > 1:  # nhiều công văn → hỏi Anh gửi toàn bộ hay CV nào (Tân chốt 01/01/2027)
        hoi_chon(z, chat, [{'p': t['p'], 'ten': ten_cv(t['p'], t['ten']), 'trang': t.get('trang') or so_trang(t['p']) or 1} for t in pdf], True, x['n'])
        return True
    z.text(chat, f"Dạ em đang gửi thư #{x['n']} vào nhóm Công Văn…")
    a, k = gui_cv(z, chat, x, c['nhom'])
    x.update(trang_thai='da', luc_gui=dt.datetime.now().strftime('%H:%M %d/%m'))
    _luu_thu(x)
    _log(f"mail: đã gửi #{x['n']} vào nhóm Công Văn")
    z.text(chat, f"✅ Đã gửi thư #{x['n']} vào nhóm Công Văn ({a} ảnh" + (f", {k} file" if k else '') + ').')
    return True


def _luu_thu(x):
    with KHOA:
        c = cfg()
        ds = c.get('ds') or {}
        ds[str(x['n'])] = x
        _sua(ds=ds)


def la_lenh_nhom(q):
    return q in ('dat nhom cong van', 'day la nhom cong van', 'nhom cong van', 'set nhom cong van', 'dat group cong van')


def dat_nhom(z, gid):
    _sua(nhom=gid)
    _log('mail: đặt nhóm Công Văn')
    z.text(gid, '✅ Em đã nhận nhóm này là nhóm Công Văn. Em chỉ gửi công văn vào đây khi Anh Tân duyệt.')
