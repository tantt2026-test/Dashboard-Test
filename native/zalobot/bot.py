"""Zalo Bot KPI (bot.zaloplatforms.com) — chạy nền trên Mac (install.sh) hoặc điện thoại Android F-51C (Termux).

Nhắn tên báo cáo / tên nhân viên / ngày → bot trả ảnh báo cáo, tính bằng App.py + data mới nhất trên GitHub
(cùng bộ tính local_engine.py với app Mac) → số giống app.
An toàn: chỉ nghe lệnh của người đã ghép bằng mã 1 lần (allowed.json). Nhóm chat chỉ nhận báo cáo sau khi chính người đó
nhắn '@bot bật nhóm' trong nhóm (groups.json); thành viên khác nhắn thì bot im lặng.
Mã bot: ~/.kpi_zalo_bot_token — không ghi vào log, không đưa vào tham số lệnh."""
import contextlib
import datetime as dt
import json
import mimetypes
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOME = os.environ.get('KPI_BOT_HOME') or os.path.expanduser('~/.kpi_work/zalobot')
TOKEN_FILE = os.path.expanduser('~/.kpi_zalo_bot_token')
ALLOWED, PAIR, SCHED, GROUPS = (os.path.join(HOME, f) for f in ('allowed.json', 'pair.json', 'schedule.json', 'groups.json'))
CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem' if sys.platform == 'darwin' else None)
FETCH_EVERY = 180  # giây
CHO = 5  # phút chờ data đồng bộ; quá thì gửi luôn bằng data đang có (Tân cần báo cáo đúng giờ) và nói rõ data lúc mấy giờ
SYNC = {False: [(6, 30), (13, 30), (15, 15), (17, 40), (18, 30), (21, 45)], True: [(13, 30), (18, 30)]}  # giờ Onetech Sync trên F-51C (True: Chủ nhật)
DEPTH = '40'  # số commit giữ lại: đủ để tìm lần đổi data gần nhất (chỉ 1 commit thì mọi file bị coi là vừa đổi)
sys.path[:0] = [HERE, os.path.join(REPO, 'native', 'pipeline')]

import ai  # noqa: E402
import loi  # noqa: E402
import mau  # noqa: E402
import mail  # noqa: E402
import mtn  # noqa: E402
import nghe  # noqa: E402
import ngay  # noqa: E402
import query  # noqa: E402
import render  # noqa: E402
import schedule  # noqa: E402
import tim  # noqa: E402
import xep  # noqa: E402


def log(*a):
    print(dt.datetime.now().isoformat(' ', 'seconds'), *a, file=sys.__stdout__, flush=True)  # __stdout__: lúc App.py đang tính, stdout bị chuyển hướng


def _load(p, default):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(p, v):
    tmp = p + '.tmp'
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False)
    os.replace(tmp, p)


# ---------- Zalo ----------
class Zalo:
    def __init__(self):
        with open(TOKEN_FILE) as f:
            self._base = f'https://bot-api.zaloplatforms.com/bot{f.read().strip()}/'
        self.name = ''  # tên hiển thị của bot, để bỏ phần '@tên bot' trong tin nhắn nhóm
        with contextlib.suppress(Exception):
            self.name = self.call('getMe', timeout=15)['result']['display_name']

    def call(self, fn, body=None, data=None, ctype='application/json', timeout=40):
        req = urllib.request.Request(self._base + fn, method='POST', headers={'Content-Type': ctype},
                                     data=data if data is not None else json.dumps(body or {}).encode())
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read())
            except ValueError:
                return {'ok': False, 'error_code': e.code}

    def _sent(self, r, what):
        if not r.get('ok'):
            log('gửi lỗi', what, r.get('error_code'), str(r.get('description'))[:150])
        return bool(r.get('ok'))

    def text(self, chat, s):
        return self._sent(self.call('sendMessage', {'chat_id': chat, 'text': s[:2000]}), 'text')

    def _up(self, fn, field, path, fields):
        b = uuid.uuid4().hex
        with open(path, 'rb') as f:
            img = f.read()
        ten = 'bao-cao' + (os.path.splitext(path)[1].lower() or '.png')
        parts = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields if v)
        parts += (f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{ten}"\r\n'
                  f'Content-Type: {mimetypes.guess_type(ten)[0] or "application/octet-stream"}\r\n\r\n').encode() + img + f'\r\n--{b}--\r\n'.encode()
        return self._sent(self.call(fn, data=parts, ctype=f'multipart/form-data; boundary={b}', timeout=90), field)

    def photo(self, chat, path, caption):
        return self._up('sendPhoto', 'photo', path, (('chat_id', chat), ('caption', caption[:2000])))

    def file(self, chat, path, name):
        return self._up('sendFile', 'file', path, (('chat_id', chat), ('file_name', name)))

    def typing(self, chat):
        with contextlib.suppress(Exception):
            self.call('sendChatAction', {'chat_id': chat, 'action': 'typing'}, timeout=8)


class NhieuNoi:
    """Gửi cùng 1 nội dung tới nhiều nơi (chat riêng + nhóm): báo cáo chỉ tính và dựng ảnh 1 lần. Dùng thay Zalo, bỏ qua tham số chat."""

    def __init__(self, z, chats):
        self.z, self.chats = z, chats

    def _moi_noi(self, fn):
        for c in self.chats:
            try:
                fn(c)
            except Exception as e:  # noqa: BLE001  1 nơi lỗi không chặn các nơi khác
                log('gửi lỗi', type(e).__name__)
        return True

    def text(self, _chat, s):
        return self._moi_noi(lambda c: self.z.text(c, s))

    def photo(self, _chat, path, caption):
        def one(c):  # tự thử lại từng nơi, để nơi đã nhận không bị gửi trùng
            if not self.z.photo(c, path, caption) and not self.z.photo(c, path, caption):
                self.z.text(c, 'Có 1 ảnh gửi bị lỗi: ' + caption.split('\n')[0])
        return self._moi_noi(one)

    def file(self, _chat, path, name):
        def one(c):
            if not self.z.file(c, path, name) and not self.z.file(c, path, name):
                self.z.text(c, f'File {name} gửi bị lỗi.')
        return self._moi_noi(one)

    def typing(self, _chat):
        self._moi_noi(self.z.typing)


class HD:
    """Bọc Zalo / NhieuNoi: ảnh báo cáo gửi dạng file gốc, Zalo không nén (API bot không có nút HD cho sendPhoto).
    Zalo không hiện chú thích của file → phần nhận xét gửi thành tin chữ, sau file."""

    def __init__(self, z):
        self.z, self.text, self.typing, self.file = z, z.text, z.typing, z.file

    def photo(self, chat, path, caption):
        dau, _, sau = caption.partition('\n')
        self.ten = getattr(self, 'ten', dau) if dau.startswith('Trang ') else dau
        ten = self.ten + (f' {dau}' if dau.startswith('Trang ') else '')
        ok = self.z.file(chat, render.goc(path), re.sub(r'\s+', ' ', re.sub(r'[\\/:*?"<>|•]+', '-', ten)).replace(' - ', ' ').strip()[:120] + '.png')
        if ok and sau.strip():
            self.z.text(chat, caption)
        return ok


def tach_hd(text):
    """'Tracking giữa ngày HD' → ('Tracking giữa ngày', True)."""
    new = re.sub(r'(?:\s+(?:gửi|ảnh|bản))*\s+hd\s*$|^\s*hd\s+', '', text, flags=re.I)
    return (new.strip(), True) if new != text and new.strip() else (text, False)


