"""Hỏi tự do như ô 🔍 Tìm kiếm trên app: câu hỏi số liệu, Mã / Tên KH, Tên NV, NV + ngày, từ khoá trong báo cáo.

Phần hiểu câu hỏi và dựng kết quả là code Dart của chính app (tim/tim.dart → tim/tim-linux-arm64) → trả lời giống app.
Data tìm kiếm do App.py tính (tab 🔍 TÌM KIẾM). Báo cáo đi kèm: lấy bản đã xuất (nhánh reports) nếu cùng data, không thì tự tính."""
import datetime as dt
import json
import os
import platform
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import query

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, 'tim', f"tim-{platform.system().lower()}-{'arm64' if platform.machine() in ('arm64', 'aarch64') else platform.machine()}")
REPORTS = 'https://raw.githubusercontent.com/tantt2026-test/Dashboard-Test/reports/'
TAB = '🔍 TÌM KIẾM'
NANG = ('TAB_MCP', 'TAB_SEARCH')  # quá nặng, không dò nội dung


class Tim:
    def __init__(self, data, home, ctx=None, log=print):
        self.data, self.ctx, self.log = data, ctx, log
        self.home, self.file, self.asof = home, None, ''
        self.co = {}         # (tháng, ngày) → (commit, asof): data tìm kiếm đã tính
        self.pub = (None, False)  # (commit, bản xuất có cùng data không)

    def _get(self, path, timeout=25):
        with urllib.request.urlopen(REPORTS + path, timeout=timeout, context=self.ctx) as r:
            return json.loads(r.read())

    def _pub_ok(self):
        """Bản đã xuất trên GitHub có tính từ đúng data + App.py đang dùng không."""
        head = self.data.git('rev-parse', 'HEAD')
        if self.pub[0] != head or not self.pub[1]:
            ok = False
            try:
                src = self._get('manifest.json')['source_commit']
                ok = not self.data.git('diff', '--name-only', src, head, '--', 'data', 'App.py')
            except Exception as e:  # noqa: BLE001  mất mạng / commit quá cũ → tự tính
                self.log('tim: không dùng bản xuất', type(e).__name__)
            self.pub = (head, ok)
        return self.pub[1]

    def doc(self, plan, code, day, nv=None, tu_tinh=True):
        """items của 1 báo cáo; None nếu không có."""
        rep = next((r for r in plan['reports'] if r['code'] == code), None)
        if not rep:
            return None
        if self._pub_ok():
            try:
                return self._get(f"kpi/{plan['month_key']}/{code}/{day}.json")['items']
            except Exception:  # noqa: BLE001
                pass
        return self.data.report(plan, rep, day, nv) if tu_tinh else None

    def prepare(self, plan, day):
        """Tính data tìm kiếm (lần đầu sau mỗi lượt data mới; các câu sau dùng lại)."""
        head, k = self.data.git('rev-parse', 'HEAD'), (plan['month_key'], day)
        self.file = os.path.join(self.home, f'tim-{"nay" if day > plan["default_date"] else "qua"}.json')
        if self.co.get(k, ('',))[0] != head or not os.path.exists(self.file):
            its = None
            if day == plan['default_date'] and self._pub_ok():  # bản đã xuất cùng data: tải vài giây thay vì tính cả phút
                try:
                    its = self._get(f"kpi/{plan['month_key']}/TAB_SEARCH/{day}.json", 60)['items']
                except Exception as e:  # noqa: BLE001
                    self.log('tim: tự tính', type(e).__name__)
            its = its or self.data.tab(plan, TAB, 'TAB_SEARCH', day)
            d = next((x['d'] for x in its if x['t'] == 'search'), None)
            if not d:
                raise RuntimeError('App.py không trả data tìm kiếm')
            with open(self.file + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(self.file + '.tmp', self.file)
            self.co = {x: v for x, v in self.co.items() if v[0] == head and x[0] == k[0] and x[1] >= plan['default_date']}
            self.co[k] = (head, d.get('asof') or '')
        self.asof = self.co[k][1]

    def _run(self, req):
        r = subprocess.run([BIN, self.file], input=json.dumps(req, ensure_ascii=False).encode(), capture_output=True, timeout=60)
        if r.returncode:
            raise RuntimeError('tim: ' + r.stderr.decode(errors='replace')[-400:])
        return json.loads(r.stdout)

    def ask(self, plan, text):
        """→ dict: kind 'anh' {title, sub, items, cap} hoặc 'chu' {text}."""
        today = dt.date.today()
        day = plan['default_date']  # như app: số tới ngày mặc định (hôm qua)
        self.prepare(plan, day)
        qd = text
        for w, k in (('hôm qua', 1), ('hom qua', 1), ('hôm kia', 2), ('hom kia', 2), ('hôm nay', 0), ('hom nay', 0)):
            qd = re.sub(w, (today - dt.timedelta(days=k)).strftime('%d/%m'), qd, flags=re.I)
        r = self._run({'op': 'ask', 'q': text, 'qd': qd})
        k = r['kind']
        if k in ('qa', 'kh', 'nv') and (plan['data_max_date'] or day) > day and re.search(
                r'\b(hom nay|bay gio|toi gio|den gio|hien tai|hien gio|moi nhat|toi nay|den nay)\b', query.norm(text)):
            day = plan['data_max_date']  # câu có "hôm nay / tới giờ…" → tính lại với số mới nhất
            self.prepare(plan, day)
            r = self._run({'op': 'ask', 'q': text, 'qd': qd})
            k = r['kind']
        if k == 'qa':
            hieu = _chu(r['items'][0]).replace('🤖 ', '')
            return {'kind': 'anh', 'title': '🔍 ' + hieu, 'items': _chia(r['items'][1:]),
                    'cap': f'🤖 Hiểu là: {hieu}\n📅 Số tới {self.asof}' + (f'\n(Bỏ qua chữ chưa hiểu: {r["left"]})' if r.get('left') else '') + _tom_tat(r['items'])
                    + ''.join('\n' + _chu(x) for x in r['items'] if x['t'] == 'p' and _chu(x).startswith('⚠'))}
        if k == 'kh':
            return {'kind': 'anh', 'title': '🏪 KH ' + r['title'], 'items': r['items'], 'cap': '🏪 ' + r['title'] + _con(r)}
        if k == 'nv':
            docs = {c: self.doc(plan, c, day, r['name']) for c in ('PERFORMANCE', 'PERF_CAT', 'DISPLAY')}
            its = self._run({'op': 'nv', 'name': r['name'], 'docs': docs})['items']
            return {'kind': 'anh', 'title': '👤 ' + r['name'], 'items': its, 'cap': '👤 ' + r['name'] + _con(r)}
        if k == 'pf':
            return self._pf(plan, r, today)
        if k == 'list':
            return {'kind': 'chu', 'text': _ds(r)}
        return self._noi_dung(plan, r)

    def _pf(self, plan, r, today):
        y = r['y'] or (today.year - 1 if r['m'] > today.month else today.year)
        mk = f"Thang{r['m']:02d}"
        if mk != plan['month_key']:
            if mk not in self.data.months():
                return {'kind': 'chu', 'text': f"Chưa có data tháng {r['m']}/{y} bro."}
            plan = self.data.plan(mk)
        want, ds = f"{y}-{r['m']:02d}-{r['d']:02d}", sorted(plan['dates'])
        if plan['year'] != y or not ds:
            return {'kind': 'chu', 'text': f"Chưa có data tháng {r['m']}/{y} bro."}
        used = want if want in ds else ([d for d in ds if d <= want] or ds[:1])[-1]
        lab = f'{used[8:]}/{used[5:7]}'
        docs = {c: self.doc(plan, c, used, r['nvs'][0] if len(r['nvs']) == 1 else None) for c in ('PERFORMANCE', 'PERF_CAT', 'DISPLAY')}
        its = self._run({'op': 'pf', 'nvs': r['nvs'], 'lab': lab, 'docs': docs})['items']
        ten, self.asof = ', '.join(r['nvs']), f'{lab}/{y}'
        return {'kind': 'anh', 'title': f'👤 {ten} • ngày {lab}', 'items': its,
                'cap': f'👤 {ten} • ngày {lab}' + ('' if used == want else f"\n(Chưa có số ngày {r['d']:02d}/{r['m']:02d} → lấy ngày gần nhất)")}

    def _noi_dung(self, plan, r):
        """Không phải câu hỏi / KH / NV → dò chữ trong nội dung các báo cáo đã xuất."""
        key = r.get('key') or ''
        words = query.norm(key).split()
        if words and len(words) <= 4 and len(''.join(words)) >= 3:
            reps = [x for x in plan['reports'] if x['code'] not in NANG] if self._pub_ok() else []
            with ThreadPoolExecutor(8) as ex:
                got = list(ex.map(lambda x: self.doc(plan, x['code'], plan['default_date'], tu_tinh=False), reps))
            docs = [{'code': x['code'], 'name': x['name'], 'items': i} for x, i in zip(reps, got) if i]
            h = self._run({'op': 'docs', 'q': key, 'docs': docs}) if docs else {'names': []}
            if h['names']:
                return {'kind': 'anh', 'title': f'🔎 "{key}" trong các báo cáo', 'items': h['items'],
                        'cap': f'🔎 "{key}" có trong {len(h["names"])} báo cáo:\n' + '\n'.join('• ' + n for n in h['names'])}
        ex = r.get('ex') or []
        return {'kind': 'chu', 'text': 'Tao chưa hiểu ý này bro. Tao chỉ trả lời được số liệu KPI, thử hỏi kiểu:\n' + '\n'.join('• ' + x for x in ex[:8])
                + '\n• Thơm hôm qua\n• <Mã KH> hoặc <tên KH>\n\nNhắn "menu" để xem các báo cáo.'}


def _chia(items, n=40):
    """Bảng dài → nhiều bảng 40 dòng (sang ảnh kế tiếp), không cắt bớt dòng."""
    out = []
    for x in items:
        b = x.get('b') or []
        out += [{**x, 'b': b[i:i + n], 'du': 1} for i in range(0, len(b), n)] if x['t'] == 'tbl' and b else [x]
    return out


def _chu(it):
    return ''.join(str(x.get('x') or '') for x in it.get('r') or [])


def _tom_tat(items):
    """Vài dòng đầu + dòng TỔNG của bảng kết quả, để đọc ngay trong tin nhắn."""
    t = next((x for x in items if x['t'] == 'tbl' and x.get('b')), None)
    if not t or len(t['h']) != 1:
        return ''.join('\n' + _chu(x) for x in items[1:2] if x['t'] == 'p')
    h = [str(c.get('x') or '') for c in t['h'][0]]
    rows = [[str(c.get('x') or '') for c in r] for r in t['b']]
    if h[:1] != ['#'] or len(h) > 9 or 'Mã KH' in h:
        return ''.join('\n' + _chu(x) for x in items[1:2] if x['t'] == 'p')
    tong = [r for r in rows if not r[0]][:1]
    top = [r for r in rows if r[0]][:3]
    line = lambda r: f"{r[0] + '. ' if r[0] else ''}{r[1]}: " + ' | '.join(f'{a} {b}' for a, b in zip(h[2:], r[2:]) if b and b != '–')  # noqa: E731
    return '\n\n' + '\n'.join(map(line, top + tong))


def _con(r):
    n = r.get('more') or 0
    return f'\n(Còn {n} KH có chữ "{r["key"]}" trong tên. Cần tìm KH thì nhắn: kh {r["key"]})' if n and r['kind'] == 'nv' else (
        f'\n(Còn {n} KH khác tên gần giống, nhắn Mã KH để xem đúng người)' if n else '')


def _ds(r):
    out = [f'🔎 "{r["key"]}" khớp:']
    out += ['👤 ' + n for n in r['nv']]
    out += [f'🏪 {c} – {n} (NV {nv or "–"}{"" if mcp else ", ngoài MCP"})' for c, n, nv, mcp in r['kh']]
    if r['n'] > len(r['kh']):
        out.append(f'… còn {r["n"] - len(r["kh"])} KH nữa, nhắn thêm chữ để lọc gọn.')
    return '\n'.join(out) + '\n\nNhắn Mã KH hoặc tên đầy đủ để xem chi tiết.'
