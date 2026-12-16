"""Lịch tự gửi báo cáo, đặt bằng tin nhắn: 'hẹn 8:00 t2-t7 1, 18, doanh số Long'. Lưu ở schedule.json cạnh allowed.json."""
import datetime as dt
import re

LATE = 90     # phút: bot vừa bật lại, trễ quá mức này thì bỏ lượt (gửi muộn dễ hiểu nhầm số)
MAX = 30
AI = 'AI: '  # mục lịch là câu nhờ bộ não AI làm, không phải tên báo cáo
DAYS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']
_TIME = re.compile(r'^(\d{1,2})(?::|h|g)(\d{2})?(?:p|ph)?$', re.I)
_DAY = r'(?:t[2-7]|cn)'


def _di(s):
    return DAYS.index(s.upper())


def parse(body):
    """'8:00 18h45 t2-t7 1, 18' → (['08:00','18:45'], [0..5], ['1','18']). Sai → ValueError (câu báo cho người dùng)."""
    toks, times, days = body.replace('–', '-').split(), [], set()
    while toks:
        t = toks[0].strip(',').lower()
        m = _TIME.match(t)
        if m:
            h, mi = int(m[1]), int(m[2] or 0)
            if h > 23 or mi > 59:
                raise ValueError(f'Giờ "{toks[0]}" không hợp lệ.')
            times.append(f'{h:02d}:{mi:02d}')
        elif re.fullmatch(rf'{_DAY}-{_DAY}', t):
            a, b = map(_di, t.split('-'))
            if a > b:
                raise ValueError(f'Khoảng ngày "{toks[0]}" bị ngược.')
            days |= set(range(a, b + 1))
        elif re.fullmatch(rf'{_DAY}(?:,{_DAY})*', t):
            days |= {_di(x) for x in t.split(',')}
        elif t in ('', 'lúc', 'luc', 'và', 'va'):
            pass
        else:
            break
        toks.pop(0)
    items = [x.strip() for x in re.split(r'[,;+\n]', ' '.join(toks)) if x.strip()]
    if not times:
        raise ValueError('Chưa thấy giờ gửi.')
    if not items:
        raise ValueError('Chưa thấy báo cáo cần gửi.')
    return sorted(set(times)), sorted(days) or list(range(7)), items


def days_text(days):
    if len(days) == 7:
        return 'mỗi ngày'
    if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
        return f'{DAYS[days[0]]}–{DAYS[days[-1]]}'
    return ', '.join(DAYS[d] for d in days)


def add(sch, chat, times, days, items, now):
    """Giờ đã qua trong hôm nay → bắt đầu từ lần sau."""
    new = []
    for t in times:
        s = {'id': max([x['id'] for x in sch], default=0) + 1, 'chat': chat, 'time': t, 'days': days, 'items': items,
             'last': now.date().isoformat() if now.strftime('%H:%M') >= t else ''}
        sch.append(s)
        new.append(s)
    return new


def due(sch, now):
    """→ (lịch tới giờ, lịch lỡ quá LATE phút). Cả hai được đánh dấu đã xử lý hôm nay (không gửi lặp)."""
    go, missed, today = [], [], now.date().isoformat()
    for s in sch:
        if now.weekday() not in s['days'] or s.get('last') == today or s.get('ngay') and s['ngay'] != today:
            continue
        at = dt.datetime.combine(now.date(), dt.time.fromisoformat(s['time']))
        if now >= at:
            s['last'] = today
            (go if now - at <= dt.timedelta(minutes=LATE) else missed).append(s)
    return go, missed


def wait(sch, now, most=30):
    """Giây chờ tin nhắn tối đa, để không gửi trễ khi sắp tới giờ."""
    for s in sch:
        if now.weekday() in s['days'] and s.get('last') != now.date().isoformat() and s.get('ngay', now.date().isoformat()) == now.date().isoformat():
            d = (dt.datetime.combine(now.date(), dt.time.fromisoformat(s['time'])) - now).total_seconds()
            if 0 < d < most:
                most = d
    return max(2, int(most) + 1) if most < 30 else 30