# ---------- dữ liệu ----------
class Data:
    def __init__(self):
        self.checked, self.plans, self.plan_day, self.restart, self.stale = 0, {}, None, False, False
        self._tim = self.ns_mk = None
        with contextlib.redirect_stdout(sys.stderr):
            import local_engine
        self.eng, self.root = local_engine, REPO

    def git(self, *a):
        env = {**os.environ, 'GIT_ASKPASS': os.path.join(HERE, 'askpass.sh'), 'GIT_TERMINAL_PROMPT': '0'}
        r = subprocess.run(['git', '-c', 'credential.helper=', *a], cwd=REPO, env=env, capture_output=True, text=True, timeout=180)
        if r.returncode:
            raise RuntimeError('git ' + a[0] + ' lỗi')
        return r.stdout.strip()

    def refresh(self, force=False):
        if not force and time.time() - self.checked < FETCH_EVERY:
            return
        try:
            self.git('fetch', '-q', '--depth', DEPTH, 'origin', 'main')
            old, new = self.git('rev-parse', 'HEAD'), self.git('rev-parse', 'FETCH_HEAD')
            if old != new:
                changed = self.git('diff', '--name-only', old, new)
                self.git('reset', '-q', '--hard', new)
                self.eng._apps.clear()
                self.eng._ns.clear()
                self.plans.clear()
                self.restart = any(x.startswith(('native/pipeline/', 'native/zalobot/')) for x in changed.splitlines())
                log('data mới', new[:8])
            self.checked, self.stale = time.time(), False
        except Exception as e:  # noqa: BLE001  mất mạng → dùng data đang có, báo rõ trong ảnh
            self.stale = True
            log('không lấy được data mới:', e)

    def when(self):
        t = dt.datetime.fromtimestamp(int(self.git('log', '-1', '--format=%ct', '--', 'data')))
        return t.strftime('%H:%M %d/%m/%Y')

    def synced(self):
        """Giờ lần đồng bộ Onetech gần nhất (không tính file up tay)."""
        t = self.git('log', '-1', '--format=%ct', '--author=Onetech Sync', '--', 'data')
        return dt.datetime.fromtimestamp(int(t)) if t else dt.datetime.min

    def _handle(self, msg):
        mk = msg.get('month_key') or (msg.get('req') or {}).get('month_key')
        if self.ns_mk and mk != self.ns_mk[1]:  # App.py nạp tháng khác → bảng đơn trong bộ nhớ không còn là của tháng cũ
            self.ns_mk = None
        with contextlib.redirect_stdout(sys.stderr):
            r = self.eng.handle({'id': 1, 'root': REPO, **msg})
        if r.get('error'):
            raise RuntimeError(r['error'])
        return r

    def months(self):
        """Tháng có data VÀ App.py đã cài cấu hình (đầu tháng mới Onetech đã đẩy data mà App.py chưa có tháng đó → coi như chưa có, dùng tháng trước; 01/01/2027 bot lỗi KeyError 'Thang01')."""
        d = os.path.join(REPO, 'data')
        co = self._thang_app()
        # xếp theo thứ tự tháng trong MONTH_OPTIONS của App.py (Thang09…Thang12, Thang01 = 01/2027 là mới nhất), không xếp theo tên
        thu = {k: i for i, k in enumerate(co)} if co else {}
        return sorted((x for x in os.listdir(d) if x.startswith('Thang') and os.path.isdir(os.path.join(d, x)) and (not co or x in co)),
                      key=lambda x: (thu.get(x, -1), x))

    def _thang_app(self):
        f = os.path.join(REPO, 'App.py')
        try:
            m = os.path.getmtime(f)
            if getattr(self, '_ta', (None,))[0] != m:
                with open(f, encoding='utf-8') as h:
                    self._ta = (m, list(dict.fromkeys(re.findall(r"(?m)^    '(Thang\d\d)': \{", h.read()))))
            return self._ta[1]
        except OSError:
            return []

    def plan(self, mk):
        if self.plan_day != dt.date.today():  # ngày mặc định của App.py đổi theo hôm nay
            self.plans.clear()
            self.plan_day = dt.date.today()
        if mk not in self.plans:
            self.plans[mk] = self._handle({'op': 'plan', 'month_key': mk})['plan']
        return self.plans[mk]

    def report(self, plan, rep, day, nv):
        r = self._handle({'req': {'month_key': plan['month_key'], 'date': day, 'code': rep['code'], 'name': rep['name'],
                                  'nav': None, 'ddkd': [nv] if nv else [], 'values': {}}})
        if r.get('status') not in ('ok', 'stop'):
            raise RuntimeError(str(r.get('status'))[:200])
        return r['items']

    def tab(self, plan, name, code, day):
        return self._handle({'req': {'month_key': plan['month_key'], 'date': day, 'code': code, 'name': name,
                                     'nav': name, 'ddkd': [], 'values': {}}})['items']

    def ns(self, plan, day):
        """Biến của App.py sau khi nạp đơn hàng của tháng (df…)."""
        app = self.eng._apps.get(REPO)
        if not app or self.ns_mk != (id(app), plan['month_key']):
            self.report(plan, next(r for r in plan['reports'] if r['code'] == 'PC_ON'), day.isoformat(), None)
            app = self.eng._apps[REPO]
            self.ns_mk = (id(app), plan['month_key'])
        return app.ns

    def tim(self):
        if not self._tim:
            self._tim = tim.Tim(self, HOME, CTX, log)
        return self._tim


def menu(plan):
    kpi = [r['name'] for r in plan['reports'] if r['group'] == 'kpi']
    sup = [r['name'] for r in plan['reports'] if r['group'] == 'sup']
    return ('📊 BÁO CÁO KPI (nhắn số hoặc tên)\n' + '\n'.join(kpi)
            + ('\n\n🎁 THƯỞNG (nhắn "thưởng …")\n' + '\n'.join(sup) if sup else '')
            + '\n\nVí dụ:\n• 1\n• doanh số Bích Trâm\n• 13 hôm qua\n• hội viên Long 10/12\n• thưởng bia\n• Cao Kỳ (trang 1 NV như app)\n• Cao Kỳ hôm qua\n\n💬 HỎI TỰ DO như ô 🔍 trên app:\n• NV nào bán Wake up 247 thấp nhất\n• KH nào chưa mua nước mắm của Thủy\n• DS Omachi theo NV tháng này so T11\n• Mã KH / tên KH bất kỳ\n\n🖼️ Theo mẫu:\n• MT đầu ngày (số đến hết hôm qua)\n• Tracking giữa ngày (số hôm nay)\n• DS Hội Viên (tuyến hôm nay)\n• ASO Focus\n\n🔍 Ảnh HD: thêm chữ HD ở cuối, vd "Tracking giữa ngày HD". Lịch tự gửi: "bật HD" / "tắt HD"\n\n⏰ Nhắn "hẹn" để cài giờ tự gửi, "lịch" để xem giờ đã cài.')


class Ask(Exception):
    """Câu nhắn chưa đủ rõ / chưa có số → nội dung trả lời lại người dùng."""


def bo_thang(q, today):
    """→ (câu bỏ chữ chỉ tháng, số tháng | None). Câu so sánh 2 tháng giữ nguyên."""
    if re.search(r'(?<!doanh )\bso (voi |sanh )?(t\d|thang)|\bso sanh\b|\btung thang\b', q):
        return q, None
    m = re.search(r'(?<![a-z0-9/])(?:thang |t)(\d{1,2})(?![\d/])', q)
    if m and 1 <= int(m[1]) <= 12:
        return re.sub(r'\s+', ' ', q[:m.start()] + ' ' + q[m.end():]).strip(), int(m[1])
    for w, k in ((r'thang (?:truoc|roi|vua roi|vua qua|qua|cu)', (today.month - 2) % 12 + 1), (r'thang (?:nay|hien tai)', today.month)):
        n, c = re.subn(rf'(?<![a-z0-9]){w}(?![a-z0-9])', ' ', q)
        if c:
            return re.sub(r'\s+', ' ', n).strip(), k
    return q, None


DAU_NGAY = ('MUC_TIEU_NGAY',)  # báo cáo mục tiêu: xem được cả ngày chưa có đơn (Tân hỏi 15/12/2026)


