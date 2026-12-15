"""Máy tự hỏi bot: sinh câu hỏi (ý hỏi × sản phẩm × NV × ngày × cách nói), chạy đúng code trả lời của bot nhưng KHÔNG gửi Zalo,
rồi chấm: (1) hiểu đúng ý, (2) số trong bảng khớp số cộng lại độc lập từ data, (3) xếp % thấp → cao.

  python kiem_thu.py [--n 400] [--seed 1] [--phut 60] [--out ket-qua.jsonl] [--that]
  --that: thêm phần dựng ảnh thật mọi báo cáo × NV × ngày (nặng, để chạy đêm)"""
import argparse
import collections
import datetime as dt
import json
import os
import random
import re
import sys
import tempfile
import time
import traceback

os.environ.setdefault('KPI_BOT_HOME', tempfile.mkdtemp(prefix='kiemthu'))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot  # noqa: E402
import query  # noqa: E402
import xep  # noqa: E402

if os.environ.get('KIEMTHU_LECH'):  # giả lập ngày khác (lệch mấy ngày), vd sau nửa đêm: chỉ đổi 'hôm nay' trong code của bot, không đụng App.py / pandas
    import types
    _l, _D, _T = dt.timedelta(days=int(os.environ['KIEMTHU_LECH'])), dt.date, dt.datetime
    _D2 = type('date', (_D,), {'today': classmethod(lambda c: _D.today() + _l)})
    _T2 = type('datetime', (_T,), {'now': classmethod(lambda c, tz=None: _T.now(tz) + _l)})
    _dt = types.SimpleNamespace(**{k: getattr(dt, k) for k in dir(dt) if not k.startswith('__')})
    _dt.date, _dt.datetime = _D2, _T2
    import loi
    import mau
    import ngay
    import tim
    for _m in (bot, query, ngay, tim, loi, mau):
        _m.dt = _dt
    dt = _dt

KQ = []  # các thứ bot định gửi cho câu đang hỏi
NOI = []  # lời bot nói ra


class Z:
    name = 'Bot Mr Dí KPI'

    def text(self, c, t):
        NOI.append(t)
        KQ.append({'k': 'chu', 'text': t})
        return True

    def typing(self, c):
        pass

    def photo(self, c, p, cap):
        NOI.append(cap)
        return True

    def file(self, c, p, n):
        return True


def gia():
    """Thay các bước gửi bằng ghi lại kết quả."""
    that = bot.gui_anh, bot.send_mau, bot.send_report

    def gui_anh(z, chat, title, sub, items, cap, most=0):
        xep.xep(items)
        KQ.append({'k': 'anh', 'title': title, 'sub': sub, 'items': items, 'cap': cap})
        return z.photo(chat, '', cap)
    bot.gui_anh = gui_anh
    bot.send_mau = lambda z, d, c, kinds, mode, warn='', cao=False: KQ.append({'k': 'mau', 'mau': list(kinds), 'mode': mode, 'cao': cao}) or z.photo(c, '', f'{bot.mau.KINDS[kinds[0]]} • ngày 14/12')
    bot.send_report = lambda z, d, c, plan, rep, day, nv: KQ.append({'k': 'bc', 'code': rep['code'], 'day': day, 'nv': nv}) or z.photo(c, '', f"{rep['name']}\nNgày {day[8:]}/{day[5:7]}/{day[:4]} • {nv or 'Cả team'} • Data lúc 1:00")
    return that


# ---------------- cộng số độc lập (không dùng code của bot / app) ----------------
class Doi:
    """Cộng lại từ data tìm kiếm (tháng) và từ đơn hàng gốc (ngày)."""

    def __init__(self, data, plan):
        self.data, self.plan = data, plan
        data.tim().prepare(plan, plan['default_date'])
        with open(data.tim().file, encoding='utf-8') as f:
            self.j = json.load(f)
        self.grp = self.j['qa']['grp']
        self.ngay = {}
        for x in plan['dates']:  # tính sẵn khi App.py còn 'sạch' → lộ ra nếu bot lẫn dữ liệu tháng khác sau nhiều câu hỏi
            self.don_ngay(dt.date.fromisoformat(x))

    def nhom(self, p):
        """Tên SP (nhãn / ngành / nhóm) → tập tên nhóm SP."""
        p = 'Beer' if p == 'Bia' else p
        return {g[0] for g in self.grp if p in (g[0], g[1], g[2])}

    def don_ngay(self, d):
        """{(nv, nhóm SP): tiền}, {nv: tiền} của đơn ngày d, đọc thẳng bảng đơn của App.py."""
        if d not in self.ngay:
            ns = self.data.ns(self.plan, d)
            r = ns['_rpt_mtd'](ns['df'][ns['df']['date'] == d], d)
            r = r[r['o'].astype(str).str.len() > 0]
            s = lambda x: ' '.join(x.split()) if isinstance(x, str) and x != 'nan' else ''  # noqa: E731
            g, t = collections.Counter(), collections.Counter()
            kh, od = collections.defaultdict(set), collections.defaultdict(set)
            for nv, gg, v, o, dn in zip(r['nv'], r['g'], r['v'], r['o'], r['od']):
                if v != v:
                    continue
                nv, gg = s(nv), s(gg)
                g[nv, gg] += v
                t[nv] += v
                kh[nv, gg].add((o, float(v)))
                od[nv].add(s(dn))
            self.ngay[d] = (g, t, kh, od)
        return self.ngay[d]

    def ds_nv(self, sp, d=None, thang=-1):
        """DS (triệu) theo NV của 1 SP / tất cả, 1 ngày hoặc 1 tháng."""
        out = collections.Counter()
        gs = self.nhom(sp) if sp else None
        if d:
            g, t, _, _ = self.don_ngay(d)
            if not sp:
                return {n: v / 1e6 for n, v in t.items()}
            for (nv, gg), v in g.items():
                if gg in gs:
                    out[nv] += v / 1e6
            return dict(out)
        if not sp or sp in self.j['qa']['catvn']:
            for n in self.j['nv']:
                a = n['a'] if not sp else (n['cat'].get(sp) or {'a': [0] * 20})['a']
                out[n['n']] += (a[thang] if len(a) >= abs(thang) else 0) / 1e3
            return dict(out)
        for k in self.j['kh']:
            for gi, v in (k.get('g') or {}).items():
                if self.grp[int(gi)][0] in gs:
                    out[k.get('nv') or ''] += v[thang] / 1e3
        return dict(out)


