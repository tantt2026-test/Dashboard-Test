"""8 KPI tính lương của từng NV: % đạt, lệch so với tiến độ ngày bán (timegone) và so với cả team → ai cần cải thiện KPI nào.
Tân chốt 15/12/2026: 'KPI' = chỉ số tính lương thưởng (không phải % theo ngành hàng Performance); 'cần cải thiện' = dưới timegone hoặc thấp hơn team.
Số lấy nguyên từ báo cáo 1–8 của App.py. LPPC, LPPC Meat là số bình quân → so với mốc tháng, không so timegone."""
import datetime as dt
import re

import mau

KPI = [('TURNOVER', 'Doanh số'), ('PC_BT', 'PC BT'), ('LPPC', 'LPPC'), ('ASO_ALL', 'ASO ALL'), ('ASO_FOCUS', 'Trận Xanh'), ('ASO_FOCUS_2', 'Trận Vàng'),
       ('PC_ON', 'PC ON'), ('LPPC_MEAT', 'LPPC Meat')]
BQ = ('LPPC', 'LPPC_MEAT')


def _so(s, le):
    return float(re.sub(r'[^\d.\-]', '', s.replace(',', '.')) or 0) if le else mau.num(s)


def _bang(items, code):
    """→ ({tên NV: (chỉ tiêu, MTD, %)}, (chỉ tiêu, MTD, %) cả team)."""
    for t in mau.tables(items):
        rows = [[str(c.get('x') or '').strip() for c in r] for r in t['b']]
        if str(t['h'][0][1].get('x') or '').startswith('Tên') and rows and len(rows[0]) >= 6:
            ra, doi = {}, None
            for r in rows:
                ct, th, p = _so(r[2], code in BQ), _so(r[4], code in BQ), mau.pct(r[5])
                if ct and abs(th / ct * 100 - p) > .6:  # App.py đổi thứ tự cột → báo lỗi, không đoán
                    raise RuntimeError(f'Bảng {code} đổi cột')
                if r[0].isdigit():
                    ra[r[1]] = (ct, th, p)
                elif re.search('total|tổng', r[1], re.I):
                    doi = (ct, th, p)
            if ra and doi:
                return ra, doi
    raise RuntimeError(f'Không đọc được bảng {code}')


def tinh(data, plan, day=None):
    """→ {'ngay', 'tg', 'qua', 'tong', 'doi': {mã: …}, 'nv': {tên: {mã: {ct, th, p, tg, doi, can}}}, 'luong'}"""
    day = day or plan['data_max_date']
    d, rep = dt.date.fromisoformat(day), {r['code']: r for r in plan['reports']}
    so = {c: _bang(data.report(plan, rep[c], day, None), c) for c, _ in KPI if c in rep}
    ns = data.eng._apps[data.root].ns
    tong, qua = ns['_working_days_in_month'](d.year, d.month), ns['_working_days_in_month'](d.year, d.month, as_of=d)
    tg = qua / tong * 100
    ra = {'ngay': d, 'tg': tg, 'qua': qua, 'tong': tong, 'doi': {c: v[1] for c, v in so.items()}, 'nv': {}, 'luong': dict((ns['get_month_cfg']() or {}).get('salary') or {})}
    for n in plan['nv']:
        for c, (nv, doi) in so.items():
            if n not in nv or not nv[n][0]:
                continue
            ct, th, p = nv[n]
            moc = 100.0 if c in BQ else tg
            ra['nv'].setdefault(n, {})[c] = {'ct': ct, 'th': th, 'p': p, 'tg': p - moc, 'doi': p - doi[2], 'can': p < moc - .05 or p < doi[2] - .05}
    return ra


def _s(c, v):
    return f'{v:.2f}'.replace('.', ',') if c in BQ else f'{v / 1e6:,.1f}'.replace(',', '_').replace('.', ',').replace('_', '.') + ' tr' if c == 'TURNOVER' else mau.vn(v)


def _l(v):
    return f'{v:+.1f}'.replace('.', ',') if abs(v) >= .05 else '0,0'


def can(x):
    """Các KPI cần cải thiện của 1 NV, nặng nhất trước: dưới cả timegone lẫn team, rồi tới lệch nhiều. LPPC xếp theo lệch so với team (mọi bạn đều dưới mốc)."""
    ds = [(c, v) for c, v in x.items() if v['can'] and not (c in BQ and v['doi'] >= -.05)]
    return sorted(ds, key=lambda t: (not (t[1]['tg'] < 0 and t[1]['doi'] < 0), min(t[1]['doi'], t[1]['tg'] if t[0] not in BQ else 0)))