def resolve(data, text):
    """Câu nhắn → (plan, báo cáo, ngày ISO, NV | None); None = xin menu. Không hiểu → Ask."""
    q = query.norm(text)
    today = dt.date.today()
    mk = f'Thang{today.month:02d}'
    if mk not in data.months():  # đầu tháng chưa có data → tháng gần nhất
        mk = f'Thang{(today.month - 2) % 12 + 1:02d}'
    try:
        q, day = query.parse_date(q, today)
    except ValueError:
        raise Ask('Dạ ngày này không có trên lịch Anh ơi, Anh nhắn lại dạng 13/12 giúp em nha. (Ngày không hợp lệ)') from None
    if day:
        mk = f'Thang{day.month:02d}'
        if mk not in data.months():
            raise Ask(f'Dạ Anh ơi, em chưa có data tháng {day.month}/{day.year} ạ.')
    q, thang = bo_thang(q, today)
    if thang and thang != today.month and not day and query.goi_ten(q, [r for r in data.plan(mk)['reports'] if r['group'] in ('kpi', 'sup')]):  # 'combo tháng trước' → số chốt tháng đó
        mk = f'Thang{thang:02d}'
        if mk not in data.months():
            raise Ask(f'Dạ Anh ơi, em chưa có data tháng {thang} ạ.')
        cu = data.plan(mk)
        day = dt.date.fromisoformat(cu['dates'][-1]) if cu['dates'] else None
    elif thang and thang != today.month:
        q += f' thang {thang} nay_de_hoi_tu_do'  # doanh số / sản phẩm tháng khác → ô 🔍 trả lời
    plan = data.plan(mk)
    if not q and not day or q in ('menu', 'help', 'start', '/start', 'hi', 'hello', 'alo', 'chao', 'xin chao', 'danh sach'):
        return None
    reps = [r for r in plan['reports'] if r['group'] in ('kpi', 'sup')]
    dem = query.DEM if query.goi_ten(q, reps) or re.match(r'(bao cao |bc )?(so )?\d{1,2}( |$)', q) else set()
    q, rep = query.find_report(q, reps)
    q, nvs = query.find_nv(q, plan['nv'])
    if len(nvs) > 1:
        raise Ask('Dạ team mình có mấy bạn trùng tên, Anh nhắn rõ thêm họ giúp em nha:\n' + '\n'.join('• ' + n for n in nvs))
    rest = [w for w in query.leftover(q) if w not in dem]
    if rest or (not rep and not nvs):  # không đoán bừa: chữ lạ có thể là tên NV gõ sai → trả nhầm số cả team
        raise Ask(f'em chưa hiểu {"chữ “" + " ".join(rest) + "”" if rest else "ý Anh"}. Anh nhắn "menu" để xem cách hỏi nha.')
    if rep and rep['code'] in DAU_NGAY and not day and plan['month'] == today.month and plan['year'] == today.year:
        day = today  # 'mục tiêu ngày' không ghi ngày = mục tiêu của hôm nay
    som = rep and rep['code'] in DAU_NGAY and day and day == today and plan['month'] == today.month  # mục tiêu hôm nay: App tính được dù chưa có đơn
    if day and not som and (plan['year'] != day.year or day.isoformat() not in plan['dates']):  # hiểu câu hỏi rồi mới báo thiếu số: 'hôm nay thứ mấy' không phải hỏi số
        raise Ask(tim.chua_co(plan, day))
    rep = rep or next(r for r in reps if r['code'] == 'SUMMARY')
    return plan, rep, day.isoformat() if day else plan['default_date'], nvs[0] if nvs else None


def chi_ten_nv(text, plan):
    """Chỉ gõ tên NV (± ngày) → trang NV như app (không phải báo cáo Tổng hợp)."""
    try:
        q, _ = query.parse_date(query.norm(text), dt.date.today())
    except ValueError:
        return False
    rest, nvs = query.find_nv(q, plan['nv'])
    return bool(nvs) and not query.leftover(rest)


def tra_loi_tu_do(z, data, chat, text, sua=False):
    """Câu hỏi bất kỳ → trả lời như ô 🔍 Tìm kiếm trên app."""
    mk = f'Thang{dt.date.today().month:02d}'
    plan = data.plan(mk if mk in data.months() else data.months()[-1])
    r = data.tim().ask(plan, text)
    if r['kind'] == 'chu' and r['text'] == tim.KHONG_HIEU and not sua:  # gõ sai 1 phím ("comob", "Omchi") → sửa rồi hỏi lại 1 lần
        moi = data.tim().sua(plan, text)
        if moi:
            return answer(z, data, chat, moi, sua=True)
    if r['kind'] == 'chu':
        return z.text(chat, r['text'])
    sub = f"Số liệu tới {data.tim().asof} • Data lúc {data.when()}" + (' • CHƯA LẤY ĐƯỢC DATA MỚI (mất mạng)' if data.stale else '')
    return gui_anh(z, chat, r['title'], sub, r['items'], r['cap'], 6)


def gui_anh(z, chat, title, sub, items, cap0, most=render.MAX_PAGES):
    xep.xep(items)  # luôn xếp % thấp → cao
    tmp = tempfile.mkdtemp(prefix='kpibot')
    try:
        pages = render.render(title, sub, items, tmp, most)
        for i, p in enumerate(pages):
            cap = cap0 if i == 0 else f'Trang {i + 1}/{len(pages)}'
            if not z.photo(chat, p, cap) and not z.photo(chat, p, cap):
                z.text(chat, f'Dạ em xin lỗi Anh, ảnh {title} gửi bị lỗi. Anh nhắn lại giúp em một lần nữa nha.')
                return False
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def gui_trang(z, chat, trang, cap0, ten):
    tmp = tempfile.mkdtemp(prefix='kpibot')
    try:
        pages = render.shoot(trang, tmp)
        for i, p in enumerate(pages):
            cap = cap0 if i == 0 else f'Trang {i + 1}/{len(pages)}'
            if not z.photo(chat, p, cap) and not z.photo(chat, p, cap):
                z.text(chat, f'Dạ em xin lỗi Anh, ảnh {ten} gửi bị lỗi. Anh nhắn lại giúp em một lần nữa nha.')
                return False
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


NANG = ('PERFORMANCE', 'WEEKLY_PREVIEW')  # cả team: 7 phút / 2 phút trên F-51C (đo 15/12/2026)
CHI_BANG = {'MUC_TIEU_NGAY': 'CHI TIẾT THEO NV'}  # Tân chốt 15/12/2026: Mục tiêu ngày chỉ gửi bảng số theo NV, bỏ thẻ / chữ giải thích / logic


def chi_bang(rep, items):
    """Báo cáo trong CHI_BANG → chỉ giữ bảng nằm ngay sau tiêu đề đã chọn; không tìm thấy thì giữ nguyên cả báo cáo."""
    tim_ = CHI_BANG.get(rep['code'])
    if not tim_:
        return items
    for i, x in enumerate(items):
        if x['t'] == 'h' and tim_ in ''.join(str(r.get('x') or '') for r in x.get('r') or []):
            t = next((y for y in items[i + 1:] if y['t'] == 'tbl'), None)
            if t:
                return [t]
    return items


def the_mtn(z, data, chat, plan, rep, d, nv):
    """Mục tiêu ngày của 1 NV → thẻ dọc theo mẫu (Tân chốt 15/12/2026)."""
    c = mau.Ctx(data, plan, d, dt.date.today(), 'Mất mạng, chưa lấy được data mới' if data.stale else '')
    try:
        mau.set_ss(c, mau.split_total(mau.grab(c.items('TURNOVER'), 'Chỉ Tiêu Doanh Số')[1])[1])
    except Exception as e:  # noqa: BLE001  thiếu tên SS chỉ mất 1 chữ trên tiêu đề
        log('mtn: không lấy được tên SS', type(e).__name__)
    tmp = tempfile.mkdtemp(prefix='kpibot')
    try:
        p = render.shoot([mtn.the_nv(c, data.report(plan, rep, d, nv), nv)], tmp)[0]
        cap = f"{rep['name']}\nNgày {d[8:]}/{d[5:7]}/{d[:4]} • {nv} • Data lúc {data.when()}"
        if not z.photo(chat, p, cap) and not z.photo(chat, p, cap):
            z.text(chat, f'Dạ em xin lỗi Anh, ảnh {rep["name"]} gửi bị lỗi. Anh nhắn lại giúp em một lần nữa nha.')
            return False
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def send_report(z, data, chat, plan, rep, d, nv):
    if rep['code'] == 'MUC_TIEU_NGAY' and nv:
        return the_mtn(z, data, chat, plan, rep, d, nv)
    items = None
    if rep['code'] in NANG and not nv:  # App.py tính mấy phút trên điện thoại → lấy bản GitHub đã tính từ đúng data này
        items = data.tim().doc(plan, rep['code'], d, tu_tinh=False)
        if not items and getattr(z, 'nhanh', False):
            raise ValueError('báo cáo này đang tính lại, mất nhiều phút. Dùng kpi_luong (KPI từng NV), hoặc tra "hiệu suất của <tên NV> hôm nay", "viếng thăm hôm nay"')
        if not items:
            z.text(chat, 'Dạ báo cáo này em phải tính lại từ data mới, mất vài phút. Anh chờ em xíu, xong em gửi Anh liền nha.')
    items = items or data.report(plan, rep, d, nv)
    c = mau.Ctx(data, plan, d, dt.date.today(), 'Mất mạng, chưa lấy được data mới' if data.stale else '')
    try:
        trang = mau.chung(c, rep, items)
    except Exception:  # noqa: BLE001  App.py đổi bảng → vẫn gửi được theo cách cũ
        log('khuôn chung lỗi', rep['code'], traceback.format_exc()[-800:])
        trang = []
    if trang:
        if hasattr(z, 'them'):  # bộ não AI đọc thêm phần chi tiết không có trong ảnh
            z.them.append(items)
        ten = re.sub(r'^\d+\. *', '', rep['name'])
        return gui_trang(z, chat, trang, f"{ten}\n{nv or 'Cả team'} • ngày {d[8:]}/{d[5:7]}" + (f'\n\n{c.nx}' if c.nx else ''), ten)
    items = chi_bang(rep, items)
    dd = f'{d[8:]}/{d[5:7]}/{d[:4]}'
    sub = f"Ngày {dd} • {nv or 'Cả team'} • Data lúc {data.when()}" + (' • CHƯA LẤY ĐƯỢC DATA MỚI (mất mạng)' if data.stale else '')
    return gui_anh(z, chat, rep['name'], sub, items, f"{rep['name']}\n{sub}")