def so(s):
    s = str(s).strip()
    if s in ('', '–', '-'):
        return 0.0
    m = re.fullmatch(r'([+-]?[\d.]+(?:,\d+)?)%?', s)
    return float(m[1].replace('.', '').replace(',', '.')) if m else None


def bang(kq):
    return next((x for x in kq['items'] if x['t'] == 'tbl' and x.get('b')), None)


def dong(t):
    return [[str((c or {}).get('x') or '') for c in r] for r in t['b']]


# ---------------- ý hỏi và cách nói ----------------
SP = {  # tên gọi ngoài đời → tên đúng trong data
    'Omachi': 'Omachi', 'Kokomi': 'Kokomi', 'Wake up 247': 'Wake up 247', 'tăng lực 247': 'Wake up 247', '247': 'Wake up 247', 'nước mắm': None, 'Nam Ngư': 'Nam Ngư',
    'Chinsu': 'Chinsu', 'xúc xích': 'Processed Meats', 'bia': 'Bia', 'cà phê': 'Coffee', 'mì': 'Convenience Foods', 'gia vị': 'Seasoning',
    'nước giải khát': 'Refreshment Drinks', 'hóa phẩm': 'Home Care', 'Vinacafe': 'Vinacafe', 'Tam Thái Tử': 'Tam Thái Tử', 'Ponnie': 'Ponnie',
    'heo cao bồi': 'Heo cao bồi', 'tea 365': 'Bupnon TEA365', 'Phúc Long': 'Phúc Long', 'Chanté': 'Chanté', 'Homey': 'Homey', 'tương ớt': None, 'hạt nêm': None,
    'nước tương': None, 'B\'fast': "B'fast", 'trà búp non': 'Bupnon TEA365', 'cafe': 'Coffee', 'nước tăng lực': None, 'HPC': 'Home Care', 'Wake up': 'Wake up', 'mì ly': None, 'nước giặt': None,
}
NGAY = {'nay': 0, 'hôm nay': 0, 'ngày hôm nay': 0, 'bữa nay': 0, 'trong ngày': 0, 'hôm qua': 1, 'ngày hôm qua': 1, 'hqua': 1, 'hnay': 0, 'hn': 0}
THANG = ['', '', 'tháng này', 'T12', 'tháng 12', 'từ đầu tháng', 'đến nay', 'MTD', 'lũy kế']
DUOI = ['', '', '', '?', ' vậy', ' em', ' bro', ' nha', ' nhỉ?', ' vậy em?', ' đi em', ' dùm anh', ' với']
DAU = ['', '', '', 'cho anh xem ', 'gửi ', 'em ơi ', 'check giúp anh ', 'xem ', 'cho hỏi ']
CAO, THAP = ['nhiều nhất', 'tốt nhất', 'cao nhất', 'mạnh nhất', 'giỏi nhất', 'ngon nhất'], ['ít nhất', 'thấp nhất', 'yếu nhất', 'kém nhất', 'tệ nhất']
AI = ['ai', 'NV nào', 'nhân viên nào', 'bạn nào', 'đứa nào', 'em nào']

BC = {  # mã báo cáo → tên gọi
    'COMBO': ['combo', 'ĐH combo', 'đơn hàng combo', 'đơn combo', 'báo cáo combo', 'kết quả combo'], 'LPPC': ['LPPC', 'báo cáo LPPC', 'lppc trừ meat'],
    'LPPC_MEAT': ['LPPC meat', 'LPPC thịt'], 'ASO_ALL': ['ASO all', 'bao phủ', 'độ bao phủ', 'ASO tổng'], 'ASO_FOCUS': ['ASO focus', 'trận xanh', 'ASO focus trận xanh'],
    'ASO_FOCUS_2': ['trận vàng', 'ASO focus trận vàng', 'ASO focus 2'], 'PC_ON': ['PC ON', 'PC kênh ON', 'đơn hàng ON'], 'PC_BT': ['PC BT', 'báo cáo PC BT', 'PC bình thường'],
    'NEW_OUTLET_ON': ['tạo mới', 'mở mới', 'tạo mới kênh ON', 'mở mới ON', 'KH mở mới'],
    'SUMMARY': ['tổng hợp', 'báo cáo tổng hợp', 'tổng hợp KPI', 'KPI tổng hợp'], 'VISIT': ['viếng thăm', 'lịch viếng thăm', 'báo cáo viếng thăm'],
    'MBS_BRAND': ['hội viên', 'báo cáo hội viên', 'MBS'], 'PERFORMANCE': ['hiệu suất', 'hiệu suất bán hàng'], 'DISPLAY': ['báo cáo trưng bày'],
    'PERF_CAT': ['performance', 'báo cáo performance'], 'WEEKLY_PREVIEW': ['weekly', 'weekly preview', 'báo cáo tuần'], 'MUC_TIEU_NGAY': ['mục tiêu ngày'],
    'TURNOVER': ['turnover', 'báo cáo turnover'],
    'SUP_TONG': ['tổng hợp thưởng', 'tổng thưởng', 'thưởng'], 'SUP_BIA': ['thưởng bia', 'thưởng đầu thùng bia'], 'SUP_GV': ['thưởng gia vị'],
    'SUP_HPC': ['thưởng hóa mỹ phẩm', 'thưởng hóa phẩm', 'thưởng HPC'], 'SUP_MEAT': ['thưởng thịt', 'thưởng ASO thịt', 'thưởng xúc xích'],
    'SUP_TB': ['thưởng trưng bày'], 'SUP_TLX': ['thắp lửa xuân', 'thưởng thắp lửa xuân'], 'SUP_PL': ['thưởng phúc long', 'thưởng trà phúc long'],
}
HOI_BC = ['{b} {t}', '{b} {t} sao rồi', 'kết quả {b} {t} như thế nào', 'tình hình {b} {t} sao', 'gửi {b} {t}', '{t} {b} thế nào', 'cho anh xem {b} {t}', '{b} {t} đi em', 'xem dùm {b} {t}',
          '{b} {t} tới đâu rồi', 'báo cáo {b} {t} ntn', '{b} {t} ra sao', 'em gửi anh {b} {t} nhé', 'chụp {b} {t} gửi anh']