def chu(k, nv=None):
    """Bảng chữ cho AI đọc."""
    ten = dict(KPI)
    con = k['tong'] - k['qua']
    ra = [f"8 KPI TÍNH LƯƠNG, lũy kế tháng tới {k['ngay']:%d/%m/%Y}. Timegone (tiến độ ngày bán) {mau.vp(k['tg'])} ({k['qua']}/{k['tong']} ngày, còn {con} ngày bán).",
          'Cách chấm: KPI số lượng dưới timegone hoặc thấp hơn team = CẦN CẢI THIỆN. LPPC và LPPC Meat là bình quân, so với mốc tháng (cả team đều dưới mốc) nên chỉ nêu khi thấp hơn team.',
          'CẢ TEAM: ' + '; '.join(f"{ten[c]} {_s(c, v[1])}/{_s(c, v[0])} = {mau.vp(v[2])}" for c, v in k['doi'].items())]
    ra.append('XẾP KPI CẢ TEAM THEO % THẤP → CAO (đúng thứ tự, KPI đầu là chậm nhất): ' + ' < '.join(f"{ten[c]} {mau.vp(v[2])}" for c, v in sorted(k['doi'].items(), key=lambda t: t[1][2])))
    if k['luong']:
        ra.append('MỨC LƯƠNG KPI (CV lương tháng này): ' + '; '.join(f'{ten[c]}: {v}' for c, v in k['luong'].items() if c in ten))
    for n, x in sorted(k['nv'].items(), key=lambda t: t[1].get('TURNOVER', {}).get('p', 0)):
        if nv and n not in nv:
            continue
        xau = [c for c, _ in can(x)]
        ra.append(f'\n{n} | cần cải thiện {len(xau)} KPI: ' + (', '.join(ten[c] for c in xau) or 'không có'))
        for c in xau + [c for c in x if c not in xau]:
            v = x[c]
            thieu = max(v['ct'] - v['th'], 0)
            ra.append(f"- {ten[c]}{' [CẦN CẢI THIỆN]' if c in xau else ' [ổn]'}: {_s(c, v['th'])}/{_s(c, v['ct'])} = {mau.vp(v['p'])}"
                      + (f"; so timegone {_l(v['tg'])} điểm" if c not in BQ else '') + f"; so team {_l(v['doi'])} điểm"
                      + (f'; còn thiếu {_s(c, thieu)}' + (f', cần {_s(c, thieu / con) if c == "TURNOVER" else f"{thieu / con:.1f}".replace(".", ",")}/ngày' if c not in BQ and con else '') if thieu else ''))
    return '\n'.join(ra)


def items(k, nv=None):
    """Bảng ảnh: mỗi NV 1 dòng, 8 KPI tô màu, cột cuối nêu KPI cần cải thiện."""
    ten, codes = dict(KPI), [c for c, _ in KPI if c in k['doi']]
    o = lambda x, **a: {'x': x, 'al': 'c', **a}  # noqa: E731

    def mauo(c, v):
        if v['p'] >= 100:
            return {'bg': '#e9d8fd', 'fg': '#553c9a'}
        if c in BQ:
            return {'bg': '#fed7d7', 'fg': '#742a2a'} if v['doi'] < -.05 else {}
        return {'bg': '#fed7d7', 'fg': '#742a2a'} if v['tg'] < -.05 else {'bg': '#fefcbf', 'fg': '#744210'} if v['doi'] < -.05 else {'bg': '#c6f6d5', 'fg': '#22543d'}
    b = []
    for i, (n, x) in enumerate(sorted(((n, x) for n, x in k['nv'].items() if not nv or n in nv), key=lambda t: t[1].get('TURNOVER', {}).get('p', 0))):
        xau = can(x)
        b.append([o(str(i + 1)), {'x': n, 'b': 1}] + [o(mau.vp(x[c]['p']), b=1, **mauo(c, x[c])) if c in x else o('–') for c in codes]
                 + [o(str(len(xau)), b=1), {'x': ', '.join(ten[c] for c, _ in xau[:4]) + (f' (+{len(xau) - 4})' if len(xau) > 4 else '') or 'Giữ nhịp'}])
    T = {'bg': '#1b365d', 'fg': '#ffffff', 'b': 1}
    b.append([o('', **T), {'x': 'CẢ TEAM', **T}] + [o(mau.vp(k['doi'][c][2]), **T) for c in codes] + [o('', **T), {'x': '', **T}])
    h = [[o(x, **T) for x in ['STT', 'Tên NVBH', *(ten[c] for c in codes), 'Số KPI cần cải thiện', 'Ưu tiên cải thiện']]]
    return [{'t': 'tbl', 'h': h, 'b': b},
            {'t': 'p', 'r': [{'x': f"% đạt lũy kế tới {k['ngay']:%d/%m} so với chỉ tiêu tháng · Timegone {mau.vp(k['tg'])} ({k['qua']}/{k['tong']} ngày bán). Đỏ: dưới timegone · Vàng: đạt timegone nhưng thấp hơn team · Xanh: ổn · Tím: ≥100%. "
                                   'LPPC, LPPC Meat là bình quân: đỏ khi thấp hơn team.'}]}]