# ---------- báo cáo theo mẫu ảnh ----------
BO = ['TO', 'ASO', 'COMBO', 'PLAN']  # PLAN = Plan HV & Sell Out mỗi NV 1 ảnh (Tân chốt 29/12/2026, từ 13:45). bộ báo cáo theo giờ. Tân chốt 29/12/2026: từ 13:45 ngưng DS HV chưa đạt & Cap trần trong lịch (vẫn gọi tay được)


TEN_BO = {'qua': 'MT đầu ngày', 'nay': 'Tracking giữa ngày'}  # tên Tân đặt 14/12/2026 (tên cũ: bộ sáng / bộ trưa)


def mau_req(text):
    """→ (các mẫu, 'qua' | 'nay') nếu câu nhắn gọi báo cáo theo mẫu ảnh; không thì None."""
    q = query.norm(text)
    if q in ('mt dau ngay', 'muc tieu dau ngay', 'dau ngay', 'bo sang', 'bo bao cao sang'):
        return BO, 'qua'
    if q in ('tracking giua ngay', 'giua ngay', 'tracking', 'bo trua', 'bo chieu', 'bo hom nay', 'bo bao cao', 'bo bao cao trua', 'bo bao cao chieu'):
        return BO, 'nay'
    if q in ('ds hoi vien', 'danh sach hoi vien', 'ds hv', 'danh sach hv', 'hv tuyen', 'hoi vien tuyen', 'hoi vien hom nay', 'hv hom nay'):
        return ['HV'], 'nay'
    if q in ('plan hv', 'plan hoi vien', 'plan hv so', 'plan hv sell out', 'plan sell out', 'plan'):
        return ['PLAN'], 'nay'
    if q in ('thn', 'thn ke hoach chot', 'thn kh chot', 'ke hoach chot', 'kh chot', 'thn plan', 'thn chot', 'thuc hien ngay ke hoach chot', 'thn ke hoach chot sell out', 'ke hoach chot sell out'):
        return ['THN'], 'nay'  # THN của kế hoạch chốt Sell Out (Tân chốt 30/12/2026)
    if q in ('aso xanh vang', 'aso focus', 'xanh vang', 'tran xanh tran vang', 'aso focus tran xanh tran vang'):
        return ['ASO'], 'nay'
    return None


def mau_ten(text):
    """Tên hiện trong lịch của báo cáo theo mẫu; None nếu không phải mẫu."""
    text, hd = tach_hd(text)
    m = mau_req(text)
    if not m:
        return None
    if m[0] is BO:
        return f'{TEN_BO[m[1]]}{" • ẢNH HD" if hd else ""} ({" + ".join(mau.KINDS[k] for k in BO)})'
    return mau.KINDS[m[0][0]] + (' • ẢNH HD' if hd else '')


def mau_cua(text, got):
    """Hỏi Combo / ASO Focus cả team của hôm nay, hôm qua → ảnh mẫu Tân chốt (có số trong ngày + nhận xét). → (mẫu, 'qua' | 'nay', hỏi cao nhất?) | None."""
    _, rep, day, nv = got
    k = {'COMBO': 'COMBO', 'ASO_FOCUS': 'ASO', 'ASO_FOCUS_2': 'ASO'}.get(rep['code'])
    q = query.norm(text)
    if not k or nv or re.match(r'^(bao cao |bc )?(so )?\d{1,2}(?![\d/])', q):  # gọi bằng số → báo cáo đầy đủ như app
        return None
    today = dt.date.today()
    hoi = ngay.tach(text, today)[1]
    mode = {None: 'nay', today: 'nay', today - dt.timedelta(days=1): 'qua'}.get(hoi)
    if not hoi and day[:7] != f'{today:%Y-%m}':  # 'combo tháng trước' → báo cáo đầy đủ tháng đó
        mode = None
    cao = bool(re.search(r'\b(cao|nhieu|tot|gioi|manh) nhat\b|\bdung dau\b|\btop\b', q))
    return (([k], mode, cao) if mode else None)


def cap_cua(text, data):
    """'cap trần', 'cap trần của Lộc', 'còn nhập thêm Trâm' → (các NV) để gửi bảng Cap trần theo NV; None = câu khác."""
    q = query.norm(tach_hd(text)[0])
    if not re.search(r'\b(cap|con nhap them)\b', q) or re.search(r'\bvuot\b', q):  # 'vượt cap / vượt trần' → để AI trả lời
        return None
    if re.search(r'\b(mail|email|e mail|thu|cong van|cv|outlook)\b', q):  # hỏi MAIL / công văn về cap → để AI tìm mail (01/01/2027)
        return None
    mk = f'Thang{dt.date.today().month:02d}'
    plan = data.plan(mk) if mk in data.months() else next(iter(data.plans.values()))
    q, nvs = query.find_nv(q, plan['nv'])
    # Có 'cap' mà không hỏi riêng 1 SP / 1 mức thùng / 1 mã KH → luôn gửi đúng mẫu Cap trần, không để AI tự làm bảng khác (Tân chốt 26/12/2026)
    if re.search(r'\d|\b(247|tang luc|nam ngu|de nhi|nhat ca|nhi ca|tam thai tu|tuong ot|omachi|kokomi|ca phe|cafe|vinacafe|wake up|wakeup|suon|tom|500ml|750ml|900ml|650ml|tai sao|vi sao|so sanh)\b', re.sub(r'\b(t12|thang 12)\b', ' ', q)):
        return None
    return tuple(nvs)


def hv_cua(text, plan):
    """'hội viên hôm nay của Trâm', 'hội viên tuyến thứ 5 của Long', 'tất cả hội viên của Thơm' → (các NV, thứ) để gửi đúng mẫu DS Hội viên; None = câu khác ('hội viên' trống = báo cáo tổng hợp theo NV)."""
    today = dt.date.today()
    hoi, d = ngay.tach(text, today)
    if d not in (None, today):
        return None
    q, nvs = query.find_nv(query.norm(hoi), plan['nv'])
    if not re.search(r'\b(hoi vien|hv)\b', q):
        return None
    t = re.search(r'\b(?:thu|t) ?([2-7])\b', q)
    du = re.sub(r'\b(hoi vien|hv|danh sach|ds|bao cao|bc|gui|cho|anh|em|xem|coi|cua|ban|tuyen|hom nay|nay|tat ca|toan bo|ca team|nha|nhe|di|a|(?:thu|t) ?[2-7])\b', ' ', q).split()
    ro = nvs or t or d or re.search(r'\b(nay|tuyen|danh sach|ds|tat ca|toan bo)\b', q)
    return None if du or not ro else (nvs, t[1] if t else 'tat_ca' if re.search(r'\b(tat ca|toan bo)\b', q) else '')


