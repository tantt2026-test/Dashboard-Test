"""Hỏi tự do như ô 🔍 Tìm kiếm trên app: câu hỏi số liệu, Mã / Tên KH, Tên NV, NV + ngày, từ khoá trong báo cáo.

Phần hiểu câu hỏi và dựng kết quả là code Dart của chính app (tim/tim.dart → tim/tim-linux-arm64) → trả lời giống app.
Data tìm kiếm do App.py tính (tab 🔍 TÌM KIẾM). Báo cáo đi kèm: lấy bản đã xuất (nhánh reports) nếu cùng data, không thì tự tính."""
import copy
import datetime as dt
import json
import os
import platform
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import ngay
import nghe
import query
import xep

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, 'tim', f"tim-{platform.system().lower()}-{'arm64' if platform.machine() in ('arm64', 'aarch64') else platform.machine()}")
REPORTS = 'https://raw.githubusercontent.com/tantt2026-test/Dashboard-Test/'  # + mã commit của nhánh reports
TAB = '🔍 TÌM KIẾM'
KHONG_HIEU = 'Dạ em chưa hiểu'  # Tân chốt 14/12/2026
NANG = ('TAB_MCP', 'TAB_SEARCH')  # quá nặng, không dò nội dung

_AI_CHUA = re.compile(r'\b(ai|nv nao|nhan vien nao|ban nao|em nao|dua nao|nvbh nao)\b.*\b(chua|khong|ko)( co| ra| len| phat sinh)? (ban|don|doanh so|ds|hang|phat sinh)\b')


def chua_co(plan, d):
    ds = sorted(plan['dates'])
    rng = f'{ds[0][8:]}/{ds[0][5:7]} đến {ds[-1][8:]}/{ds[-1][5:7]}' if ds else 'trống'
    return f"Dạ ngày {d:%d/%m/%Y} chưa có số Anh ạ. Data tháng {plan['month']}/{plan['year']} em đang có: {rng}. Anh nhắn “hôm qua” hoặc ngày khác là em gửi liền nha."


