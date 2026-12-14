"""Zalo Bot KPI (bot.zaloplatforms.com) — chạy nền trên Mac bằng LaunchAgent com.tantan.kpi-zalobot (install.sh).

Nhắn tên báo cáo / tên nhân viên / ngày → bot trả ảnh báo cáo, tính bằng App.py + data mới nhất trên GitHub
(cùng bộ tính local_engine.py với app Mac) → số giống app.
An toàn: chỉ trả lời chat riêng của người đã ghép bằng mã 1 lần (allowed.json); nhóm chat và người lạ không nhận số liệu.
Mã bot: ~/.kpi_zalo_bot_token — không ghi vào log, không đưa vào tham số lệnh."""
import contextlib
import datetime as dt
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOME = os.environ.get('KPI_BOT_HOME') or os.path.expanduser('~/.kpi_work/zalobot')
TOKEN_FILE = os.path.expanduser('~/.kpi_zalo_bot_token')
ALLOWED, PAIR = os.path.join(HOME, 'allowed.json'), os.path.join(HOME, 'pair.json')
CTX = ssl.create_default_context(cafile='/etc/ssl/cert.pem')
FETCH_EVERY = 180  # giây
sys.path[:0] = [HERE, os.path.join(REPO, 'native', 'pipeline')]

import query  # noqa: E402
import render  # noqa: E402


def log(*a):
    print(dt.datetime.now().isoformat(' ', 'seconds'), *a, flush=True)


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

    def photo(self, chat, path, caption):
        b = uuid.uuid4().hex
        with open(path, 'rb') as f:
            img = f.read()
        parts = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                         for k, v in (('chat_id', chat), ('caption', caption[:2000])) if v)
        parts += (f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="bao-cao.png"\r\n'
                  'Content-Type: image/png\r\n\r\n').encode() + img + f'\r\n--{b}--\r\n'.encode()
        return self._sent(self.call('sendPhoto', data=parts, ctype=f'multipart/form-data; boundary={b}', timeout=90), 'photo')

    def typing(self, chat):
        with contextlib.suppress(Exception):
            self.call('sendChatAction', {'chat_id': chat, 'action': 'typing'}, timeout=8)


# ---------- dữ liệu ----------
class Data:
    def __init__(self):
        self.checked, self.plans, self.restart, self.stale = 0, {}, False, False
        with contextlib.redirect_stdout(sys.stderr):
            import local_engine
        self.eng = local_engine

    def git(self, *a):
        env = {**os.environ, 'GIT_ASKPASS': os.path.join(HERE, 'askpass.sh'), 'GIT_TERMINAL_PROMPT': '0'}
        r = subprocess.run(['git', '-c', 'credential.helper=', *a], cwd=REPO, env=env, capture_output=True, text=True, timeout=180)
        if r.returncode:
            raise RuntimeError('git ' + a[0] + ' lỗi')
        return r.stdout.strip()

    def refresh(self):
        if time.time() - self.checked < FETCH_EVERY:
            return
        try:
            self.git('fetch', '-q', '--depth', '1', 'origin', 'main')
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

    def _handle(self, msg):
        with contextlib.redirect_stdout(sys.stderr):
            r = self.eng.handle({'id': 1, 'root': REPO, **msg})
        if r.get('error'):
            raise RuntimeError(r['error'])
        return r

    def months(self):
        d = os.path.join(REPO, 'data')
        return sorted(x for x in os.listdir(d) if x.startswith('Thang') and os.path.isdir(os.path.join(d, x)))

    def plan(self, mk):
        if mk not in self.plans:
            self.plans[mk] = self._handle({'op': 'plan', 'month_key': mk})['plan']
        return self.plans[mk]

    def report(self, plan, rep, day, nv):
        r = self._handle({'req': {'month_key': plan['month_key'], 'date': day, 'code': rep['code'], 'name': rep['name'],
                                  'nav': None, 'ddkd': [nv] if nv else [], 'values': {}}})
        if r.get('status') not in ('ok', 'stop'):
            raise RuntimeError(str(r.get('status'))[:200])
        return r['items']


def menu(plan):
    kpi = [r['name'] for r in plan['reports'] if r['group'] == 'kpi']
    sup = [r['name'] for r in plan['reports'] if r['group'] == 'sup']
    return ('📊 BÁO CÁO KPI (nhắn số hoặc tên)\n' + '\n'.join(kpi)
            + ('\n\n🎁 THƯỞNG (nhắn "thưởng …")\n' + '\n'.join(sup) if sup else '')
            + '\n\nVí dụ:\n• 1\n• doanh số Bích Trâm\n• 13 hôm qua\n• hội viên Long 10/12\n• thưởng bia\n• Cao Kỳ (tổng hợp 1 NV)')