def send_mau(z, data, chat, kinds, mode, warn='', cao=False, hv=(), cap=()):
    """mode 'qua': số đến hết hôm qua (bộ sáng); 'nay': số trong ngày. DS Hội viên luôn theo tuyến hôm nay."""
    today = dt.date.today()
    want = today - dt.timedelta(days=1) if mode == 'qua' else today
    mk = f'Thang{want.month:02d}'
    if mk not in data.months():
        return z.text(chat, f'Dạ Anh ơi, em chưa có data tháng {want.month} ạ.')
    plan = data.plan(mk)
    day = want.isoformat()
    if day not in plan['dates'] or day > plan['data_max_date']:  # data chưa tới ngày cần → lấy ngày gần nhất và nói rõ trên ảnh
        old = [d for d in plan['dates'] if d <= min(day, plan['data_max_date'])]
        if not old:
            return z.text(chat, f'Dạ tháng {want.month} chưa có số Anh ạ.')
        day = old[-1]
        warn = warn or f'Data chưa có đơn ngày {want:%d/%m} → số đang tính đến {day[8:]}/{day[5:7]}'
    if data.stale:
        warn = 'Mất mạng, chưa lấy được data mới'
    c, ok = mau.Ctx(data, plan, day, today, warn), True
    c.cao = cao
    for k in kinds:
        z.typing(chat)
        c.nx = ''
        tmp = tempfile.mkdtemp(prefix='kpibot')
        try:
            pages = render.shoot(mau.MAKE[k](c, *hv) if k == 'HV' else mau.MAKE[k](c, cap) if k == 'CAP' else mau.MAKE[k](c), tmp)
            for i, p in enumerate(pages):
                cu = (c.trang[i] if k in ('PLAN', 'THN') else f'{mau.KINDS[k]} • {c.trang[i]}' if k == 'CAP' else  # mỗi ảnh 1 NV: ghi tên NV thay số trang (Tân chốt 25/12/2026)
                       f'{mau.KINDS[k]} • {("chưa đạt " if len(hv) > 2 and hv[2] else "tuyến ") + format(today, "%d/%m") if k == "HV" else "ngày " + format(c.d, "%d/%m")}' + (f' • {i + 1}/{len(pages)}' if len(pages) > 1 else ''))
                if i == 0 and c.nx:
                    cu += '\n\n' + c.nx
                if not z.photo(chat, p, cu) and not z.photo(chat, p, cu):
                    ok = False
                    z.text(chat, f'Dạ em xin lỗi Anh, ảnh {mau.KINDS[k]} gửi bị lỗi ạ.')
                    break
            if k == 'PLAN' and getattr(c, 'tin_cuoi', ''):
                z.text(chat, c.tin_cuoi)  # sau ảnh Plan từng NV: 5 NV chốt Đạt HV trong ngày thấp nhất (Tân chốt 29/12/2026)
        except mau.KhongCoSo as e:
            z.text(chat, f'{mau.KINDS[k]}: {e}')
        except Exception:  # noqa: BLE001  1 báo cáo lỗi không làm hỏng các báo cáo còn lại
            ok = False
            log('mẫu lỗi', k, traceback.format_exc()[-1200:])
            z.text(chat, f'Dạ em xin lỗi Anh, phần {mau.KINDS[k]} em tính bị lỗi. Em ghi lại trong máy để sửa rồi ạ.')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return ok


def cam_on(text):
    """'Thanks em nha' → True; 'cảm ơn, cho anh xem doanh số' → False."""
    q, n = re.subn(r'\b(thanks?( you)?|thank u|thanh?kiu|tks|thks|thx|ty|(cam|cảm|cám) on( nhieu)?|camon)\b', ' ', query.norm(text))
    return bool(n) and not set(q.split()) - set('em bot a anh nha nhe nhen nhieu nhiu ok oke okie roi da bro ban may nghen very much so you u lam qua tot gioi hay'.split())


def answer(z, data, chat, text, sua=False):
    if cam_on(text):
        return z.text(chat, 'Dạ Anh!')
    data.refresh()
    if sched_cmd(z, data, chat, text):
        return
    text, hd = tach_hd(text)
    text = nghe.chuan(text)
    z = HD(z) if hd else z
    m = mau_req(text)
    if m:
        send_mau(z, data, chat, *m)
        return
    z.typing(chat)
    try:
        mk = f'Thang{dt.date.today().month:02d}'
        if mk in data.months():
            if not nghe.la_kh(text):
                text = nghe.sua_ten(text, data.plan(mk)['nv'])
            hoi, d = ngay.tach(text, dt.date.today())
            cau = query.nhieu_bao_cao(query.norm(hoi), [r for r in data.plan(mk)['reports'] if r['group'] in ('kpi', 'sup')])
            for c in cau:
                answer(z, data, chat, c + (f' {d:%d/%m/%Y}' if d else ''))
            if cau:
                return
        m = hv_cua(text, next(iter(data.plans.values())) if mk not in data.months() else data.plan(mk))
        if m:
            send_mau(z, data, chat, ['HV'], 'nay', hv=m)
            return
        hoi, d = ngay.tach(text, dt.date.today())  # 'nay doanh số Long' → đúng ngày hôm nay
        got = resolve(data, f'{hoi} {d:%d/%m/%Y}' if d and 'so sánh' not in hoi else text)
        if got and got[1]['code'] == 'SUMMARY' and chi_ten_nv(text, got[0]):
            return tra_loi_tu_do(z, data, chat, text, sua)
    except Ask as e:
        if re.search('chưa có số|chưa có data|Ngày không hợp lệ', str(e)) and not ('không hợp lệ' in str(e) and nghe.la_kh(text)) and not re.search(r'\b\d{6,}\b', text) and not chi_ten_nv(text, next(iter(data.plans.values()))):
            return z.text(chat, str(e))
        return tra_loi_tu_do(z, data, chat, text, sua)  # không phải tên báo cáo → hỏi tự do như ô 🔍 trên app
    if not got:
        return z.text(chat, menu(next(iter(data.plans.values()))))
    z.typing(chat)
    m = mau_cua(text, got)
    if m:
        return send_mau(z, data, chat, m[0], m[1], cao=m[2])
    send_report(z, data, chat, *got)


def sched_la_lenh(text):
    return bool(re.match(r'(hen|lich|xem lich|xoa lich|thu lich|dat lich|cai lich|bat|tat)\b', query.norm(text)))


NHO = {}  # chat → {'q': câu hỏi trước, 'hieu': em đã hiểu là gì, 'luc': giờ, 'sai': Anh vừa chê sai}


def lenh_hen_moi(data, text):
    """'hẹn 8h sáng mai nhắc Anh gọi khách X': không đúng cú pháp lệnh hẹn cũ → để bộ não AI cài."""
    q = query.norm(text)
    if re.fullmatch(r'(xem )?lich( gui)?|(xoa|thu) lich( \d+| het| tat ca)?|(bat|tat)( anh)? hd|hen|dat lich|cai lich', q):
        return False
    m = re.match(r'(hen|dat lich|cai lich) ', q)
    if not m:
        return True
    try:
        for it in schedule.parse(text.split(None, 1 if q.startswith('hen') else 2)[-1])[2]:
            if not mau_ten(it) and not resolve(data, tach_hd(it)[0]):
                return True
    except (ValueError, Ask):
        return True
    return False


TEP_DIR = os.path.join(HOME, 'tep')


def tai_tep(msg):
    """Ảnh / file Anh gửi → [{'p', 'ten', 'loai'}]. Chỉ tải link https của Zalo đưa, tối đa 20MB; giữ 1 ngày rồi xoá."""
    url, ten, loai = (msg['photo_url'], 'ảnh.jpg', 'anh') if msg.get('photo_url') else (msg.get('file_url'), msg.get('file_name') or 'file', 'file')
    if not url:
        return []
    os.makedirs(TEP_DIR, mode=0o700, exist_ok=True)
    for f in os.listdir(TEP_DIR):
        f = os.path.join(TEP_DIR, f)
        if time.time() - os.path.getmtime(f) > 86400:
            os.remove(f)
    duoi = re.sub(r'[^a-z0-9.]', '', os.path.splitext(ten)[1].lower())
    if loai == 'file' and duoi in ('.png', '.jpg', '.jpeg', '.webp'):
        loai = 'anh'
    if not url.startswith('https://') or loai == 'file' and duoi not in ('.xlsx', '.xls', '.xlsb', '.csv', '.pdf', '.txt', '.docx', '.pptx'):
        raise ValueError('loại file')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60, context=CTX) as r:
        b = r.read(20_000_001) if r.url.startswith('https://') else b''
    if not b or len(b) > 20_000_000:
        raise ValueError('quá lớn')
    p = os.path.join(TEP_DIR, uuid.uuid4().hex + (duoi or '.jpg'))
    with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
        f.write(b)
    return [{'p': p, 'ten': re.sub(r'\s+', ' ', ten)[:80], 'loai': loai}]


BAT_DAU = time.time()


def _che(s):
    """Che mọi thứ giống token/khoá trước khi gửi log qua Zalo."""
    s = re.sub(r'github_pat_[A-Za-z0-9_]+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}', '***', s)
    return re.sub(r'(?i)(token|secret|password|key)(\S*\s*[=:]\s*)\S+', r'\1\2***', s)


def _duoi(f, n):
    try:
        with open(os.path.join(HOME, f), 'rb') as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 200000))
            return fh.read().decode('utf-8', 'replace').splitlines()[-n:]
    except OSError:
        return []


