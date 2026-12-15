"""Dựng ẢNH THẬT mọi báo cáo × (cả team + từng NV) × ngày, và các bộ mẫu — không gửi Zalo. Chấm: không lỗi, có ảnh, ảnh không quá nặng, bảng xếp % thấp → cao.

  python anh.py [--phut 60] [--nv 99] [--ngay 2] [--out file]"""
import argparse
import datetime as dt
import os
import tempfile
import time
import traceback

os.environ.setdefault('KPI_BOT_HOME', tempfile.mkdtemp(prefix='kiemthu'))
import glob  # noqa: E402
import sys  # noqa: E402
if not os.environ.get('KPI_CHROME') and sys.platform == 'linux':  # như kpibot_keep.sh trên F-51C
    os.environ['KPI_CHROME'] = sorted(glob.glob('/root/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux-arm64/chrome-headless-shell'))[-1]
    os.environ['KPI_CHROME_ARGS'] = '--no-sandbox --disable-dev-shm-usage'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot  # noqa: E402


class Z:
    name = ''

    def __init__(self):
        self.anh, self.chu = [], []

    def text(self, c, t):
        self.chu.append(t)
        return True

    def typing(self, c):
        pass

    def photo(self, c, p, cap):
        self.anh.append((os.path.getsize(p), cap))
        return True

    file = photo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--phut', type=float, default=1e9)
    ap.add_argument('--nv', type=int, default=99)
    ap.add_argument('--ngay', type=int, default=2)
    a = ap.parse_args()
    data = bot.Data()
    data.refresh = lambda force=False: None
    plan = data.plan(f'Thang{dt.date.today().month:02d}')
    reps = [r for r in plan['reports'] if r['group'] in ('kpi', 'sup')]
    ds = [d for d in plan['dates'] if d <= plan['data_max_date']][-a.ngay:]
    t0, n, sai = time.time(), 0, 0

    def thu(ten, fn):
        nonlocal n, sai
        if time.time() - t0 > a.phut * 60:
            return
        z, t = Z(), time.time()
        em = bot.loi.Em(z)
        try:
            fn(em)
            loi = None if z.anh else 'không có ảnh: ' + ' | '.join(z.chu)[:150]
            if z.anh and max(x[0] for x in z.anh) > 2_000_000:
                loi = f'ảnh nặng {max(x[0] for x in z.anh) // 1000} KB'
            if any('lỗi' in x for x in z.chu):
                loi = ' | '.join(z.chu)[:150]
        except Exception:  # noqa: BLE001
            loi = traceback.format_exc()[-500:]
        n += 1
        sai += bool(loi)
        print(('✗ ' if loi else '✓ ') + ten, f'{len(z.anh)} ảnh {time.time() - t:.1f}s', loi or '', flush=True)

    for m in ('bộ sáng', 'bộ trưa', 'ds hội viên', 'aso focus'):
        thu('mẫu ' + m, lambda em, m=m: bot.send_mau(em, data, 'me', *bot.mau_req(m)))
    for nv in [None, *plan['nv'][:a.nv]]:
        for d in ds:
            for r in reps:
                thu(f"{r['name'][:40]} • {d} • {nv or 'cả team'}", lambda em, r=r, d=d, nv=nv: bot.send_report(em, data, 'me', plan, r, d, nv))
    print(f'ẢNH: {n - sai}/{n} đúng, {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