def answer(z, data, chat, text):
    q = query.norm(text)
    data.refresh()
    today = dt.date.today()
    mk = f'Thang{today.month:02d}'
    if mk not in data.months():  # đầu tháng chưa có data → tháng gần nhất
        mk = f'Thang{(today.month - 2) % 12 + 1:02d}'
    try:
        q, day = query.parse_date(q, today)
    except ValueError:
        return z.text(chat, 'Ngày không hợp lệ bro. Nhắn dạng 13/12 nhé.')
    if day:
        mk = f'Thang{day.month:02d}'
        if mk not in data.months():
            return z.text(chat, f'Chưa có data tháng {day.month}/{day.year} bro.')
    if not q and not day or q in ('menu', 'help', 'start', '/start', 'hi', 'hello', 'alo', 'chao', 'xin chao', 'danh sach'):
        return z.text(chat, menu(data.plan(mk)))
    z.typing(chat)
    plan = data.plan(mk)
    if day and (plan['year'] != day.year or day.isoformat() not in plan['dates']):
        ds = plan['dates']
        rng = f"{ds[0][8:]}/{ds[0][5:7]} đến {ds[-1][8:]}/{ds[-1][5:7]}" if ds else 'trống'
        return z.text(chat, f"Ngày {day:%d/%m/%Y} chưa có số. Data tháng {plan['month']}/{plan['year']} đang có: {rng}.")
    reps = [r for r in plan['reports'] if r['group'] in ('kpi', 'sup')]
    q, rep = query.find_report(q, reps)
    q, nvs = query.find_nv(q, plan['nv'])
    if len(nvs) > 1:
        return z.text(chat, 'Có mấy người trùng tên, bro nhắn rõ hơn nha:\n' + '\n'.join('• ' + n for n in nvs))
    rest = query.leftover(q)
    if rest or (not rep and not nvs):  # không đoán bừa: chữ lạ có thể là tên NV gõ sai → trả nhầm số cả team
        return z.text(chat, f'Tao chưa hiểu {"chữ “" + " ".join(rest) + "”" if rest else "ý bro"}. Nhắn "menu" để xem cách hỏi nha.')
    rep = rep or next(r for r in reps if r['code'] == 'SUMMARY')
    nv = nvs[0] if nvs else None
    d = day.isoformat() if day else plan['default_date']
    items = data.report(plan, rep, d, nv)
    dd = f'{d[8:]}/{d[5:7]}/{d[:4]}'
    sub = f"Ngày {dd} • {nv or 'Cả team'} • Data lúc {data.when()}" + (' • CHƯA LẤY ĐƯỢC DATA MỚI (mất mạng)' if data.stale else '')
    tmp = tempfile.mkdtemp(prefix='kpibot')
    try:
        pages = render.render(rep['name'], sub, items, tmp)
        for i, p in enumerate(pages):
            cap = f"{rep['name']}\n{sub}" if i == 0 else f'Trang {i + 1}/{len(pages)}'
            if not z.photo(chat, p, cap):
                z.text(chat, 'Ảnh gửi bị lỗi bro, thử lại giúp tao.')
                break
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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


def on_message(z, data, msg):
    chat, frm = msg.get('chat') or {}, msg.get('from') or {}
    uid, text = frm.get('id'), (msg.get('text') or '').strip()
    if chat.get('chat_type') != 'PRIVATE' or frm.get('is_bot') or not uid:
        return
    if time.time() - (msg.get('date') or 0) / 1000 > 3600:  # Mac ngủ lâu → bỏ tin cũ
        return
    if uid not in _load(ALLOWED, []):
        if try_pair(uid, text):
            log('đã ghép 1 người dùng')
            z.text(chat['id'], 'Ghép xong rồi bro ✅ Từ giờ bot chỉ trả số cho bro. Nhắn "menu" để xem danh sách báo cáo.')
        else:
            z.text(chat['id'], 'Bot này dùng riêng, bạn chưa được cấp quyền.')
        return
    t = time.time()
    try:
        if not text:
            z.text(chat['id'], 'Bot chỉ đọc được tin chữ. Nhắn "menu" để xem cách hỏi nha.')
        else:
            answer(z, data, chat['id'], text)
        log(f'trả lời xong {time.time() - t:.1f}s')
    except Exception:  # noqa: BLE001
        log('lỗi trả lời\n' + traceback.format_exc()[-1500:])
        z.text(chat['id'], 'Tính báo cáo này bị lỗi bro. Tao đã ghi lại lỗi trong máy, bro thử báo cáo khác nha.')


def main():
    z, data, seen = Zalo(), Data(), []
    log('bot chạy')
    while True:
        try:
            r = z.call('getUpdates', {'timeout': '30'}, timeout=45)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, TimeoutError):
                log('getUpdates', type(e).__name__)
                time.sleep(5)
            continue
        if not r.get('ok'):
            if r.get('error_code') != 408:  # 408: hết 30s không có tin
                log('getUpdates', r.get('error_code'), str(r.get('description'))[:150])
                time.sleep(10)
            continue
        ups = r.get('result') or []
        for u in ups if isinstance(ups, list) else [ups]:
            m = u.get('message') or {}
            if not m or m.get('message_id') in seen:
                continue
            seen = (seen + [m.get('message_id')])[-200:]
            try:
                on_message(z, data, m)
            except Exception:  # noqa: BLE001
                log('lỗi\n' + traceback.format_exc()[-1500:])
        if data.restart:
            log('code mới → khởi động lại')
            return


if __name__ == '__main__':
    main()
