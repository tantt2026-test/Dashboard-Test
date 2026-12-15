"""Câu hỏi của riêng 1 ngày ("nay", "hôm qua", "12/12"): tách ngày khỏi câu hỏi + dựng data tìm kiếm CHỈ có đơn của ngày đó (không cộng dồn)."""
import datetime as dt
import os
import re

THU = {0: {'2', '25'}, 1: {'3', '36'}, 2: {'4', '47'}, 3: {'5', '25'}, 4: {'6', '36'}, 5: {'7', '47'}}  # thứ VT như App.py
_W = r'(?<![\w/])(?:{})(?![\w/])'
_LUY_KE = re.compile(_W.format(r'tháng|thang|t\d{1,2}|mtd|lũy kế|luỹ kế|luy ke|cộng dồn|cong don|từ đầu|tu dau|(?<!cáo )(?<!cao )tuần|(?<!cáo )(?<!cao )tuan|đến nay|den nay|tới nay|toi nay'
                               r'|tới giờ|toi gio|đến giờ|den gio|bây giờ|bay gio|hiện tại|hien tai|hiện giờ|hien gio|mới nhất|moi nhat|lâu nay|xưa nay|năm nay'), re.I)
_NGAY = [(0, r'(?:(?<!tiêu )(?<!tieu )(?:ngày|ngay) )?(?:hôm|hom|bữa|bua) nay|(?<!tiêu )ngày nay|(?<!tieu )ngay nay|(?:trong|trong cái) ngày|trong ngay|(?:sáng|sang|trưa|trua|chiều|chieu|tối|toi) nay|nay'),
         (1, r'(?:(?<!tiêu )(?<!tieu )(?:ngày|ngay) )?(?:hôm|hom|bữa|bua) qua'), (2, r'(?:hôm|hom|bữa|bua) (?:kia|trước|truoc)')]
_DATE = re.compile(r'(?:(?<!\w)(?:hôm|hom|bữa|bua)\s+)?(?:(?<!\w)(?<!tiêu )(?<!tieu )(?:ngày|ngay)\s+)?(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])', re.I)
_D = re.compile(r'(?<!\w)(?:hôm |hom )?(?:ngày|ngay|hôm|hom)\s+(\d{1,2})(?![\d/])', re.I)


def luy_ke(text):
    return bool(_LUY_KE.search(text))


def tach(text, today):
    """→ (câu đã bỏ chữ chỉ ngày, ngày | None). 'nay ai bán…' → hôm nay; 'tháng này', 'đến nay'… → None (luỹ kế như app).
    'hôm nay so hôm qua' → ngày gần nhất, giữ ý so sánh."""
    if luy_ke(text):
        return text, None
    days, t = [], text

    def so(m):
        y = int(m[3]) if m[3] else today.year
        d = dt.date(y + 2000 if y < 100 else y, int(m[2]), int(m[1]))
        days.append(d if m[3] or d <= today else d.replace(year=d.year - 1))
        return ' '
    try:
        t = _DATE.sub(so, t)
        t = _D.sub(lambda m: (days.append(today.replace(day=int(m[1]))), ' ')[1], t)
    except ValueError:
        return text, None
    for k, w in _NGAY:
        t, n = re.subn(_W.format(w), ' ', t, flags=re.I)
        if n:
            days.append(today - dt.timedelta(days=k))
    if not days:
        return text, None
    t = re.sub(r'\s+', ' ', t).strip(' ,.-')
    if len(set(days)) > 1 and not re.search(r'so sánh|so sanh', t, re.I):
        t += ' so sánh'
    return t, max(days)


def them_ct(base, ns, root, mk, year):
    """Thêm chỉ tiêu từng NV theo nhóm SP (file TARGETACTUAL BY STD SKU) vào data tìm kiếm: nv['gt'] = {chỉ số nhóm: [chỉ tiêu các tháng]},
    nghìn đồng, khớp tổng chỉ tiêu ngành của App."""
    cwd = os.getcwd()
    os.chdir(root)
    try:
        f = ns['_load_perf_sku_data_m'](mk)
    finally:
        os.chdir(cwd)
    grp, ml = base['qa']['grp'], base['ml']
    gi = {g[0]: i for i, g in enumerate(grp)}
    thang = {f'{int(re.search(r"T(\d+)", m)[1]):02d}/{year}': i for i, m in enumerate(ml)}
    nv = {n['n']: n for n in base['nv']}
    chu = lambda x: ' '.join(x.split()) if isinstance(x, str) else ''  # noqa: E731
    raw, tong = {}, {}
    for m, n, g, b, c, t in zip(f['MONTH'], f['SM NAME'], f['KPI_OBJ_CATLOG'], f['BRAND'], f['SUB DIV'], f['TARGET SO']):
        i, n, g, c = thang.get(str(m).strip()), chu(n), chu(g), chu(c)
        try:
            t = float(t) / 1000
        except (TypeError, ValueError):
            continue
        if i is None or n not in nv or not g or not t > 0:
            continue
        if g not in gi:
            gi[g] = len(grp)
            grp.append([g, chu(b), c])
        raw[n, gi[g], c, i] = raw.get((n, gi[g], c, i), 0) + t
        tong[n, c, i] = tong.get((n, c, i), 0) + t
    for (n, g, c, i), t in raw.items():
        ct = (nv[n].get('cat') or {}).get(c, {}).get('t')
        k = ct[i] / tong[n, c, i] if ct and ct[i] else 1
        nv[n].setdefault('gt', {}).setdefault(str(g), [0] * len(ml))[i] += t * k
    return base