HOI_BC_AI = ['{t} ai có {b} {x}', '{b} {t} ai {x}', 'ai {b} {x} {t}', '{b} {t} đứa nào {x}', 'NV nào {b} {x} {t}']
HOI_BC_NV = ['{b} của {n} {t}', '{b} {n} {t}', '{n} {b} {t} sao rồi', '{t} {n} {b} thế nào', 'kết quả {b} của {n} {t}']

LA = ['ơ kìa sao lạ vậy', 'hôm nay trời mưa không', 'giá vàng hôm nay', 'abc xyz', 'mai đi nhậu không', 'thời tiết hôm nay thế nào', 'kể chuyện cười đi',
      'nay bán được mấy con gà', 'tối nay ăn gì', 'asdfgh', 'bóng đá tối nay', 'hôm nay thứ mấy', 'ai bán iphone nhiều nhất hôm nay', 'doanh số Pepsi hôm nay', 'ai bán Hảo Hảo nhiều nhất', 'lương tháng này bao nhiêu', 'em mấy tuổi', 'mấy giờ rồi']
CAM_ON = ['Thanks', 'thanks em', 'cảm ơn em', 'Cám ơn em nhé', 'tks', 'ok thanks', 'cảm ơn bot nha', 'thank you', 'Ok cảm ơn em', 'cam on', 'Thanks bro', 'tốt lắm cảm ơn em']