class Tim:
    def __init__(self, data, home, ctx=None, log=print):
        self.data, self.ctx, self.log = data, ctx, log
        self.home, self.file, self.asof = home, None, ''
        self.moi = False     # True (bộ não AI): luôn tính tới ngày có đơn mới nhất, không dừng ở hôm qua
        self.ngay = None     # (commit, ngày) của tim-ngay.json
        self.co = {}         # (tháng, ngày) → (commit, asof): data tìm kiếm đã tính
        self.rep = 'reports'  # commit nhánh reports đang dùng: ghim theo mã → sổ ghi và số luôn cùng 1 bản (tên nhánh bị mạng lưu tạm vài phút)
        self.pub = (None, False)  # (commit, bản xuất có cùng data không)

    def _get(self, path, timeout=25):
        with urllib.request.urlopen(f'{REPORTS}{self.rep}/{path}', timeout=timeout, context=self.ctx) as r:
            return json.loads(r.read())

    def _pub_ok(self):
        """Bản đã xuất trên GitHub có tính từ đúng data + App.py đang dùng không."""
        head = self.data.git('rev-parse', 'HEAD')
        if self.pub[0] != head or not self.pub[1]:
            ok = False
            try:
                self.rep = self.data.git('ls-remote', 'origin', 'refs/heads/reports').split()[0]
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
            try:
                ngay.them_ct(d, self.data.ns(plan, dt.date.fromisoformat(day)), self.data.root, plan['month_key'], plan['year'])
            except Exception as e:  # noqa: BLE001  không ghép được chỉ tiêu theo nhóm SP → vẫn trả lời, chỉ thiếu cột Chỉ tiêu
                self.log('tim: thiếu chỉ tiêu nhóm SP', type(e).__name__, str(e)[:150])
            with open(self.file + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(self.file + '.tmp', self.file)
            self.co = {x: v for x, v in self.co.items() if v[0] == head and x[0] == k[0] and x[1] >= plan['default_date']}
            moi = plan.get('data_max_date') or day  # số lũy kế của App gồm cả đơn hôm nay dù tính theo ngày mặc định (hôm qua) → ghi đúng ngày có đơn mới nhất
            self.co[k] = (head, f'{moi[8:]}/{moi[5:7]}/{moi[:4]}')
        self.asof = self.co[k][1]

    def _run(self, req, f=None):
        r = subprocess.run([BIN, f or self.file], input=json.dumps(req, ensure_ascii=False).encode(), capture_output=True, timeout=60)
        if r.returncode:
            raise RuntimeError('tim: ' + r.stderr.decode(errors='replace')[-400:])
        return json.loads(r.stdout)

    def _file_ngay(self, plan, day):
        """Data tìm kiếm chỉ gồm đơn của ngày `day` → đường dẫn file."""
        head, f = self.data.git('rev-parse', 'HEAD'), os.path.join(self.home, 'tim-ngay.json')
        ns = self.data.ns(plan, day)
        den = ns['_working_days_in_month'](day.year, day.month)
        if self.ngay != (head, day) or not os.path.exists(f):
            with open(self.file, encoding='utf-8') as h:
                d = ngay.data_ngay(json.load(h), ns, day, den)
            with open(f, 'w', encoding='utf-8') as h:
                json.dump(d, h, ensure_ascii=False)
            self.ngay = (head, day)
        return f, den

    def ask(self, plan, text):
        """→ dict: kind 'anh' {title, sub, items, cap} hoặc 'chu' {text}."""
        today = dt.date.today()
        cau, hoi = ngay.tach(text, today)  # 'nay ai bán…' → ('ai bán…', hôm nay): số của riêng ngày đó
        if hoi and f'Thang{hoi.month:02d}' != plan['month_key']:
            if f'Thang{hoi.month:02d}' not in self.data.months() or self.data.plan(f'Thang{hoi.month:02d}')['year'] != hoi.year:
                return {'kind': 'chu', 'text': f'Dạ chưa có data tháng {hoi.month}/{hoi.year}.'}
            plan = self.data.plan(f'Thang{hoi.month:02d}')
        day = (self.moi and plan['data_max_date']) or plan['default_date']  # như app: số tới ngày mặc định (hôm qua)
        self.prepare(plan, day)
        req = {'op': 'ask', 'q': cau, 'qd': f'{cau} {hoi:%d/%m/%Y}' if hoi else cau}
        r = self._run(req)
        if r['kind'] == 'nv' and re.search(r'\b(ban|bao nhieu|tien)\b', query.norm(cau)):  # 'Danh Hồng Oanh bán được bao nhiêu' → doanh số, không phải trang NV
            cau = 'doanh số ' + cau
            req = {'op': 'ask', 'q': cau, 'qd': cau}
            r = self._run(req)
        if not set(query.norm(cau).split()) - set('la ai em may gi dau bot ten nao a anh sao toi nay an uong choi nhau com chua di hom'.split()):
            return {'kind': 'chu', 'text': KHONG_HIEU}
        if r['kind'] == 'qa' and hoi:
            if query.chua_hieu(r.get('left') or ''):
                return {'kind': 'chu', 'text': KHONG_HIEU}
            if hoi.isoformat() > (plan['data_max_date'] or ''):
                return {'kind': 'chu', 'text': chua_co(plan, hoi)}
            f, den = self._file_ngay(plan, hoi)
            r = ngay.sua_chu(self._run(req, f), hoi, den)
            self.asof = f'{hoi:%d/%m/%Y}'
        elif r['kind'] in ('qa', 'kh', 'nv') and (plan['data_max_date'] or day) > day and re.search(
                r'\b(nay|bay gio|toi gio|den gio|hien tai|hien gio|moi nhat)\b', re.sub(r'\b(thang|nam|tuan) nay\b', '', query.norm(text))):
            day = plan['data_max_date']  # luỹ kế "đến nay / tới giờ…" → tính lại với số mới nhất
            self.prepare(plan, day)
            r = self._run(req)
        k = r['kind']
        if k in ('kh', 'list') and _lac_de(cau, r):
            return {'kind': 'chu', 'text': KHONG_HIEU}
        if k == 'qa' and query.chua_hieu(r.get('left') or ''):  # thà nói chưa hiểu còn hơn trả lời lạc đề
            return {'kind': 'chu', 'text': KHONG_HIEU}
        if k == 'qa' and r['items'][0] and _AI_CHUA.search(query.norm(cau)):
            c = self._ai_chua(cau, hoi, f if hoi else None)
            if c:
                return c
        if k == 'qa':
            ten = _chu(r['items'][0]).replace('🤖 ', '')
            if not any(x['t'] == 'tbl' for x in r['items']):
                trong = next((_chu(x) for x in r['items'][1:] if x['t'] == 'p'), '')
                return {'kind': 'chu', 'text': 'Dạ chưa có số: ' + re.sub(r' · (cao → thấp|thấp → cao|theo NV)', '', ten) + '.' if trong.startswith('Không có số liệu') else f'📊 {ten}\n{trong}'}
            tb = ten.startswith('Trưng bày') and hoi
            uu = '% ≥ 6 bộ' if '6 bộ' in ten else None
            te = bool(re.search(r'\b(te|kem|yeu|bet|chan)( nhat)?\b', query.norm(cau)))  # 'tệ nhất' = % thấp nhất; 'bán ít nhất' = doanh số thấp nhất
            tom = _tom_tat(r['items'], ten, uu, te)  # lời nhắn trả lời đúng câu hỏi (cao nhất / thấp nhất)
            if xep.xep(r['items'], uu):
                ten = re.sub(r' · (cao → thấp|thấp → cao)', '', ten) + ' · % thấp → cao'
            return {'kind': 'anh', 'title': '📊 ' + ten, 'items': _chia([x for x in r['items'][1:] if not (hoi and x['t'] == 'p' and 'Hỏi đáp tính theo tháng' in _chu(x))]),
                    'cap': f'📊 {ten}' + (f' (tới {self.asof[:5]})' if not hoi and re.search('MTD|các tháng|Trưng bày', ten) else '') + tom
                    + ('\n⚠ Trưng bày chỉ có số lũy kế, không có số riêng từng ngày.' if tb else '')
                    + ''.join('\n' + _chu(x) for x in r['items'] if x['t'] == 'p' and _chu(x).startswith('⚠') and not (hoi and 'tính theo tháng' in _chu(x)))}
        if k == 'kh':
            return {'kind': 'anh', 'title': '🏪 KH ' + r['title'], 'items': r['items'], 'cap': '🏪 ' + r['title'] + _con(r)}
        if k == 'nv':
            docs = {c: self.doc(plan, c, day, r['name']) for c in ('PERFORMANCE', 'PERF_CAT', 'DISPLAY')}
            its = self._run({'op': 'nv', 'name': r['name'], 'docs': docs})['items']
            return {'kind': 'anh', 'title': '👤 ' + r['name'], 'items': its, 'cap': '👤 ' + r['name'] + _con(r)}
        if k == 'pf':
            dung = query.find_nv(query.norm(cau), plan['nv'])[1]
            if len(r['nvs']) > 1 and len(dung) == 1:  # 'Thanh hôm nay' → bạn tên Thành, không phải các bạn lót chữ Thanh
                r['nvs'] = dung
            elif not dung:  # 'hôm nay thứ mấy': 'thứ' chỉ giống một khúc tên Thủy
                return {'kind': 'chu', 'text': KHONG_HIEU}
            return self._pf(plan, r, today)
        if k == 'list':
            return {'kind': 'chu', 'text': _ds(r)}
        return self._noi_dung(plan, r, cau)

    def ten_sp(self, plan):
        """Các cách gọi sản phẩm (không dấu), dài trước."""
        self.prepare(plan, plan['default_date'])
        if getattr(self, '_sp', ('',))[0] != plan['month_key']:
            with open(self.file, encoding='utf-8') as h:
                d = json.load(h)['qa']
            self._sp = (plan['month_key'], sorted({query.norm(x) for x in [*d['alias'], *(g[1] for g in d['grp']), *(g[0] for g in d['grp'])] if len(query.norm(x)) > 1}, key=len, reverse=True))
        return self._sp[1]

    def sua(self, plan, text):
        """Câu có chữ lạ lệch 1 phím với tên báo cáo / SP / NV / từ khoá → câu đã sửa | None."""
        self.prepare(plan, plan['default_date'])
        with open(self.file, encoding='utf-8') as h:
            d = json.load(h)
        tu = lambda xs: {w for x in xs for w in query.norm(x).split()}  # noqa: E731
        ten = tu([a for v in query.ALIAS.values() for a in v] + [r['name'] for r in plan['reports']] + [w for v in d['qa']['vocab'].values() for w in v]
                 + list(d['qa']['alias']) + [x for g in d['qa']['grp'] for x in g[:2]] + [n['n'] for n in d['nv']])
        ten |= {'thuong', 'combo', 'turnover', 'trung', 'chuong', 'trinh'}
        biet = ten | query.STOP | query.DEM
        return nghe.sua_go(text, biet | tu(k.get('n') or '' for k in d['kh']), ten, plan['nv']) or nghe.sua_go(text, biet, ten, plan['nv'])

    def _ai_chua(self, cau, hoi, f):
        """'Ai / NV nào chưa bán <SP>' → tên NV chưa có số (app hiểu thành KH chưa mua)."""
        q = re.sub(r'\b(ai|nv nao|nhan vien nao|ban nao|em nao|dua nao|chua|khong|ko|co|duoc|ban|phat sinh|nhung|ra|len|don|hang|so|nhieu|it|nhat)\b', ' ', query.norm(cau))
        q = re.sub(r'\s+', ' ', q).strip()
        r = self._run({'op': 'ask', 'q': f'doanh số {q} theo nv', 'qd': ''}, f)
        if r['kind'] != 'qa' or r.get('left') or ' · theo NV' not in _chu(r['items'][0]):
            return None
        with open(f or self.file, encoding='utf-8') as h:
            nv = [n['n'] for n in json.load(h)['nv'] if any(n.get('t') or [])]  # NV có chỉ tiêu
        co = {str(x[1].get('x')) for t in r['items'] if t['t'] == 'tbl' for x in t['b'] if len(x) > 2 and str(x[2].get('x')) not in ('0,0', '–')}
        chua = [n for n in nv if n not in co]
        sp = [x for x in _chu(r['items'][0]).split(' · ')[1:] if x != 'theo NV']
        ten = ' · '.join(sp[:-1] + [f'ngày {hoi:%d/%m}' if hoi else f'tháng này (tới {self.asof[:5]})'])
        if not chua:
            return {'kind': 'chu', 'text': f'Dạ cả {len(nv)} NV đều đã có bán: {ten}.'}
        return {'kind': 'chu', 'text': f'📊 {len(chua)}/{len(nv)} NV chưa bán: {ten}\n\n' + '\n'.join(f'{i + 1}. {n}' for i, n in enumerate(chua))}

    def _pf(self, plan, r, today):
        y = r['y'] or (today.year - 1 if r['m'] > today.month else today.year)
        mk = f"Thang{r['m']:02d}"
        if mk != plan['month_key']:
            if mk not in self.data.months():
                return {'kind': 'chu', 'text': f"Dạ Anh ơi, em chưa có data tháng {r['m']}/{y} ạ."}
            plan = self.data.plan(mk)
        want, ds = f"{y}-{r['m']:02d}-{r['d']:02d}", sorted(plan['dates'])
        if want > (plan['data_max_date'] or '') and plan['year'] == y:  # 'nay' = đúng ngày đó, không lấy số hôm qua thế vào
            return {'kind': 'chu', 'text': chua_co(plan, dt.date.fromisoformat(want))}
        if plan['year'] != y or not ds:
            return {'kind': 'chu', 'text': f"Dạ Anh ơi, em chưa có data tháng {r['m']}/{y} ạ."}
        used = want if want in ds else ([d for d in ds if d <= want] or ds[:1])[-1]
        lab = f'{used[8:]}/{used[5:7]}'
        docs = {c: self.doc(plan, c, used, r['nvs'][0] if len(r['nvs']) == 1 else None) for c in ('PERFORMANCE', 'PERF_CAT', 'DISPLAY')}
        its = self._run({'op': 'pf', 'nvs': r['nvs'], 'lab': lab, 'docs': docs})['items']
        ten, self.asof = ', '.join(r['nvs']), f'{lab}/{y}'
        return {'kind': 'anh', 'title': f'👤 {ten} • ngày {lab}', 'items': its,
                'cap': f'👤 {ten} • ngày {lab}' + ('' if used == want else f"\n(Chưa có số ngày {r['d']:02d}/{r['m']:02d} → lấy ngày gần nhất)")}

    def _noi_dung(self, plan, r, cau):
        """Không phải câu hỏi / KH / NV → dò chữ trong nội dung các báo cáo đã xuất."""
        key = r.get('key') or ''
        words = query.norm(key).split()
        nghia = [w for w in query.norm(cau).split() if w not in query.STOP | query.DEM]
        if not nghia or set(nghia) - set(words):  # 'mấy giờ rồi', 'mai đi nhậu không': chỉ trùng chữ vụn, không phải tìm trong báo cáo
            return {'kind': 'chu', 'text': KHONG_HIEU}
        if words and len(words) <= 4 and len(''.join(words)) >= 3:
            reps = [x for x in plan['reports'] if x['code'] not in NANG] if self._pub_ok() else []
            with ThreadPoolExecutor(8) as ex:
                got = list(ex.map(lambda x: self.doc(plan, x['code'], plan['default_date'], tu_tinh=False), reps))
            docs = [{'code': x['code'], 'name': x['name'], 'items': i} for x, i in zip(reps, got) if i]
            h = self._run({'op': 'docs', 'q': key, 'docs': docs}) if docs else {'names': []}
            if h['names']:
                return {'kind': 'anh', 'title': f'🔎 "{key}" trong các báo cáo', 'items': h['items'],
                        'cap': f'🔎 "{key}" có trong {len(h["names"])} báo cáo:\n' + '\n'.join('• ' + n for n in h['names'])}
        return {'kind': 'chu', 'text': KHONG_HIEU}


def _lac_de(cau, r):
    """Câu nói thường vô tình trùng tên KH khi bỏ dấu ('thứ mấy' → 'Cà Phê Máy') → True."""
    w = re.findall(r'\w+', cau.lower())
    if re.match(r'(kh|khách|khach|cửa hàng|ch)\b', cau.lower()) or len(w) < 2 or any(len(x) >= 4 and x.isdigit() for x in w):
        return False
    if re.search(r'\b(chua|khong|gi|may|khi nao|o dau)$', query.norm(cau)):
        return True
    for t in [r['title']] if r['kind'] == 'kh' else [f'{c} {n}' for c, n, *_ in r['kh']] + r['nv']:
        k = re.findall(r'\w+', t.lower())
        f = [query.norm(x) for x in k]
        can = [x for x in w if query.norm(x) not in query.STOP | query.DEM] or w  # mọi chữ có nghĩa phải nằm trong tên, đúng dấu nếu có gõ dấu
        if all(query.norm(x) in f for x in can) and (len(can) == len(w) or all(x in k or x == query.norm(x) for x in can)):
            return False
    return True


def _chia(items, n=40):
    """Bảng dài → nhiều bảng 40 dòng (sang ảnh kế tiếp), không cắt bớt dòng."""
    out = []
    for x in items:
        b = x.get('b') or []
        out += [{**x, 'b': b[i:i + n], 'du': 1} for i in range(0, len(b), n)] if x['t'] == 'tbl' and b else [x]
    return out


def _chu(it):
    return ''.join(str(x.get('x') or '') for x in it.get('r') or [])


def _chu1(c):
    return str((c or {}).get('x') or '')


def _tom_tat(items, ten='', uu=None, te=False):
    """3 dòng trả lời câu hỏi + dòng TỔNG của bảng kết quả, để đọc ngay trong tin nhắn."""
    cao, thap = 'cao → thấp' in ten, 'thấp → cao' in ten
    items = copy.deepcopy(items)
    goc = next((x['b'] for x in items if x['t'] == 'tbl' and x.get('b')), [])
    chon = {_chu1(r[1]) for r in [r for r in goc if len(r) > 1 and _chu1(r[0])][:3]}  # 3 dòng đúng câu hỏi (App đã xếp)
    co = xep.xep(items, uu)
    if co and te and not cao or not cao and not thap:  # không hỏi nhất / bét → nêu các dòng % thấp nhất
        thap, chon = bool(co), None
    ds_thap = thap and chon and co and ten.startswith('Doanh số')
    t = next((x for x in items if x['t'] == 'tbl' and x.get('b')), None)
    if not t or len(t['h']) != 1:
        return ''.join('\n' + _chu(x) for x in items[1:2] if x['t'] == 'p')
    h = [str(c.get('x') or '') for c in t['h'][0]]
    rows = [[str(c.get('x') or '') for c in r] for r in t['b']]
    if h[:1] != ['#'] or len(h) > 9 or 'Mã KH' in h:
        return ''.join('\n' + _chu(x) for x in items[1:2] if x['t'] == 'p')
    tong = [r for r in rows if not r[0]][:1]
    top = [r for r in rows if r[0]]
    top = top[-3:] if h[1] == 'Tháng' else ([r for r in top if r[1] in chon] if chon else top[:3])  # từng tháng → 3 tháng gần nhất
    ds = h[2].startswith('DS') if len(h) > 2 else False

    def line(r):
        v = dict(zip(h[2:], r[2:]))
        if ds and h[3:] == ['Tỷ trọng']:
            t = f'{r[2]} tr ({r[3]})'
        elif ds and h[3:5] == ['Chỉ tiêu', '% TH']:
            t = f'{r[2]} tr / CT {r[3]} tr = {r[4]}'
        elif len(v) == 1 and h[2].startswith(('Số đơn', 'Số KH')):
            t = f'{r[2]} ' + ('đơn' if h[2].startswith('Số đơn') else 'KH')
        else:
            t = ' | '.join(f'{a} {b}' for a, b in v.items() if b and b != '–')
        return f"{('• ' if chon and co else r[0] + '. ') if r[0] else ''}{r[1]}: {t}"
    dau = ('🏆 ' + ('Tăng cao' if re.search(r'(MTD|\d) so (T\d|\d)', ten) else 'Doanh số cao' if ten.startswith('Doanh số') else 'Cao') + ' nhất:\n' if cao else ('📉 Doanh số thấp nhất:\n' if ds_thap else '📉 Thấp nhất:\n') if thap else '') if len(rows) > 3 else ''
    return '\n\n' + dau + '\n'.join(map(line, top + tong))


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