def lenh_quan_tri(z, data, chat, text):
    """Chỉ trong chat riêng (Tân): 'phiên bản bot' / 'nhật ký bot' để kiểm tra bot sau khi sửa code từ xa, không cần cắm dây (Tân chốt 28/12/2026)."""
    q = query.norm(text)
    if chat.startswith('zgr-') or q not in ('phien ban bot', 'version bot', 'nhat ky bot', 'log bot', 'bot log', 'loi bot'):
        return False
    if q.startswith(('phien', 'version')):
        ma, luc, ten = data.git('log', '-1', '--format=%h%x09%ct%x09%s', '--', 'native/zalobot', 'native/pipeline').split('\t', 2)
        moi = data.git('log', '-1', '--format=%h %ct', 'HEAD').split()
        f = lambda t: dt.datetime.fromtimestamp(int(t)).strftime('%H:%M %d/%m/%Y')  # noqa: E731
        z.text(chat, f'🤖 Bot đang chạy code {ma} (sửa lúc {f(luc)})\n• {ten[:200]}\n'
                     f'• Bot khởi động lúc {dt.datetime.fromtimestamp(BAT_DAU):%H:%M %d/%m/%Y}\n'
                     f'• Repo trên máy: {moi[0]} ({f(moi[1])}), kiểm GitHub lần cuối {dt.datetime.fromtimestamp(data.checked or BAT_DAU):%H:%M}'
                     + ('\n• ⚠️ Lần lấy data/code gần nhất bị lỗi mạng' if data.stale else ''))
        return True
    log_ = [x for x in _duoi('bot.log', 400) if re.match(r'\d{4}-\d\d-\d\d ', x)][-25:]
    loi_ = _duoi('err.log', 30)
    z.text(chat, _che('📒 Nhật ký bot (25 dòng gần nhất):\n' + '\n'.join(x[5:] for x in log_))[:3800])
    if any(x.strip() for x in loi_):
        z.text(chat, _che('⚠️ err.log (30 dòng cuối):\n' + '\n'.join(loi_))[:3800])
    return True


NHOM_CHINH = os.path.join(HOME, 'nhom_chinh.json')  # mã nhóm chính nằm trên máy bot, không để trong repo
GUI_CU = {}  # chat riêng → mẫu vừa xem, để 'gửi nhóm' gửi lại đúng mẫu đó


def gui_nhom(z, data, chat, text):
    """Tân chốt 30/12/2026: ngưng lịch tự gửi; Tân nhắn riêng cho bot, thêm 'gửi nhóm' thì bot gửi báo cáo theo mẫu vào nhóm chính.
    'THN' (không có 'gửi nhóm') → bot gửi trong chat đang hỏi để xem trước. 'gửi nhóm' đứng một mình → gửi mẫu vừa xem vào nhóm."""
    q = query.norm(text)
    vao = re.search(r'\b(gui|day|dua|chuyen)?\s*(vao|vo|len|trong|cho)?\s*(nhom|group|gr)\b( chinh)?', q) if not chat.startswith('zgr-') else None
    con = re.sub(r'\b(gui|day|dua|chuyen)?\s*(vao|vo|len|trong|cho)?\s*(nhom|group|gr)\b( chinh)?|\b(nha|nhe|di|em|a|giup|dum|anh|bot)\b', ' ', q).strip() if vao else q
    m = mau_req(con) if con else GUI_CU.get(chat)
    if not m or (not vao and m[0] != ['THN']):
        return False
    if not vao:
        GUI_CU[chat] = m
        send_mau(z, data, chat, *m)
        if not chat.startswith('zgr-'):
            z.text(chat, 'Anh muốn gửi bản này vào nhóm thì nhắn "gửi nhóm" nha.')
        return True
    nhom = _load(NHOM_CHINH, '') or next(iter(_load(GROUPS, [])), '')
    if not nhom:
        z.text(chat, 'Dạ em chưa biết nhóm chính là nhóm nào ạ.')
        return True
    ten = mau_ten(con) if con else ' + '.join(mau.KINDS[k] for k in m[0])
    z.text(chat, f'Dạ em đang gửi {ten} vào nhóm ạ.')
    data.refresh()
    ok = send_mau(z, data, nhom, *m)
    log('gửi nhóm theo lệnh', ten, 'ok' if ok else 'lỗi')
    z.text(chat, f'✅ Đã gửi {ten} vào nhóm.' if ok else f'⚠️ Gửi {ten} vào nhóm bị lỗi, Anh nhắn "nhật ký bot" để em xem nha.')
    return True


def tra_loi(z, data, chat, text, tep=()):
    """Trả lời tin Anh hỏi trực tiếp: như người nói chuyện, nhớ câu trước, xin lỗi khi gửi sai."""
    now, cu, ai_hong = time.time(), NHO.get(chat) or {}, False
    if not tep and lenh_quan_tri(z, data, chat, text):
        return
    if not tep and mail.lenh(z, chat, text):  # mail Outlook → tóm tắt → duyệt → nhóm Công Văn (Tân chốt 01/01/2027)
        return
    if not tep and gui_nhom(z, data, chat, text):
        return
    m = None if tep else cap_cua(text, data)
    if m is not None:  # bảng Cap trần theo NV: gửi thẳng mẫu chuẩn, khỏi qua AI
        return send_mau(HD(z) if tach_hd(text)[1] else z, data, chat, ['CAP'], 'qua', cap=m)
    if ai.san_sang(HOME) and (tep or not sched_la_lenh(text) or lenh_hen_moi(data, text)) and query.norm(text) not in ('menu', 'help', 'start', '/start', 'danh sach'):  # Tân chốt 15/12/2026: mọi câu hỏi đều do Claude trả lời, trừ lệnh lịch và menu
        try:
            hoi, hd = tach_hd(text)
            if ai.tra_loi(sys.modules[__name__], HD(z) if hd else z, data, chat, hoi, tep):
                return
            ai_hong = True
        except Exception:  # noqa: BLE001  AI trục trặc → trả lời theo cách cũ
            ai_hong = True
            log('ai: lỗi\n' + traceback.format_exc()[-1200:])
    if tep:
        return z.text(chat, 'Dạ em xin lỗi Anh, em đang bị nghẽn nên chưa đọc được ảnh / file này. Chút nữa Anh gửi lại giúp em nha.')
    if now - cu.get('luc', 0) > 1800:
        cu = {}
    if cam_on(text):
        return z.text(chat, loi.cam_on())
    q = query.norm(text)
    if q not in ('menu', 'help', 'start', '/start', 'danh sach') and (dap := loi.tro_chuyen(q)):
        return z.text(chat, dap)
    sai, chao = loi.phan_nan(text), ''
    if sai is not None:
        if not sai:
            NHO[chat] = {**cu, 'luc': now, 'sai': True}
            return z.text(chat, loi.xin_loi_hoi(cu.get('q'), cu.get('hieu')))
        chao, text = loi.chon(loi.XIN_LOI) + '\n\n', sai
    text = nghe.chuan(text) if not sched_la_lenh(text) else text
    if cu.get('sai'):
        text = loi.gon(text) or text
    if cu.get('q'):
        try:
            plan = data.plan(f'Thang{dt.date.today().month:02d}')
            sau_sai = bool(cu.get('sai') or chao)
            text = loi.noi_tiep(cu['q'], text, plan['nv'], data.tim().ten_sp(plan), sau_sai) or (loi.giu_ngay(cu['q'], text) if sau_sai else text)
        except Exception as e:  # noqa: BLE001  không nối được thì hiểu như câu mới
            log('nối câu', type(e).__name__, str(e)[:150])
    em = loi.Em(z, chao)
    em.ai_hong = ai_hong
    with ai.KHOA:  # lượt tra AI bị quá giờ còn chạy dở thì chờ nó xong
        answer(em, data, chat, text)
    if em.kq != 'chua':
        NHO[chat] = {'q': text, 'hieu': em.hieu, 'luc': now}


# ---------- lịch tự gửi ----------
HELP_SCHED = ('⏰ CÀI GIỜ TỰ GỬI\nNhắn: hẹn <giờ> <thứ> <báo cáo, cách nhau bằng dấu phẩy>\n\nVí dụ:\n• hẹn 8:00 1, 18\n'
              '• hẹn 8:00 18:45 t2-t7 1, 13\n• hẹn 20h cn thưởng, doanh số Long\n\nKhông ghi thứ = gửi mỗi ngày.\n'
              'Xem: lịch\nXoá 1 lịch: xoá lịch 2\nXoá hết: xoá lịch hết\nGửi thử ngay: thử lịch 2')


def _line(s):
    lan = f"{s['ngay'][8:]}/{s['ngay'][5:7]} (1 lần)" if s.get('ngay') else schedule.days_text(s['days'])
    return f"#{s['id']} • {s['time']} • {lan}\n   " + ', '.join(mau_ten(it) or n for it, n in zip(s['items'], s.get('names') or s['items']))


