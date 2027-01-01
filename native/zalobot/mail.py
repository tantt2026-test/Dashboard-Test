"""Mail Outlook (Microsoft Graph, chỉ quyền ĐỌC) → AI tóm tắt → gửi riêng Anh Tân → Anh nhắn "duyệt N" → chụp Công văn gửi nhóm Công Văn.

Tân chốt 01/01/2027. Không gửi gì vào nhóm khi Anh chưa duyệt. Mọi file cấu hình / khoá chỉ nằm trên máy bot (HOME), không có trong repo:
  mail.json        {client_id, tenant, chat (chat riêng của Anh), nhom (nhóm Công Văn), bat, moc, so, ds{N: thư}}
  mail_token.json  phiên đăng nhập Microsoft (refresh token) — chmod 600, không bao giờ in ra
  mail/<N>/        file đính kèm + nội dung thư đã tải
Lệnh (chat riêng): mail · đăng nhập mail · mail id <client id> <tenant id> · xem N · duyệt N · bỏ N · tắt mail · bật mail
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
CFG, TOK, DIR = (os.path.join(HOME, f) for f in ('mail.json', 'mail_token.json', 'mail'))
GRAPH = 'https://graph.microsoft.com/v1.0'
SCOPE = 'offline_access User.Read Mail.Read'
CHU_KY = 180          # giây giữa 2 lần xem hộp thư
MAX_TEP = 25_000_000  # byte / file đính kèm
MAX_TRANG = 15        # trang / file PDF khi chụp
GIU = 60              # số thư giữ lại trong danh sách
KHOA = threading.RLock()
_GUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)
_log = print
_z = None
_dang_nhap = threading.Event()  # đang chờ Anh nhập mã đăng nhập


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


# ---------- Microsoft ----------
class HetPhien(Exception):
    """Phiên đăng nhập hết hạn / bị thu hồi → Anh đăng nhập lại."""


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


def _dang_nhap_url(c, duoi):
    return f"https://login.microsoftonline.com/{c.get('tenant') or 'organizations'}/oauth2/v2.0/{duoi}"


def _luu_token(j):
    _save(TOK, {'refresh': j.get('refresh_token') or _load(TOK, {}).get('refresh'), 'access': j['access_token'],
                'exp': time.time() + int(j.get('expires_in', 3600)) - 120})


def _access():
    t = _load(TOK, {})
    if t.get('access') and time.time() < t.get('exp', 0):
        return t['access']
    if not t.get('refresh'):
        raise HetPhien('chưa đăng nhập')
    c = cfg()
    st, j = _http(_dang_nhap_url(c, 'token'), {'client_id': c['client_id'], 'grant_type': 'refresh_token',
                                                 'refresh_token': t['refresh'], 'scope': SCOPE})
    if st != 200 or 'access_token' not in j:
        if j.get('error') in ('invalid_grant', 'interaction_required', 'unauthorized_client', 'invalid_client'):
            raise HetPhien(j.get('error'))
        raise RuntimeError(f"làm mới phiên lỗi {st} {j.get('error')}")
    _luu_token(j)
    return j['access_token']


def _api(path, raw=False, lan=0):
    url = path if path.startswith('http') else GRAPH + path
    st, j = _http(url, headers={'Authorization': 'Bearer ' + _access(), 'Prefer': 'outlook.body-content-type="html"'}, raw=raw)
    if st == 401 and lan == 0:
        with contextlib.suppress(OSError):
            t = _load(TOK, {})
            t['exp'] = 0
            _save(TOK, t)
        return _api(path, raw, 1)
    if st != 200:
        raise RuntimeError(f"Graph {st} {(j.get('error') or {}).get('code') if isinstance(j, dict) else ''}")
    return j


def dang_nhap(z, chat):
    """Đăng nhập kiểu mã thiết bị: bot nhắn mã, Anh mở microsoft.com/devicelogin tự nhập + đăng nhập. Mật khẩu không đi qua bot."""
    c = cfg()
    if not c.get('client_id'):
        return z.text(chat, 'Dạ em chưa có mã ứng dụng Microsoft. Anh đăng ký ứng dụng xong nhắn em:\nmail id <Application (client) ID> <Directory (tenant) ID>')
    if _dang_nhap.is_set():
        return z.text(chat, 'Dạ em đang chờ Anh nhập mã đăng nhập ở tin trước ạ.')
    st, j = _http(_dang_nhap_url(c, 'devicecode'), {'client_id': c['client_id'], 'scope': SCOPE})
    if st != 200 or 'device_code' not in j:
        _log('mail: devicecode lỗi', st, j.get('error'))
        return z.text(chat, f"Dạ Microsoft từ chối đăng nhập ({j.get('error') or st}). "
                            'Anh xem lại mã ứng dụng, và đã bật "Allow public client flows = Yes" trong mục Authentication chưa ạ.')
    z.text(chat, f"🔐 Đăng nhập mail Outlook cho bot:\n1. Mở {j.get('verification_uri', 'https://microsoft.com/devicelogin')}\n"
                 f"2. Nhập mã: {j['user_code']}\n3. Đăng nhập mail Masan như bình thường, bấm Chấp nhận (chỉ quyền ĐỌC mail).\n"
                 f"Mã hết hạn sau {int(j.get('expires_in', 900)) // 60} phút.")
    _dang_nhap.set()
    threading.Thread(target=_cho_ma, args=(z, chat, c, j), daemon=True).start()


def _cho_ma(z, chat, c, j):
    try:
        het, nghi = time.time() + int(j.get('expires_in', 900)), int(j.get('interval', 5))
        while time.time() < het:
            time.sleep(nghi)
            st, t = _http(_dang_nhap_url(c, 'token'), {'client_id': c['client_id'], 'device_code': j['device_code'],
                                                        'grant_type': 'urn:ietf:params:oauth:grant-type:device_code'})
            if st == 200 and 'access_token' in t:
                _luu_token(t)
                me = _api('/me?$select=displayName,mail,userPrincipalName')
                _sua(chat=chat, bat=True, moc=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), loi=0)
                _log('mail: đăng nhập xong')
                return z.text(chat, f"✅ Em đã đọc được hộp thư của {me.get('displayName') or 'Anh'}. "
                                    'Từ giờ có mail mới em tóm tắt gửi Anh ở đây. Nhắn "mail" để xem danh sách, "tắt mail" để ngưng.')
            e = t.get('error')
            if e == 'slow_down':
                nghi += 5
            elif e != 'authorization_pending':
                _log('mail: đăng nhập lỗi', e)
                msg = ('IT Masan chưa cho ứng dụng này đọc mail (cần quản trị viên phê duyệt)' if 'consent' in str(t.get('error_description', '')).lower()
                       or e in ('invalid_grant', 'access_denied') and 'AADSTS65001' in str(t.get('error_description', '')) else f'Microsoft báo lỗi {e}')
                return z.text(chat, f'⚠️ Đăng nhập chưa được: {msg}. Anh nhắn "đăng nhập mail" để thử lại.')
        z.text(chat, 'Mã đăng nhập hết hạn rồi Anh. Nhắn "đăng nhập mail" để lấy mã mới nha.')
    except Exception:  # noqa: BLE001
        _log('mail: lỗi chờ đăng nhập\n' + traceback.format_exc()[-800:])
    finally:
        _dang_nhap.clear()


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
        ds = _api(f"/me/messages/{m['id']}/attachments?$select=id,name,contentType,size,isInline").get('value', [])
        for a in ds:
            if a.get('isInline') or a.get('@odata.type', '').endswith('itemAttachment') or (a.get('size') or 0) > MAX_TEP:
                if (a.get('size') or 0) > MAX_TEP:
                    tep.append({'ten': a.get('name'), 'bo': 'quá nặng'})
                continue
            st, b = _http(f"{GRAPH}/me/messages/{m['id']}/attachments/{a['id']}/$value", headers={'Authorization': 'Bearer ' + _access()}, raw=True, timeout=180)
            if st != 200:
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
Viết tiếng Việt có dấu, câu ngắn kiểu "tác chiến", KHÔNG dùng markdown (không **, không #), tối đa 7 gạch đầu dòng "• ", mỗi dòng ≤ 160 ký tự:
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
    return (f"📩 CV #{x['n']} • {x['gio']}\nTừ: {x['tu']}\nTiêu đề: {x['tieu_de']}\n"
            + (f"📎 {_dong_tep(x['tep'])}\n" if x['tep'] else '')
            + f"\n{x['tom']}\n\n👉 Nhắn \"duyệt {x['n']}\" để gửi nhóm Công Văn · \"xem {x['n']}\" xem ảnh trước · \"bỏ {x['n']}\" bỏ qua.")


# ---------- vòng lặp ----------
def xem_hop_thu(z):
    c = cfg()
    if not (c.get('bat') and c.get('chat') and os.path.exists(TOK)):
        return 0
    moc = c.get('moc') or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    q = urllib.parse.quote(f'receivedDateTime ge {moc}')
    ds = _api(f"/me/mailFolders/inbox/messages?$filter={q}&$orderby=receivedDateTime asc&$top=15"
              "&$select=id,subject,from,receivedDateTime,hasAttachments,body,importance").get('value', [])
    da = set(c.get('da_xem') or [])
    moi = [m for m in ds if m['id'] not in da]
    for m in moi:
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
            _sua(ds=dsx, moc=m['receivedDateTime'], da_xem=((c.get('da_xem') or []) + [m['id']])[-300:])
        z.text(cfg()['chat'], tin(x))
        _log(f'mail: thư mới #{n}')
    return len(moi)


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
                z.text(c['chat'], '⚠️ Phiên đăng nhập mail Outlook của bot đã hết hạn. Anh nhắn "đăng nhập mail" để đăng nhập lại nha.')
        except Exception as e:  # noqa: BLE001  mạng chập chờn: lần sau thử lại
            n = int(cfg().get('loi', 0)) + 1
            _sua(loi=n)
            _log('mail: lỗi', type(e).__name__, str(e)[:150])
        time.sleep(CHU_KY)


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
    q, goc = query.norm(text), text.strip()
    c = cfg()
    if q.startswith('mail id') or (q.startswith('mail') and len(_GUID.findall(goc)) >= 2):
        g = _GUID.findall(goc)
        if len(g) < 2:
            z.text(chat, 'Dạ Anh nhắn theo mẫu: mail id <Application (client) ID> <Directory (tenant) ID> (2 mã dạng xxxxxxxx-xxxx-…).')
            return True
        _sua(client_id=g[0].lower(), tenant=g[1].lower(), chat=chat)
        z.text(chat, '✅ Em lưu mã ứng dụng rồi (chỉ lưu trên máy bot). Giờ em gửi mã đăng nhập cho Anh.')
        dang_nhap(z, chat)
        return True
    if q in ('dang nhap mail', 'login mail', 'dang nhap outlook', 'ket noi mail', 'dang nhap lai mail'):
        dang_nhap(z, chat)
        return True
    if q in ('tat mail', 'ngung mail', 'dung mail', 'bat mail', 'mo mail'):
        bat = q.startswith(('bat', 'mo'))
        _sua(bat=bat, **({'moc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} if bat and not c.get('bat') else {}))
        z.text(chat, '✅ Đã bật đọc mail, có thư mới em gửi Anh.' if bat else '✅ Đã tắt đọc mail. Nhắn "bật mail" để chạy lại.')
        return True
    if q in ('mail', 'mail moi', 'check mail', 'kiem tra mail', 'xem mail', 'ds mail', 'danh sach mail', 'cong van', 'ds cong van'):
        ds = [x for x in (c.get('ds') or {}).values() if x.get('trang_thai') == 'cho']
        tt = ('chưa đăng nhập (nhắn "đăng nhập mail")' if not os.path.exists(TOK) else 'đang tắt' if not c.get('bat') else 'đang chạy, 3 phút xem 1 lần')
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