def khong_dau(s):
    import unicodedata
    s = unicodedata.normalize('NFD', s.replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')


class Sinh:
    """Sinh (câu hỏi, điều mong đợi)."""

    def __init__(self, doi, rnd):
        self.doi, self.r = doi, rnd
        plan = doi.plan
        self.nv = [n for n in plan['nv'] if any(n == x['n'] for x in doi.j['nv'])]
        self.codes = {r['code'] for r in plan['reports']}
        goi = collections.defaultdict(set)
        for n in plan['nv'] + [x['n'] for x in doi.j['nv']] + [k.get('nv') or '' for k in doi.j['kh']]:
            w = n.split()
            for a in (' '.join(w[-2:]), w[-1] if w else ''):
                goi[query.norm(a)].add(n)
        self.goi = {}  # NV → các cách gọi không trùng người khác
        for n in self.nv:
            w = n.split()
            self.goi[n] = [a for a in (n, ' '.join(w[-2:]), w[-1]) if len(goi[query.norm(a)]) <= 1]
        today = dt.date.today()
        self.today = today
        co = [dt.date.fromisoformat(x) for x in plan['dates'] if x <= plan['data_max_date']]
        self.ngay = [d for d in co if d.weekday() != 6 and d < today][-9:]

    def ten(self, n):
        return self.r.choice(self.goi[n])

    def t(self, luy_ke=.3):
        """→ (chữ, ngày | None)."""
        x = self.r.random()
        if x < luy_ke:
            return self.r.choice(THANG), None
        if x < .85:
            c = self.r.choice(list(NGAY))
            return c, self.today - dt.timedelta(days=NGAY[c])
        d = self.r.choice(self.ngay)
        return self.r.choice([f'{d.day}/{d.month}', f'ngày {d.day}/{d.month}', f'{d:%d/%m}', f'ngày {d.day}', f'hôm {d.day}/{d.month}']), d

    def sp(self):
        c = self.r.choice(list(SP))
        return c, SP[c]

    def bien(self, q):
        """Cách gõ ngoài đời: không dấu, hoa / thường, thừa khoảng trắng."""
        x = self.r.random()
        q = re.sub(r'\s+', ' ', q).strip()
        if x < .2:
            q = khong_dau(q)
        elif x < .3:
            q = q.lower()
        elif x < .35:
            q = q.upper()
        elif x < .4:
            q = q.replace(' ', '  ')
        elif x < .6:
            q = q[:1].upper() + q[1:]
        return q

    def go_sai(self, q):
        """Gõ lệch 1 phím trong 1 từ dài (đảo 2 chữ kề / thiếu 1 chữ)."""
        w = q.split()
        i = [i for i, x in enumerate(w) if len(x) >= 6 and x.isalpha()]
        if not i:
            return None
        i = self.r.choice(i)
        j = self.r.randrange(1, len(w[i]) - 2)
        a = w[i]
        w[i] = a[:j] + a[j + 1] + a[j] + a[j + 2:] if self.r.random() < .5 else a[:j] + a[j + 1:]
        return ' '.join(w) if w[i] != a else None

    def mot(self):
        r = self.r
        loai = r.choices(['sp_ai', 'sp_nv', 'ds_nv', 'ai', 'pct', 'bc', 'bc_ai', 'bc_nv', 'chua', 'rot', 'kh_mua', 'don', 'nhom', 'nv', 'makh', 'la', 'camon', 'so_sanh', 'tb', 'nhieu', 'so', 'sp_tong', 'ai_chua', 'ds_tong', 'tenkh', 'bc_thang'],
                         [14, 10, 8, 6, 5, 16, 6, 8, 5, 3, 4, 4, 5, 4, 2, 2, 1, 4, 4, 3, 3, 6, 3, 4, 3, 3])[0]
        d, duoi = r.choice(DAU), r.choice(DUOI)
        c, ngay = self.t()
        x = r.random() < .6
        nhat = r.choice(CAO if x else THAP)
        cao = 'cao' if x else 'thấp'
        n = r.choice(self.nv)
        ten = self.ten(n) if self.goi[n] else n
        s, sdung = self.sp()
        qa = {'k': 'anh', 'loai': loai, 'ngay': ngay}
        if loai == 'sp_ai':
            a = r.choice(AI)
            q = r.choice([f'{c} {a} bán {s} {nhat}', f'{a} bán {s} {nhat} {c}', f'{s} {c} {a} bán {nhat}', f'{c} {s} {a} {nhat}', f'{a} đang bán {s} {nhat} {c}', f'{a} bán được {s} {nhat} {c}'])
            return q + duoi, {**qa, 'by': 'nv', 'sp': s, 'spd': sdung, 'chieu': cao, 'so': 'ds'}
        if loai == 'sp_tong':
            q = r.choice([f'{s} {c} bán sao rồi', f'doanh số {s} {c}', f'{c} {s} bán được bao nhiêu', f'DS {s} theo NV {c}', f'kết quả bán {s} {c}', f'{c} bán {s} thế nào', f'{s} {c}', f'tình hình {s} {c}', f'{s} từng NV {c}'])
            return d + q + duoi, {**qa, 'by': 'nv', 'sp': s, 'spd': sdung, 'so': 'ds'}
        if loai == 'sp_nv':
            q = r.choice([f'{ten} {c} bán {s} được bao nhiêu', f'{c} {ten} bán {s} bao nhiêu', f'doanh số {s} của {ten} {c}', f'{s} của {ten} {c}', f'{ten} bán {s} {c} sao rồi', f'DS {s} {ten} {c}', f'{ten} {s} {c}'])
            return d + q + duoi, {**qa, 'nv': n, 'sp': s, 'spd': sdung, 'so': 'ds'}
        if loai == 'ds_nv':
            q = r.choice([f'{c} {ten} bán được bao nhiêu', f'{ten} {c} bán bao nhiêu', f'{ten} bán {c} sao rồi', f'{ten} {c} bán được bao nhiêu tiền', f'{ten} {c} đạt bao nhiêu phần trăm', f'{ten} được bao nhiêu {c}'])
            return q + duoi, {**qa, 'nv': n, 'so': 'ds'}
        if loai == 'ds_tong':
            q = r.choice([f'{c} cả team bán được bao nhiêu', f'doanh số team {c}', f'{c} team mình bán sao rồi', f'doanh số cả team {c}', f'{c} bán được bao nhiêu', f'doanh số theo NV {c}', f'tổng doanh số {c}', f'DS {c}', f'doanh số {c}'])
            return q + duoi, {**qa, 'k': ['anh', 'bc'], 'code': 'TURNOVER', 'so': 'ds', 'by': 'nv'}
        if loai == 'ai':
            a = r.choice(AI)
            q = r.choice([f'{c} {a} bán {nhat}', f'{a} bán {nhat} {c}', f'{c} {a} doanh số {nhat}', f'doanh số {c} {a} {nhat}', f'{a} có doanh số {nhat} {c}'])
            return q + duoi, {**qa, 'by': 'nv', 'chieu': cao, 'so': 'ds'}
        if loai == 'pct':
            a = r.choice(AI)
            q = r.choice([f'{c} {a} có doanh số/chỉ tiêu {nhat}', f'% đạt chỉ tiêu theo NV {c}', f'{c} {a} đạt chỉ tiêu {nhat}', f'{a} % đạt {nhat} {c}', f'tỷ lệ đạt chỉ tiêu từng NV {c}', f'{c} {a} hoàn thành chỉ tiêu {nhat}'])
            return q + duoi, {**qa, 'by': 'nv', 'so': 'pct', 'ten_chi_so': '% TH Chỉ tiêu'}
        if loai in ('bc', 'bc_ai', 'bc_nv'):
            code = r.choice([x for x in BC if x in self.codes])
            b = r.choice(BC[code])
            mau = r.choice({'bc': HOI_BC, 'bc_ai': HOI_BC_AI, 'bc_nv': HOI_BC_NV}[loai])
            q = mau.format(b=b, t=c, x=nhat, n=ten)
            dong_nghia = {'ASO_FOCUS': ['ASO_FOCUS', 'ASO_FOCUS_2'], 'ASO_FOCUS_2': ['ASO_FOCUS', 'ASO_FOCUS_2']}.get(code, [code])
            return q + (duoi if loai != 'bc' else r.choice(['', '?', ' em'])), {'k': ['bc', 'mau'], 'loai': loai, 'code': dong_nghia, 'ngay': ngay, 'nv': n if loai == 'bc_nv' else None}
        if loai == 'chua':
            q = r.choice([f'KH nào chưa mua {s} {c}', f'kh chưa mua {s} {c}', f'danh sách khách hàng chưa lấy {s} của {ten} {c}', f'{ten} còn khách nào chưa mua {s} {c}', f'khách của {ten} chưa mua {s} {c}'])
            return q + duoi, {**qa, 'by': 'kh', 'sp': s, 'spd': sdung, 'nv': n if ten in q else None, 'ten_chi_so': 'KH chưa mua', 'so': None}
        if loai == 'ai_chua':
            q = r.choice([f'{c} ai chưa bán {s}', f'{c} NV nào chưa bán {s}', f'ai chưa bán được {s} {c}', f'{c} đứa nào không bán {s}'])
            return q + duoi, {'k': 'chu', 'loai': loai, 'ngay': ngay, 'sp': s, 'spd': sdung, 'co': ['NV chưa bán', 'NV đều đã có bán', 'bạn chưa bán', 'bạn đều đã bán']}
        if loai == 'rot':
            t = r.choice(['tháng này', '', 'T12'])
            q = r.choice([f'kh rớt {t} của {ten}', f'KH rớt {t}', f'khách nào tháng trước có mua mà {t or "tháng này"} chưa mua lại của {ten}'])
            return q + duoi, {**qa, 'ngay': None, 'nv': n if ten in q else None, 'ten_chi_so': 'KH rớt', 'so': None}
        if loai == 'kh_mua':
            q = r.choice([f'số KH mua {s} theo NV {c}', f'{c} bao nhiêu khách mua {s}', f'độ phủ {s} {c}', f'số điểm bán {s} {c} theo NV'])
            return q + duoi, {**qa, 'by': 'nv', 'sp': s, 'spd': sdung, 'ten_chi_so': 'Số KH mua', 'so': 'kh'}
        if loai == 'don':
            q = r.choice([f'{c} bao nhiêu đơn hàng theo NV', f'số đơn theo NV {c}', f'{c} {r.choice(AI)} nhiều đơn nhất', f'{c} {ten} lên được bao nhiêu đơn', f'số đơn của {ten} {c}'])
            return q + duoi, {**qa, 'nv': n if ten in q else None, 'ten_chi_so': 'Số đơn', 'so': 'od'}
        if loai == 'nhom':
            g, nn = r.choice([('nhãn nào', 'nhãn hàng'), ('ngành hàng nào', 'ngành hàng'), ('sản phẩm nào', 'nhóm SP'), ('SP nào', 'nhóm SP')])
            q = r.choice([f'{c} {g} bán {nhat}', f'{g} bán {nhat} {c}', f'{c} {ten} bán {g} {nhat}'])
            return q + duoi, {**qa, 'theo': nn, 'nv': n if ten in q else None, 'chieu': cao, 'so': None}
        if loai == 'nv':
            q = r.choice([ten, f'{ten} {c}', f'kết quả của {ten} {c}', f'{ten} {c} sao rồi', f'tình hình {ten} {c}'])
            return q, {'k': ['anh', 'bc'], 'loai': loai, 'ngay': ngay if c and c in q else None, 'nv': n, 'code': ['SUMMARY'], 'so': None}
        if loai == 'makh':
            k = r.choice(self.doi.j['kh'])
            q = r.choice([k['c'], f'KH {k["c"]}', f'mã kh {k["c"]}', f'xem {k["c"]} đi em', f'{k["c"]} tháng này mua gì rồi', f'khách {k["c"]} hôm nay mua gì'])
            return q, {'k': 'anh', 'loai': loai, 'co_cap': k['c'], 'so': None, 'ngay': self.today if 'hôm nay' in q else None}
        if loai == 'tenkh':
            k = r.choice([k for k in self.doi.j['kh'] if len((k.get('n') or '').split()) >= 3])
            k = {**k, 'n': ' '.join(k['n'].split())}
            return r.choice([f"kh {k['n']}", f"KH {k['n']}", f"khách {k['n']}", f"tìm kh {k['n']}"]), {'k': ['anh', 'chu'], 'loai': loai, 'co_cap': k['n'], 'co': [k['n']], 'so': None}
        if loai == 'bc_thang':
            code = r.choice([x for x in BC if x in self.codes and x not in ('DISPLAY', 'TURNOVER', 'SUP_TLX', 'SUP_HPC', 'SUP_MEAT', 'SUP_GV', 'SUP_BIA', 'SUP_PL', 'SUP_TB')])
            q = r.choice(['{b} tháng trước', '{b} tháng 11', 'kết quả {b} T11', '{b} tháng rồi sao', '{b} của {n} tháng trước']).format(b=BC[code][0], n=ten)
            return q, {'k': 'bc', 'loai': loai, 'code': [code], 'ngay': dt.date(2026, 11, 30), 'nv': n if ten in q else None}
        if loai == 'la':
            return r.choice(LA), {'k': 'chu', 'loai': loai, 'co': ['Dạ em chưa hiểu']}
        if loai == 'camon':
            return r.choice(CAM_ON), {'k': 'chu', 'loai': loai, 'co': ['Dạ Anh!']}
        if loai == 'so_sanh':
            q = r.choice([f'DS {s} theo NV tháng này so T11', f'{s} tháng này so với tháng trước', f'doanh số {s} T11 so T10', f'{ten} bán {s} tháng này so tháng trước', f'doanh số {ten} T12 so T11'])
            return q + duoi, {**qa, 'ngay': None, 'nv': n if ten in q else None, 'sp': s if s in q else None, 'spd': sdung if s in q else None, 'co_ten': ' so T1', 'so': None}
        if loai == 'tb':
            q = r.choice(['trưng bày theo NV', 'kết quả trưng bày theo NV', 'KH nào chưa chụp ảnh trưng bày', f'KH chưa chụp trưng bày của {ten}', 'trưng bày theo chương trình', f'{ten} còn bao nhiêu khách chưa chụp ảnh trưng bày', 'ai chụp trưng bày thấp nhất',
                          'KH trưng bày Omachi chưa đủ 6 bộ ảnh', f'trưng bày {ten} sao rồi', 'trưng bày gia vị theo NV'])
            return q + duoi, {**qa, 'ngay': None, 'nv': n if ten in q else None, 'ten_chi_so': 'Trưng bày', 'so': None, 'khong': ['DISPLAY']}
        if loai == 'nhieu':
            a, b = r.sample([x for x in BC if x in self.codes and x in ('COMBO', 'LPPC', 'PC_ON', 'VISIT', 'ASO_FOCUS', 'MBS_BRAND', 'NEW_OUTLET_ON', 'PC_BT', 'ASO_ALL', 'TURNOVER')], 2)
            ba, bb = BC[a][0], BC[b][0]
            q = r.choice([f'gửi {ba} và {bb} {c}', f'{ba}, {bb} {c}', f'{c} {ba} với {bb} sao rồi', f'cho anh xem {ba} + {bb} {c}'])
            return q, {'k': 'nhieu', 'loai': loai, 'code': [a, b], 'ngay': ngay}
        if loai == 'so':
            rep = r.choice([x for x in self.doi.plan['reports'] if re.match(r'\d+\.', x['name'])])
            so_ = rep['name'].split('.')[0]
            q = r.choice([so_, f'báo cáo {so_}', f'bc {so_}', f'số {so_}', f'{so_} {c}', f'báo cáo số {so_}', f'{so_} của {ten}'])
            return q, {'k': ['bc', 'mau'], 'loai': loai, 'code': [rep['code']], 'ngay': ngay if c and c in q else None, 'nv': n if ten in q else None}
        raise AssertionError(loai)


# ---------------- chấm ----------------
def cham(e, kq, doi, cau):
    """→ danh sách lỗi."""
    loi = []
    if not kq:
        return ['bot không trả lời gì']
    today, plan = dt.date.today(), doi.plan
    if e['k'] == 'nhieu':
        if e['ngay'] and e['ngay'].isoformat() > plan['data_max_date']:
            return [] if all(x['k'] != 'chu' or 'chưa có số' in x['text'] for x in kq) else ['sai lời']
        co = set()
        for x in kq:
            co |= {x.get('code')} | {{'COMBO': 'COMBO', 'ASO': 'ASO_FOCUS', 'HV': 'MBS_BRAND'}.get(m) for m in x.get('mau') or []}
        return [f'thiếu báo cáo {c}' for c in e['code'] if c not in co]
    x = kq[0]
    if e.get('ngay') and e['ngay'].isoformat() > plan['data_max_date'] and (x['k'] == 'mau' or x['k'] == 'chu' and re.search('chưa có (số|data)', x['text'])):
        return []  # hôm nay chưa có đơn → nói chưa có số / lấy ngày gần nhất
    if 'DISPLAY' in e.get('code', []) and x['k'] == 'anh' and 'Trưng bày' in x['title']:  # trưng bày: ô 🔍 trả lời được, gọn hơn
        return loi if not e.get('nv') or e['nv'] in x['title'] else ['mất tên NV: ' + x['title']]
    ks = e['k'] if isinstance(e['k'], list) else [e['k']]
    if x['k'] == 'chu' and re.search('^Dạ chưa có số|chưa ghi nhận số|vẫn còn trống', x['text']) and e.get('so') and e.get('spd'):
        v = sum(doi.ds_nv(e['spd'], e.get('ngay')).get(n, 0) for n in ([e['nv']] if e.get('nv') else doi.ds_nv(e['spd'], e.get('ngay'))))
        return [] if v < .05 else [f'nói chưa có số nhưng có {v:.1f} tr']
    if x['k'] == 'chu' and e['loai'] == 'makh' and e['co_cap'] in x['text']:
        return []
    if x['k'] == 'chu' and re.search('^Dạ chưa có số|chưa ghi nhận số|vẫn còn trống', x['text']) and e['loai'] == 'don' and e.get('nv'):
        return [] if not doi.don_ngay(e['ngay'])[3].get(e['nv']) else ['nói chưa có đơn nhưng có']
    if x['k'] == 'chu' and re.match('📊|Dạ, danh sách', x['text']) and 'KH' in x['text'] and e['loai'] in ('chua', 'rot', 'tb'):
        return []
    if x['k'] not in ks:
        return [f'ra {x["k"]} thay vì {"/".join(ks)}: {(x.get("title") or x.get("text") or str(x))[:110]}']
    if len(kq) > 1:
        loi.append(f'trả lời {len(kq)} lần')
    if x['k'] == 'chu':
        return loi + ([] if any(c in x['text'] for c in e['co']) else ['sai lời: ' + x['text'][:110]])
    if x['k'] == 'mau':
        mm = {'COMBO': 'COMBO', 'ASO': 'ASO_FOCUS', 'HV': 'MBS_BRAND'}.get(x['mau'][0]) if len(x['mau']) == 1 else None
        if mm not in e.get('code', []):
            loi.append(f'sai báo cáo: mẫu {x["mau"]}')
        if e.get('nv'):
            loi.append('mất tên NV')
        w = {today: 'nay', today - dt.timedelta(days=1): 'qua', None: 'nay'}.get(e.get('ngay'))
        if x['mode'] != w:
            loi.append(f'sai ngày: {x["mode"]}')
        return loi
    if x['k'] == 'bc':
        if x['code'] not in (e['code'] if isinstance(e.get('code'), list) else [e.get('code')]):
            loi.append(f'sai báo cáo: {x["code"]}')
        if x['nv'] != e.get('nv'):
            loi.append(f'sai NV: {x["nv"]}')
        w = e['ngay'].isoformat() if e.get('ngay') else None
        if w and x['day'] != w and x['code'] != 'WEEKLY_PREVIEW' or not w and x['day'] not in (plan['default_date'], plan['data_max_date']):
            loi.append(f'sai ngày: {x["day"]}')
        return loi
    ten = ' '.join(x['title'].split())
    if e.get('co_cap'):
        return loi + ([] if e['co_cap'] in x['cap'] or e['co_cap'] in ten else ['sai KH: ' + ten])
    if e['loai'] == 'nv':
        if e['nv'] not in ten:
            loi.append('sai NV: ' + ten)
        if e.get('ngay') and f"{e['ngay']:%d/%m}" not in ten:
            loi.append('mất ngày: ' + ten)
        return loi
    if e.get('nv') and e['nv'] not in ten:
        loi.append('mất tên NV: ' + ten)
    if not e.get('nv') and 'NV ' in re.sub('theo NV', '', ten):
        loi.append('tự thêm NV: ' + ten)
    if e.get('sp'):
        sp = ten.split(' · ')[1] if ' · ' in ten else ''
        sp = e['spd'] if e['spd'] and query.norm(sp) == query.norm(e['spd']) else sp
        g = {gr[0] for gr in doi.grp if query.norm(e['spd'] or e['sp']) in (query.norm(gr[0]), query.norm(gr[1]), query.norm(gr[2])) or not e['spd'] and query.norm(e['sp']) in query.norm(gr[0])}
        catvn = {v: k for k, v in doi.j['qa']['catvn'].items()}
        if sp == e['spd']:
            pass
        elif query.norm(catvn.get(sp, sp)) not in (query.norm(e['spd'] or ''), query.norm(e['sp'])) and not g:
            loi.append('sai SP: ' + ten)
        elif query.norm(catvn.get(sp, sp)) not in (query.norm(e['spd'] or e['sp']), query.norm(e['sp'])) and not (not e['spd'] and query.norm(e['sp']) in query.norm(sp)):
            loi.append('sai SP: ' + ten)
    if e.get('ten_chi_so') and e['ten_chi_so'] not in ten and not (e['ten_chi_so'] == '% TH Chỉ tiêu' and x['cap'].count('%') > 2):
        loi.append('sai chỉ số: ' + ten)
    if e.get('so') == 'ds' and not re.search('Doanh số|% TH', ten):
        loi.append('sai chỉ số: ' + ten)
    if e.get('co_ten') and e['co_ten'] not in ten:
        loi.append('không so sánh: ' + ten)
    if e.get('theo') and 'theo ' + e['theo'] not in ten:
        loi.append('sai cách nhóm: ' + ten)
    if '(top' in ten and 'top' not in cau.lower():
        loi.append('tự cắt top: ' + ten)
    if e.get('by') == 'nv' and 'theo NV' not in ten:
        loi.append('sai cách nhóm: ' + ten)
    lab = f"{e['ngay']:%d/%m}" if e.get('ngay') else 'T12 MTD' if not e.get('co_ten') and e['loai'] != 'tb' else ''
    if lab and lab.replace('T12', f'T{plan["month"]}') not in ten and not (not e.get('ngay') and 'MTD' in ten):
        loi.append(f'sai ngày (cần {lab}): {ten}')
    if loi:
        return loi
    t = bang(x)
    if not t:
        if e.get('so') in ('ds', 'pct') and not e.get('nv'):
            loi.append('không có bảng: ' + x['cap'][:120])
        return loi
    h = [str(c.get('x') or '') for c in t['h'][0]]
    rows = dong(t)
    than = [r for r in rows if r[0]]
    # số khớp
    if e.get('so') in ('ds', 'pct') and 'theo NV' in ten:
        i = next(i for i, c in enumerate(h) if c.startswith('DS'))
        dung = doi.ds_nv((e.get('spd') if e.get('sp') else None), e.get('ngay')) if not e.get('sp') or e.get('spd') else None
        if 'MTD' in ten and x.get('sub') and plan['data_max_date'][8:] + '/' in x['sub'].split('•')[0] and plan['data_max_date'] != plan['default_date']:
            dung = None  # 'đến nay': tính tới hôm nay, không so với số hôm qua
        if dung is not None:
            for r in than:
                w = dung.get(r[1] if r[1] != '(chưa gán NV)' else '', 0)
                if abs(so(r[i]) - w) > .051:
                    loi.append(f'SAI SỐ {r[1]}: bot {r[i]} / đúng {w:.2f} [{ten}]')
            sot = [n for n, v in dung.items() if n and v > .05 and n not in {r[1] for r in than}]
            if sot and 'top' not in ten:
                loi.append(f'sót NV {sot} [{ten}]')
            if e.get('chieu') and 'TỔNG' in ' '.join(rows[-1]):
                xs = sorted(((v, n) for n, v in dung.items() if n), reverse=e['chieu'] == 'cao')
                if 'Doanh số' in ten and not any(w in query.norm(cau) for w in ('te nhat', 'kem nhat', 'yeu nhat')) and xs and xs[0][1] not in x['cap'] and not (e['chieu'] == 'thấp' and re.search(r': 0,0 tr', x['cap'])) and sum(abs(v - xs[0][0]) < .05 for v, _ in xs) < 2:
                    loi.append(f'lời nhắn thiếu người {e["chieu"]} nhất ({xs[0][1]})')
    # xếp % thấp → cao
    for t in x['items']:
        if t['t'] != 'tbl' or len(t.get('h') or []) != 1:
            continue
        h = [str(c.get('x') or '') for c in t['h'][0]]
        i = next((i for i, c in enumerate(h) if c == '% TH'), None)
        if i is not None and h[1] != 'Tháng':
            v = [so(r[i]) for r in dong(t) if r[0] and r[i] != '–']
            if v != sorted(v):
                loi.append('chưa xếp % thấp → cao')
    return loi


def hoi(z, data, q, noi=False):
    KQ.clear()
    NOI.clear()
    try:
        (bot.tra_loi if noi else bot.answer)(z, data, 'me', q)
    except Exception:  # noqa: BLE001
        return None, traceback.format_exc()[-700:]
    return [dict(x) for x in KQ], None


def noi_chuyen(z, data, s, q, e):
    """Hỏi tiếp theo câu q: đổi ngày / đổi NV / chê sai rồi nói lại. → (câu hỏi tiếp, mong đợi mới) | None."""
    r = s.r
    if e['loai'] not in ('sp_ai', 'sp_tong', 'sp_nv', 'ai', 'pct', 'bc', 'bc_nv', 'ds_nv'):
        return None
    kieu = r.choice(['ngay', 'ngay', 'nv', 'sp', 'che_ngay', 'che_hoi', 'che_moi'])
    c = r.choice(['hôm nay', 'hôm qua', f'{r.choice(s.ngay):%d/%m}'])
    d = s.today - dt.timedelta(days={'hôm nay': 0, 'hôm qua': 1}.get(c, 0)) if not c[0].isdigit() else next(x for x in s.ngay if f'{x:%d/%m}' == c)
    if kieu == 'ngay':
        return [r.choice([f'còn {c}?', c, f'thế còn {c} thì sao', f'{c} thì sao em'])], {**e, 'ngay': d}
    if kieu == 'che_ngay':
        return [r.choice([f'sai rồi, anh hỏi {c} mà', f'không đúng em ơi, {c} chứ', f'nhầm rồi em, anh cần {c}'])], {**e, 'ngay': d}
    if kieu == 'che_hoi':
        return [r.choice(['sai rồi em', 'em gửi sai rồi', 'gửi sai ngày rồi em', 'không phải cái này', 'trả lời sai rồi', 'sai kết quả rồi bro']), r.choice([c, f'anh hỏi {c}', f'{c} nha em'])], {**e, 'ngay': d}
    if kieu == 'nv' and e['loai'] in ('sp_nv', 'ds_nv', 'bc_nv'):
        n = r.choice([x for x in s.nv if s.goi[x]])
        return [r.choice([f'còn {s.ten(n)}?', f'của {s.ten(n)}', f'thế còn {s.ten(n)} thì sao'])], {**e, 'nv': n}
    if kieu == 'sp' and e.get('sp'):
        x, xd = s.sp()
        return [r.choice([f'còn {x}?', f'thế còn {x} thì sao', f'vậy còn {x}'])], {**e, 'sp': x, 'spd': xd, 'chieu': None}
    if kieu == 'che_moi':
        x, xd = s.sp()
        return [r.choice([f'sai rồi, anh hỏi doanh số {x} {c}', f'em hiểu sai rồi, ý anh là doanh số {x} {c}', f'không phải, anh muốn xem doanh số {x} {c}'])], {'k': 'anh', 'loai': 'sp_tong', 'ngay': d, 'by': 'nv', 'sp': x, 'spd': xd, 'so': 'ds'}
    return None


def cham_loi(noi):
    """Cách xưng hô: luôn Dạ / Anh / em, không bro / tao / mày, không lộ chữ máy."""
    loi = []
    for t in noi:
        dau = t.split('\n')[0]
        if re.match(r'Trang \d', t):
            continue
        if not t.startswith('Dạ') or 'Anh' not in t:
            loi.append('lời không mềm: ' + dau[:90])
        if re.search(r'(?<!\w)(bro|tao|mày)(?!\w)', re.sub('“.*?”', '', t), re.I) or re.search(r'\{|None|nan', dau):
            loi.append('lời sai xưng hô / lộ chữ máy: ' + dau[:90])
    return loi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=400)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--phut', type=float, default=1e9)
    ap.add_argument('--out', default='')
    ap.add_argument('--loai', default='')
    ap.add_argument('--noi', action='store_true', help='thử cả cách nói chuyện: hỏi nối tiếp, chê sai, xưng hô')
    ap.add_argument('--go-sai', action='store_true', help='câu nào cũng gõ lệch 1 phím')
    a = ap.parse_args()
    data, z = bot.Data(), Z()
    data.refresh = lambda force=False: None
    gia()
    plan = data.plan(f'Thang{dt.date.today().month:02d}')
    doi = Doi(data, plan)
    s = Sinh(doi, random.Random(a.seed))
    dem, sai, t0, da = collections.Counter(), collections.Counter(), time.time(), set()
    out = open(a.out, 'a', encoding='utf-8') if a.out else None
    while sum(dem.values()) < a.n and time.time() - t0 < a.phut * 60:
        q, e = s.mot()
        q = s.bien(q) if e['loai'] not in ('camon', 'makh', 'tenkh') else q
        if a.go_sai:
            q = s.go_sai(q) if e['loai'] in ('sp_ai', 'sp_nv', 'bc', 'bc_ai', 'bc_nv', 'ai', 'pct', 'ds_nv') else None
            if not q:
                continue
        if q in da or a.loai and e['loai'] not in a.loai.split(','):
            continue
        da.add(q)
        t = time.time()
        bot.NHO.clear()
        kq, err = hoi(z, data, q, a.noi)
        loi = ['LỖI CHƯƠNG TRÌNH ' + err] if err else cham(e, kq, doi, q)
        if a.noi and not loi:
            loi = cham_loi(NOI)
            tiep = noi_chuyen(z, data, s, q, e)
            if tiep and not loi:
                for c in tiep[0]:
                    kq, err = hoi(z, data, c, True)
                    loi += ['LỖI CHƯƠNG TRÌNH ' + err] if err else cham_loi(NOI)
                    if c != tiep[0][-1] and not ('xin lỗi' in NOI[-1] and 'Anh chỉ giúp em' in NOI[-1]):
                        loi.append('không xin lỗi / hỏi lại: ' + NOI[-1][:80])
                loi += cham(tiep[1], kq, doi, q) if not err else []
                q += '  ▸  ' + '  ▸  '.join(tiep[0])
        dem[e['loai']] += 1
        if loi:
            sai[e['loai']] += 1
            print(f"✗ [{e['loai']}] {q}\n    → " + '\n    → '.join(loi[:4]), flush=True)
        if out:
            out.write(json.dumps({'q': q, 'loai': e['loai'], 'mong': {k: str(v) for k, v in e.items()}, 'loi': loi, 's': round(time.time() - t, 1)}, ensure_ascii=False) + '\n')
            out.flush()
    print('\n' + '\n'.join(f'{k}: {v - sai[k]}/{v} đúng' for k, v in dem.items()))
    print(f'TỔNG {sum(dem.values()) - sum(sai.values())}/{sum(dem.values())} đúng, {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