def sched_cmd(z, data, chat, text):
    """Xử lý lệnh lịch; trả False nếu không phải lệnh lịch."""
    q = query.norm(text)
    sch = _load(SCHED, [])
    mine = [s for s in sch if s['chat'] == chat]
    w = q.split()
    if q in ('lich', 'xem lich', 'lich gui'):
        z.text(chat, '⏰ LỊCH TỰ GỬI\n' + '\n'.join(map(_line, mine)) + '\n\nXoá: xoá lịch <số>' if mine
               else 'Chưa cài lịch nào.\n\n' + HELP_SCHED)
    elif q in ('bat hd', 'bat anh hd', 'tat hd', 'tat anh hd'):
        if not mine:
            z.text(chat, 'Ở đây chưa cài lịch tự gửi nào nên không có gì để đổi.')
            return True
        for s in mine:
            s['items'] = [tach_hd(it)[0] + (' HD' if w[0] == 'bat' else '') for it in s['items']]
        _save(SCHED, sch)
        z.text(chat, ('✅ Từ giờ lịch tự gửi ở đây gửi ảnh HD (file gốc, bấm vào để mở). Đổi lại: tắt HD' if w[0] == 'bat'
                      else '✅ Lịch tự gửi ở đây quay lại gửi ảnh thường.'))
    elif w[:2] == ['xoa', 'lich'] or w[:2] == ['thu', 'lich']:
        pick = mine if w[2:] in (['het'], ['tat', 'ca']) else [s for s in mine if w[2:] == [str(s['id'])]]
        if not pick:
            z.text(chat, 'Không có lịch số đó. Nhắn "lịch" để xem số.')
        elif w[0] == 'xoa':
            _save(SCHED, [s for s in sch if s not in pick])
            z.text(chat, 'Đã xoá:\n' + '\n'.join(map(_line, pick)))
        else:
            for s in pick:
                run_sched(z, data, s)
    elif w[:1] == ['hen'] or w[:2] == ['dat', 'lich'] or w[:2] == ['cai', 'lich']:
        body = text.split(None, 1 if w[0] == 'hen' else 2)[1 if w[0] == 'hen' else 2:]
        if not body:
            z.text(chat, HELP_SCHED)
            return True
        try:
            times, days, items = schedule.parse(body[0])
            if len(mine) + len(times) > schedule.MAX:
                raise ValueError(f'Tối đa {schedule.MAX} lịch thôi Anh ạ.')
            names = []
            for it in items:  # kiểm ngay lúc cài, khỏi tới giờ mới báo không hiểu
                if mau_ten(it):
                    names.append(mau_ten(it))
                    continue
                got = resolve(data, tach_hd(it)[0])
                if not got:
                    raise ValueError(f'"{it}" không phải báo cáo.')
                names.append(got[1]['name'] + (f' ({got[3]})' if got[3] else '') + (' • ẢNH HD' if tach_hd(it)[1] else ''))
        except (ValueError, Ask) as e:
            z.text(chat, f'Chưa cài được: {e}\n\n' + HELP_SCHED)
            return True
        new = schedule.add(sch, chat, times, days, items, dt.datetime.now())
        for s in new:
            s['names'] = names
        _save(SCHED, sch)
        z.text(chat, 'Dạ em cài xong rồi ✅ Tới giờ em tự gửi Anh:\n' + '\n'.join(map(_line, new)))
    else:
        return False
    return True


def tre_sync(data, s, now):
    """→ (giờ lượt đồng bộ ngay trước giờ gửi, giờ data đang có) nếu data lượt đó chưa về, ngược lại None."""
    at = dt.datetime.combine(now.date(), dt.time.fromisoformat(s['time']))
    slot = max((x for x in (dt.datetime.combine(now.date(), dt.time(h, m)) for h, m in SYNC[now.weekday() == 6]) if x <= at), default=None)
    co = data.synced()
    return (slot, co) if slot and co < slot else None


def cho_sync(data, s, now):
    """Giờ gửi ngay sau 1 lượt đồng bộ mà data chưa về → chờ thêm (tối đa CHO phút). → True nếu cần chờ."""
    at = dt.datetime.combine(now.date(), dt.time.fromisoformat(s['time']))
    slots = [dt.datetime.combine(now.date(), dt.time(h, m)) for h, m in SYNC[now.weekday() == 6]]
    slot = max((x for x in slots if x <= at), default=None)
    if not slot or now - at > dt.timedelta(minutes=CHO):
        return False
    data.refresh(force=True)
    return data.synced() < slot


CHO_AI = []  # việc hẹn giờ của bộ não AI: làm sau khi nhả khoá (AI tra số ở luồng khác)


def lam_viec_hen(z, data):
    while CHO_AI:
        chat, viec, gio = CHO_AI.pop(0)
        ok = False
        try:
            ok = ai.san_sang(HOME) and ai.tra_loi(sys.modules[__name__], z, data, chat, viec, lich=True)
        except Exception:  # noqa: BLE001
            log('việc hẹn lỗi\n' + traceback.format_exc()[-1200:])
        if not ok:
            z.text(chat, f'Dạ em xin lỗi Anh, việc hẹn {gio} "{viec[:150]}" em chưa làm được. Anh nhắn lại câu này giúp em nha.')
        log('việc hẹn', gio, 'xong' if ok else 'chưa được')


HV_LICH = ((), 'tat_ca', True)  # lịch tự gửi: DS Hội viên = toàn bộ HV CHƯA ĐẠT, mọi tuyến (Tân chốt 25/12/2026)


def run_sched(z, data, s):
    data.refresh(force=True)
    tre = tre_sync(data, s, dt.datetime.now())
    if tre and any(mau_req(tach_hd(it)[0]) for it in s['items'] if not it.startswith(schedule.AI)):
        log('gửi bằng data cũ', f'{tre[1]:%H:%M %d/%m}', 'vì chưa có data', f'{tre[0]:%H:%M}')
        z.text(s['chat'], f'⚠️ Onetech đang trục trặc, data {tre[0]:%H:%M} chưa về. Báo cáo {s["time"]} dưới đây tính theo data lúc {tre[1]:%H:%M} ngày {tre[1]:%d/%m}.')
    thuong = z
    for it in s['items']:
        if it.startswith(schedule.AI):
            CHO_AI.append((s['chat'], it[len(schedule.AI):], s['time']))
            continue
        it, hd = tach_hd(it)
        z = HD(thuong) if hd else thuong
        m = mau_req(it)
        if m:
            send_mau(z, data, s['chat'], *m, hv=HV_LICH)
            continue
        for n in (1, 2):
            try:
                send_report(z, data, s['chat'], *resolve(data, it))
                break
            except Exception as e:  # noqa: BLE001
                log('lịch lỗi', it, traceback.format_exc()[-800:])
                if n == 2 or isinstance(e, Ask):
                    z.text(s['chat'], f'⏰ {s["time"]}: chưa gửi được "{it}". ' + (str(e) if isinstance(e, Ask) else 'Tính báo cáo bị lỗi.'))
                    break
                time.sleep(20)


def san_sang(data):
    """Có data mới → chuẩn bị sẵn data tìm kiếm, để câu hỏi tự do đầu tiên khỏi chờ."""
    try:
        mk = f'Thang{dt.date.today().month:02d}'
        plan = data.plan(mk if mk in data.months() else data.months()[-1])
        if (plan['data_max_date'] or '') > plan['default_date']:  # đã có đơn hôm nay → bộ não AI dùng số mới nhất
            data.tim().prepare(plan, plan['data_max_date'])
        data.tim().prepare(plan, plan['default_date'])
    except Exception as e:  # noqa: BLE001
        log('tim: chưa tính sẵn được', type(e).__name__, str(e)[:150])


def run_due(z, data):
    sch = _load(SCHED, [])
    go, missed = schedule.due(sch, dt.datetime.now())
    if not go and not missed:
        return
    now = dt.datetime.now()
    for s in [x for x in go if cho_sync(data, x, now)]:
        s['last'] = ''
        go.remove(s)
    if data.restart:  # vừa tải code mới → khởi động lại rồi mới gửi (chưa ghi là đã gửi)
        return
    if not go and not missed:
        time.sleep(20)  # còn chờ data đồng bộ về, vòng sau kiểm lại
        return
    sch = [s for s in sch if not (s.get('ngay') and (s.get('last') or s['ngay'] < now.date().isoformat()))]  # việc hẹn 1 lần: xong thì bỏ
    _save(SCHED, sch)  # đánh dấu trước khi gửi → bot có chết giữa chừng cũng không gửi lặp
    allowed = _load(ALLOWED, []) + _load(GROUPS, [])
    for s in missed:
        log('lỡ lịch', s['id'], s['time'])
    gom = {}  # cùng giờ + cùng báo cáo → gửi chung 1 lượt
    for s in go:
        if s['chat'] in allowed:
            gom.setdefault((s['time'], tuple(s['items'])), []).append(s)
    for (gio, _), ds in gom.items():
        t = time.time()
        run_sched(NhieuNoi(z, list(dict.fromkeys(s['chat'] for s in ds))), data, ds[0])
        log(f"đã gửi lịch {[s['id'] for s in ds]} {gio} tới {len(ds)} nơi, {time.time() - t:.1f}s")
    if gom:
        san_sang(data)