def data_ngay(base, ns, day, den):
    """base: data tìm kiếm của app (lấy KH, NV, SP, chỉ tiêu). → cùng khuôn, nhưng 'các tháng' = [ngày có đơn liền trước, ngày hỏi].
    Doanh số tính cho NV bán đơn đó; chỉ tiêu ngày = chỉ tiêu tháng ÷ den ngày làm việc."""
    df = ns['df']
    truoc = [d for d in set(df['date'].dropna()) if d < day and d.month == day.month]
    ds = [max(truoc) if truoc else day - dt.timedelta(days=1), day]
    grp = [list(g) for g in base['qa']['grp']]
    gi = {g[0]: i for i, g in enumerate(grp)}
    khs, nvs, ten = {}, {}, {}
    for i, d in enumerate(ds):
        r = ns['_rpt_mtd'](df[df['date'] == d], d)
        for o, on, nv, cat, g, od, v in zip(r['o'], r['on'], r['nv'], r['cat'], r['g'], r['od'], r['v']):
            on, nv, cat, g, od = (' '.join(x.split()) if isinstance(x, str) and x != 'nan' else '' for x in (on, nv, cat, g, od))
            v = float(v) / 1000
            if not o or v != v:
                continue
            if g and g not in gi:
                gi[g] = len(grp)
                grp.append([g, '', cat])
            ten.setdefault(o, on)
            k = khs.setdefault((o, nv), {'a': [0, 0], 'od': [set(), set()], 'g': {}})
            k['a'][i] += v
            if od:
                k['od'][i].add(od)
            if g:
                k['g'].setdefault(str(gi[g]), [0, 0])[i] += v
            n = nvs.setdefault(nv, {'a': [0, 0], 'cat': {}})
            n['a'][i] += v
            if cat:
                n['cat'].setdefault(cat, [0, 0])[i] += v
    by = {}
    for (o, nv), k in khs.items():
        by.setdefault(o, []).append({'nv': nv, 'a': k['a'], 'od': [len(x) for x in k['od']], 'g': k['g']})
    thu, kh = THU.get(day.weekday(), set()), []
    for x in base['kh']:
        goc = {'c': x['c'], 'n': x.get('n', ''), 'nv': x.get('nv', ''), 'mcp': int(x.get('mcp') == 1 and str(x.get('th')) in thu), 'a': [0, 0], 'od': [0, 0], 'g': {}}
        kh += [{**goc, **y, 'mcp': goc['mcp'] if j == 0 else 0} for j, y in enumerate(by.pop(x['c'], [{}]))]
    for o, ys in by.items():
        kh += [{'c': o, 'n': ten.get(o, ''), 'mcp': 0, **y} for y in ys]
    nv = []
    for e in base['nv']:
        x = nvs.pop(e['n'], {'a': [0, 0], 'cat': {}})
        ct = lambda v: [(v or [0])[-1] / den] * 2  # noqa: E731
        cats = {c: {'a': x['cat'].get(c, [0, 0]), 't': ct((e.get('cat') or {}).get(c, {}).get('t'))} for c in {**(e.get('cat') or {}), **x['cat']}}
        nv.append({'n': e['n'], 'a': x['a'], 't': ct(e.get('t')), 'cat': cats, 'gt': {g: ct(v) for g, v in (e.get('gt') or {}).items()}})
    nv += [{'n': n, 'a': x['a'], 't': [0, 0], 'cat': {c: {'a': v, 't': [0, 0]} for c, v in x['cat'].items()}} for n, x in nvs.items() if n]
    return {**base, 'tg': 100, 'ml': [f'{d:%d/%m}' for d in ds], 'kh': kh, 'nv': nv, 'qa': {**base['qa'], 'grp': grp}, 'asof': f'{day:%d/%m/%Y}'}


def sua_chu(x, day, den):
    """Lời ghi chú của app nói về 'tháng' → nói về ngày."""
    if isinstance(x, list):
        return [sua_chu(v, day, den) for v in x]
    if isinstance(x, dict):
        return {k: sua_chu(v, day, den) for k, v in x.items()}
    if not isinstance(x, str) or len(x) < 12:
        return x
    n = f'{day:%d/%m}'
    x = x.replace('± so cùng kỳ*', '±')
    x = re.sub(r'Nguồn: data đơn hàng \(.*?\), KH tính cho NV đang phụ trách\.', f'Nguồn: đơn hàng ngày {n} (bỏ đơn hủy), tính cho NV bán đơn đó. DS sau chiết khấu (báo cáo Turnover tính trước chiết khấu).', x)
    x = x.replace('Chỉ tiêu: file TARGETACTUAL theo NV × nhóm SP.', f'Chỉ tiêu ngày = chỉ tiêu tháng theo nhóm SP ÷ {den} ngày làm việc.')
    x = re.sub(r'Nguồn: báo cáo Performance \(.*?\)\.', f'Nguồn: đơn hàng ngày {n} (bỏ đơn hủy), DS sau chiết khấu. Chỉ tiêu ngày = chỉ tiêu tháng ÷ {den} ngày làm việc.', x)
    x = re.sub(r' ?\*Tháng này tính tới.*$', '', x)
    x = re.sub(r'^DS: triệu đồng\. Tháng .*$', 'DS: triệu đồng, sau chiết khấu (báo cáo Turnover tính trước chiết khấu).', x)
    x = x.replace('KH (trong MCP) chưa mua', f'KH tuyến ngày {n} chưa mua')
    return x.replace('(kỳ trước có mua, kỳ này chưa)', '(ngày trước có mua, ngày này chưa)')
