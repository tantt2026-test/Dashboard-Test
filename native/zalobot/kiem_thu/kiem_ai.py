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
import query  # noqa: E402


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
        ('Gợi ý cho Anh theo Danh Sách 15 Nhân Viên, mỗi bạn cần cải thiện KPI nào em?', [*[co(n) for n in plan['nv']], ('không nói ngành hàng', lambda s, z: not re.search('Seasoning|Home Care|Refreshment', s))]),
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
    z0, dung, n, i = None, 0, 0, -1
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
        n += 1
        dung += not loi
        print(('✓' if not loi else '✗'), f'[{i}] {q}  ({time.time() - t:.0f}s, {z.anh} ảnh)', ('\n   → ' + '; '.join(loi)) if loi else '', '\n      ' + s.replace('\n', '\n      ')[:1500 if loi else 700], flush=True)
    print(f'AI: {dung}/{n} đúng')


if __name__ == '__main__':
    main()