# ---------- quyền ----------
def try_pair(uid, text):
    """Mã ghép 1 lần (pair.json: code, exp, tries) → thêm người dùng. Sai 5 lần hoặc hết hạn → huỷ mã."""
    p = _load(PAIR, None)
    if not p:
        return False
    if time.time() > p['exp'] or p['tries'] >= 5:
        os.remove(PAIR)
        return False
    if text.strip() == p['code']:
        allowed = _load(ALLOWED, [])
        _save(ALLOWED, allowed + [uid])
        os.remove(PAIR)
        return True
    p['tries'] += 1
    _save(PAIR, p)
    return False


def group_cmd(z, uid, gid, text):
    """Bật / tắt nhóm (người dùng đã ghép mới gọi được). → True nếu đã xử lý xong tin này."""
    q, groups, sch = query.norm(text), _load(GROUPS, []), _load(SCHED, [])
    if re.search(r'\b(active|activate|kich hoat|bat|mo)\b.*\b(nhom|group|gr)\b', q) and len(q.split()) <= 10 and q not in ('bat nhom', 'bat group', 'mo nhom'):
        # "Hi em, active nhóm này nhé!" (Tân chốt 01/01/2027): bật nhóm; chưa có nhóm Công Văn thì nhận nhóm này làm nhóm Công Văn
        if gid not in groups:
            _save(GROUPS, groups + [gid])
        cv = not mail.cfg().get('nhom') or mail.cfg().get('nhom') == gid
        if cv:
            mail._sua(nhom=gid)
        log('active nhóm' + (' (nhóm Công Văn)' if cv else ''))
        z.text(gid, 'Dạ em đã active nhóm này rồi ạ ✅ Anh tag em rồi hỏi là em trả lời, cả nhóm cùng thấy.'
               + ('\n📄 Đây là nhóm Công Văn: em chỉ gửi công văn vào đây khi Anh Tân duyệt.' if cv else '')
               + '\nEm không tự gửi báo cáo theo giờ vào nhóm này.')
        return True
    if q in ('bat nhom', 'bat group', 'mo nhom'):
        if gid not in groups:
            _save(GROUPS, groups + [gid])
        mine = [s for s in sch if s['chat'] == gid]  # bật nhóm KHÔNG tự cài lịch (Tân 19/12): chỉ trả lời khi được tag
        z.text(gid, '✅ Đã bật nhóm này. Tag bot hỏi là em trả lời, cả nhóm cùng thấy.\n\n⏰ Lịch tự gửi vào nhóm:\n'
               + ('\n'.join(map(_line, mine)) or 'Không có. Muốn em tự gửi theo giờ thì tag bot nhắn: hẹn <giờ> <báo cáo>')
               + '\n\nTắt: tag bot rồi nhắn "tắt nhóm".')
        log('bật nhóm')
        return True
    if q in ('tat nhom', 'tat group'):
        _save(GROUPS, [g for g in groups if g != gid])
        _save(SCHED, [s for s in sch if s['chat'] != gid])
        z.text(gid, 'Đã tắt nhóm này, bot không gửi báo cáo vào đây nữa.')
        log('tắt nhóm')
        return True
    if mail.la_lenh_nhom(q):
        mail.dat_nhom(z, gid)
        return True
    if gid not in groups:
        if gid == mail.cfg().get('nhom'):
            return True  # nhóm Công Văn: chỉ nhận công văn Anh duyệt, không trả lời KPI
        z.text(gid, 'Nhóm này chưa bật. Tag bot rồi nhắn "bật nhóm" để nhận báo cáo.')
        return True
    return False


def on_message(z, data, msg):
    chat, frm = msg.get('chat') or {}, msg.get('from') or {}
    uid, text = frm.get('id'), (msg.get('text') or msg.get('caption') or '').strip()
    if frm.get('is_bot') or not uid:
        return
    if chat.get('chat_type') == 'GROUP':
        if uid not in _load(ALLOWED, []) or time.time() - (msg.get('date') or 0) / 1000 > 3600:
            return  # thành viên khác: im lặng, không lộ số
        text = re.sub(r'@?\s*' + re.escape(z.name), ' ', text, flags=re.I).strip() if z.name else text
        if group_cmd(z, uid, chat['id'], text):
            return
    elif chat.get('chat_type') != 'PRIVATE':
        return
    if time.time() - (msg.get('date') or 0) / 1000 > 3600:  # Mac ngủ lâu → bỏ tin cũ
        return
    if uid not in _load(ALLOWED, []):
        if try_pair(uid, text):
            log('đã ghép 1 người dùng')
            z.text(chat['id'], 'Dạ ghép xong rồi ạ ✅ Từ giờ em chỉ trả số cho Anh. Anh nhắn "menu" để xem danh sách báo cáo nha.')
        else:
            z.text(chat['id'], 'Bot này dùng riêng, bạn chưa được cấp quyền.')
        return
    t = time.time()
    try:
        tep = []
        if msg.get('photo_url') or msg.get('file_url'):
            z.typing(chat['id'])
            try:
                tep = tai_tep(msg)
            except Exception as e:  # noqa: BLE001
                log('tải file lỗi', type(e).__name__, str(e)[:80] if isinstance(e, ValueError) else '')
                return z.text(chat['id'], 'Dạ em chưa mở được file này. Em đọc được ảnh, Excel, CSV, PDF, Word, tối đa 20MB, Anh gửi lại giúp em nha.')
        if not text and not tep:
            z.text(chat['id'], 'Dạ em nghe đây Anh! Em đọc được tin chữ, ảnh và file (Excel, PDF), chưa nghe được tin thoại. Anh cần xem số nào nhắn em nha.')
        else:
            tra_loi(z, data, chat['id'], text or '(Anh chỉ gửi ảnh / file, chưa nhắn gì thêm)', tep)
        log(f'trả lời xong {time.time() - t:.1f}s')
    except Exception:  # noqa: BLE001
        log('lỗi trả lời\n' + traceback.format_exc()[-1500:])
        z.text(chat['id'], 'Dạ em xin lỗi Anh, báo cáo này em tính bị lỗi. Em ghi lại để sửa rồi, Anh xem tạm báo cáo khác giúp em nha.')


def main():
    z, data, seen = Zalo(), Data(), []
    log('bot chạy')
    mail.bat_dau(z, log)
    while True:
        try:
            with ai.KHOA:
                run_due(z, data)
            lam_viec_hen(z, data)
            if data.restart:
                log('code mới → khởi động lại')
                return
        except Exception:  # noqa: BLE001
            log('lỗi lịch\n' + traceback.format_exc()[-1500:])
        sec = schedule.wait(_load(SCHED, []), dt.datetime.now())
        try:
            r = z.call('getUpdates', {'timeout': str(sec)}, timeout=sec + 15)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, TimeoutError):
                log('getUpdates', type(e).__name__)
                time.sleep(5)
            continue
        if not r.get('ok'):
            if r.get('error_code') == 408 and sec >= 30 and time.time() - data.checked > 600:  # rảnh, chưa tới giờ gửi → lấy data mới
                with ai.KHOA:
                    data.refresh()
                if not data.restart and not getattr(data, 'dang_tinh', False):  # tính sẵn data tìm kiếm ở luồng riêng: vẫn nhận tin Anh nhắn trong lúc tính (01/01/2027 bot im ~5 phút sau khởi động)
                    data.dang_tinh = True

                    def _tinh():
                        try:
                            with ai.KHOA:
                                san_sang(data)
                        finally:
                            data.dang_tinh = False
                    threading.Thread(target=_tinh, daemon=True).start()
            if r.get('error_code') != 408:  # 408: hết 30s không có tin
                log('getUpdates', r.get('error_code'), str(r.get('description'))[:150])
                time.sleep(10)
            continue
        ups = r.get('result') or []
        for u in ups if isinstance(ups, list) else [ups]:
            m = u.get('message') or {}
            if not m or m.get('message_id') in seen:
                log('bỏ update', u.get('event_name') if isinstance(u, dict) else type(u).__name__, 'trùng' if m else 'không có message')
                continue
            log('nhận tin', (m.get('chat') or {}).get('chat_type'), f"{len(m.get('text') or '')} ký tự", f"trễ {time.time() - (m.get('date') or 0) / 1000:.0f}s")
            seen = (seen + [m.get('message_id')])[-200:]
            try:
                on_message(z, data, m)
                lam_viec_hen(z, data)
            except Exception:  # noqa: BLE001
                log('lỗi\n' + traceback.format_exc()[-1500:])


if __name__ == '__main__':
    main()
