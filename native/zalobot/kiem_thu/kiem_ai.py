"""Chấm bộ não AI: hỏi câu thật, so người + con số trong câu trả lời với số code tính độc lập. KHÔNG gửi Zalo. Tốn hạn mức Claude (~25 lượt).

  python kiem_ai.py [--tu 0] [--den 99]"""
import argparse
import datetime as dt
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiem_thu as kt  # noqa: E402  (đặt KPI_BOT_HOME tạm)
import ai  # noqa: E402
import bot  # noqa: E402
import luong  # noqa: E402
import mtn  # noqa: E402
import query  # noqa: E402

for _m in (ai, luong, mtn):  # KIEMTHU_LECH=1: giả lập ngày mai
    _m.dt = kt.dt
dt = kt.dt


class Z:
    name = ''

    def __init__(self):
        self.chu, self.anh = [], 0

    def text(self, c, t):
        self.chu.append(t)
        return True

    def typing(self, c):
        pass

    def photo(self, c, p, cap):
        assert os.path.getsize(p) > 5000
        self.anh += 1
        self.chu.append(cap)
        return True

    file = photo


def co_so(s, v, saiso=.06):
    """Câu trả lời có số v (cho phép làm tròn)."""
    ds = {g for m in re.finditer(r'\d+(?:[.,]\d+)*', s) for g in ai._gia(m[0])}
    return any(abs(g - v) <= saiso or g == round(v) for g in ds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tu', type=int, default=0)
    ap.add_argument('--den', type=int, default=999)
    ap.add_argument('--bo', default='')
    a = ap.parse_args()
    data = bot.Data()
    data.refresh = lambda force=False: None
    plan = data.plan(f'Thang{dt.date.today().month:02d}')
    k = luong.tinh(data, plan)
    doi = kt.Doi(data, plan)
    ten = lambda n: n.split()[-1]  # noqa: E731
    co = lambda n: (f'nêu {ten(n)}', lambda s, z: re.search(rf'(?<!\w){ten(n)}(?!\w)', s))  # noqa: E731
    so = lambda v, t='': (f'số {t}{v:.1f}', lambda s, z: co_so(s, v))  # noqa: E731
    anh = ('có ảnh', lambda s, z: z.anh > 0)
    kpi = lambda c, f: f(((x[c]['p'], n) for n, x in k['nv'].items() if c in x))  # noqa: E731
    moi = dt.date.fromisoformat(plan['data_max_date'])
    qua = dt.date.fromisoformat(max(d for d in plan['dates'] if d < plan['data_max_date']))
    lab = f'{moi:%d/%m}'

    def top(sp, d, f=max):
        x = doi.ds_nv(sp, d)
        n = f((n for n in plan['nv']), key=lambda n: x.get(n, 0))
        return n, x.get(n, 0)
    oma, oma_v = top('Omachi', moi)
    cf, cf_v = top('Coffee', qua)
    tong = sum(doi.ds_nv(None, moi).values())
    thom, long_ = k['nv']['Lê Thị Thơm'], k['nv']['Nguyễn Trần Bảo Long']
    xau = kpi('ASO_FOCUS', min)
    H = '---'
    Q = [
        ('Cho Anh bảng tổng hơp tiến độ các KPI lương của team', [anh, so(k['tg'], 'timegone '), so(k['doi']['TURNOVER'][2], 'DS team ')]),
        ('Cho anh biết ai đang có kết quả ASO Trận Xanh tệ nhất', [co(xau[1]), so(xau[0])]),
        ('còn trận vàng?', [co(kpi('ASO_FOCUS_2', min)[1]), so(kpi('ASO_FOCUS_2', min)[0])]),
        H,
        ('Gợi ý cho Anh theo Danh Sách 15 Nhân Viên, mỗi bạn cần cải thiện KPI nào em?', [anh, ('không nói ngành hàng', lambda s, z: not re.search('Seasoning|Home Care|Refreshment', s))]),
        H,
        (f'ngày {lab} ai bán Omachi nhiều nhất', [co(oma), so(oma_v)]),
        (f'{qua:%d/%m} đứa nào bán cà phê ngon nhất', [co(cf), so(cf_v)]),
        (f'doanh số cả team ngày {lab} được bao nhiêu', [so(tong)]),
        H,
        ('so sánh Thơm với Long doanh số tháng này', [co('Lê Thị Thơm'), co('Nguyễn Trần Bảo Long'), so(thom['TURNOVER']['p']), so(long_['TURNOVER']['p'])]),
        ('vậy ai hơn về PC ON', [so(thom['PC_ON']['p']), so(long_['PC_ON']['p'])]),
        H,
        ('LPPC đứa nào bét', [co(kpi('LPPC', min)[1])]),
        ('anh Kỳ còn thiếu bao nhiêu đơn PC BT nữa mới đủ', [so(k['nv']['Ngô Nguyễn Cao Kỳ']['PC_BT']['ct'] - k['nv']['Ngô Nguyễn Cao Kỳ']['PC_BT']['th'])]),
        ('Gửi Mục tiêu ngày của Trâm nha', [anh, co('Nguyễn Thị Bích Trâm')]),
        H,
        ('sai rồi em, anh hỏi hôm qua mà', [('xin lỗi / hỏi lại', lambda s, z: re.search('xin lỗi', s, re.I))]),
        ('cảm ơn em', [('Dạ Anh', lambda s, z: 'Anh' in s and len(s) < 400)]),
        (f'kh {next(x["c"] for x in doi.j["kh"] if x["a"][-1] > 5000)}', [('tên khách thật', lambda s, z: 'KH#' not in s and len(s) > 20)]),
        ('tính giúp anh muốn đạt 100% doanh số tháng thì mỗi ngày còn lại team phải bán bao nhiêu', [so((k['doi']['TURNOVER'][0] - k['doi']['TURNOVER'][1]) / 1e6 / (k['tong'] - k['qua']))]),
        H,
        ('combo hôm nay sao rồi, gửi anh cái bảng', [anh]),
        ('tổng thưởng tháng này anh em được nhiêu rồi', [('có số', lambda s, z: re.search(r'\d', s))]),
        ('em là ai, giỏi gì', [('trả lời', lambda s, z: len(s) > 40)]),
    ]
    ko = ('nói chưa có số', lambda s, z: re.search('chưa có (số|đơn|data)|chưa phát sinh|chưa ghi nhận', s, re.I))
    if a.bo == '2':
        Q = [
            ('e oi ds thom vs tram thag nay ntn', [so(thom['TURNOVER']['p']), so(k['nv']['Nguyễn Thị Bích Trâm']['TURNOVER']['p'])]),
            ('đứa nào bán nhiều ngành cà phê nhất tháng', [co(max(plan['nv'], key=lambda n: doi.ds_nv('Coffee').get(n, 0)))]),
            ('liệt kê giúp anh ai dưới timegone doanh số', [anh]),
            H,
            ('khách nào của Oanh tháng trước mua mà tháng này chưa mua lại, kể 5 khách', [('tên thật', lambda s, z: 'KH#' not in s and len(re.findall(r'\(\d{4,}\)', s)) >= 3)]),
            ('khách thứ 2 đó trước giờ hay mua gì', [('trả lời', lambda s, z: len(s) > 60)]),
            H,
            ('Thơm', [co('Lê Thị Thơm'), so(thom['TURNOVER']['th'] / 1e6)]),
            ('viếng thăm hôm nay sao', [('có số', lambda s, z: re.search(r'\d', s))]),
            ('hội viên đang sao rồi em, nhóm nào đáng lo', [('có số', lambda s, z: re.search(r'\d', s))]),
            ('anh cần họp team sáng mai, soạn giúp anh 5 ý chính có số', [so(k['doi']['TURNOVER'][2])]),
            H,
            ('hiệu suất hôm nay cả team', [('trả lời', lambda s, z: len(s) > 60)]),
            ('LPPC là gì, tính sao', [('giải thích', lambda s, z: re.search('dòng', s))]),
            ('gửi HD bảng KPI lương', [anh]),
        ]
    if a.bo == '3':  # hội viên × nhãn, lọc nhiều điều kiện: đáp án cộng lại từ data gốc, không qua hvnhan / loc
        kho, ct = doi.j, {}
        for x in kho['kh']:
            if x.get('hv'):
                for sp, c, _h, d in x.get('cap') or []:
                    ct[x['c'], sp] = (c, d, x['nv'])
        hs = lambda sp, f: [k for k, v in ct.items() if k[1] == sp and v[0] > 0 and f(v)]  # noqa: E731
        dem = lambda n: (f'{n} KH', lambda s, z: re.search(rf'(?<![\d.,]){n}(?![\d.,]\d)', s))  # noqa: E731
        g = lambda x, b, i=-1: sum(v[i] for q, v in (x.get('g') or {}).items() if kho['qa']['grp'][int(q)][1] == b)  # noqa: E731
        oma = sum(1 for x in kho['kh'] if g(x, 'Omachi') > 0 and g(x, 'Kokomi') <= 0)
        rot = sum(1 for x in kho['kh'] if x['nv'] == 'Danh Hồng Oanh' and g(x, 'Nam Ngư', -2) > 0 and g(x, 'Nam Ngư') <= 0)
        ngung = ('không né', lambda s, z: not re.search('chưa lọc được|App chưa có|chưa có chỉ tiêu|gửi file', s))
        Q = [
            ('Hội viên đã mua nhưng chủ đủ 100% theo Chỉ Tiêu của nhãn hàng Tăng lực 247 nha em', [dem(len(hs(166, lambda v: 0 < v[1] < v[0]))), anh, ngung]),
            ('còn Vinacafe thì sao', [dem(len(hs(80, lambda v: 0 < v[1] < v[0]))), anh, ngung]),
            H,
            ('hội viên nào của Thơm chưa mua 247', [dem(len(hs(166, lambda v: v[1] <= 0 and v[2] == 'Lê Thị Thơm'))), anh]),
            ('HV còn phải nhập thêm 247 từ 20 thùng trở lên', [dem(len(hs(166, lambda v: v[0] - v[1] >= 3840))), anh]),
            H,
            ('có bao nhiêu khách tháng này mua Omachi mà chưa mua Kokomi', [dem(oma)]),
            ('khách của Oanh tháng trước có mua Nam Ngư mà tháng này chưa, liệt kê giúp anh', [dem(rot), anh]),
        ]
    if a.bo == 'mai':
        Q = [
            ('hôm nay ai bán Omachi nhiều nhất', [ko]),
            ('vậy hôm qua thì sao', [co(oma), so(oma_v)]),
            ('sáng nay anh nên nhắc team cái gì', [('có số', lambda s, z: re.search(r'\d', s))]),
            ('mục tiêu ngày hôm nay của cả team', [anh]),
            H,
            ('KPI lương của Lý sao rồi', [so(k['nv']['Huỳnh Tấn Lý']['TURNOVER']['p'])]),
            ('combo hôm nay', [('trả lời', lambda s, z: len(s) > 30)]),
        ]
    tra, goc = {'n': 0}, ai.Luot.goi

    def goi(l, ten, v):
        x = goc(l, ten, v)
        tra['n'] += ten != 'tinh' and '[Mã ' in x
        return x
    ai.Luot.goi = goi
    dung, n, i = 0, 0, -1
    for x in Q:
        i += 1
        if x == H:
            ai.CHUYEN.clear()
            bot.NHO.clear()
            continue
        if not a.tu <= i <= a.den:
            continue
        q, dk = x
        z, t, cu = Z(), time.time(), ai.CHUYEN.get('me')
        tra['n'] = 0
        try:
            bot.tra_loi(z, data, 'me', q)
        except Exception as e:  # noqa: BLE001
            z.chu.append(f'LỖI {type(e).__name__} {e}')
        s = '\n'.join(c for c in z.chu if 'Anh chờ em xíu nha' not in c)
        loi = [nhan for nhan, f in dk if not f(s, z)]
        if ai.CHUYEN.get('me') is cu:
            loi.insert(0, 'KHÔNG PHẢI AI TRẢ LỜI')
        if re.search(r'KH#\d|\*\*|(?<!\w)(bro|mày|tao)(?!\w)', s) or not re.match('Dạ', s):
            loi.append('cách nói / lộ thẻ KH')
        if ai.CHUYEN.get('me') is not cu and tra['n'] and not z.anh:
            loi.append('có số mà không kèm ảnh')
        if len(s) > 560 and not re.search('soạn|gợi ý|giải thích|tính sao', q, re.I):
            loi.append(f'dài {len(s)} ký tự')
        n += 1
        dung += not loi
        print(('✓' if not loi else '✗'), f'[{i}] {q}  ({time.time() - t:.0f}s, {z.anh} ảnh)', ('\n   → ' + '; '.join(loi)) if loi else '', '\n      ' + s.replace('\n', '\n      ')[:1500 if loi else 700], flush=True)
    print(f'AI: {dung}/{n} đúng')


if __name__ == '__main__':
    main()
