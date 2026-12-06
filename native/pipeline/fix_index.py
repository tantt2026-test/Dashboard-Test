"""Chốt chặn trước khi publish: index.json mỗi tháng (mọi Sale Sup: gốc, t/vy, t/all) phải trỏ đúng
file có thật. Ngày trong tab_dates / nv_dates thiếu file (vd lượt chạy lỗi giữa chừng, lệch ngày)
→ đổi sang ngày mới nhất còn đủ file, thay vì để app tải ngày không có file và báo HTTP 404.

  python native/pipeline/fix_index.py <thư mục reports>
"""
import glob
import json
import os
import sys


def _dates_with(d, code, suffix=''):
    out = set()
    for fp in glob.glob(os.path.join(d, code, '*.json')):
        fn = os.path.basename(fp)[:-5]
        if '__w' in fn:
            continue
        if suffix:
            if fn.endswith('__' + suffix):
                out.add(fn[:-(len(suffix) + 2)])
        elif '__' not in fn:
            out.add(fn)
    return out


def fix(path):
    d = os.path.dirname(path)
    idx = json.load(open(path, encoding='utf-8'))
    changed = []
    tabs = [r['code'] for r in idx.get('reports') or []
            if r['code'].startswith('TAB_') or r['code'].startswith('SUP_')]
    if tabs:
        ok = set.intersection(*[_dates_with(d, c) for c in tabs])
        want = idx.get('tab_dates') or [idx.get('default_date')]
        good = [x for x in want if x in ok]
        if good != want:
            new = good or sorted(ok)[-1:]
            changed.append(f'tab_dates {want} → {new}')
            idx['tab_dates'] = new
    slugs = list((idx.get('nv_slugs') or {}).values())
    kpis = [r['code'] for r in idx.get('reports') or [] if r.get('group') == 'kpi']
    if slugs and kpis:
        code = 'TURNOVER' if 'TURNOVER' in kpis else kpis[0]
        ok = set.intersection(*[_dates_with(d, code, s) for s in slugs])
        want = idx.get('nv_dates') or [idx.get('default_date')]
        good = [x for x in want if x in ok]
        if good != want:
            new = good or sorted(ok)[-1:]
            changed.append(f'nv_dates {want} → {new}')
            idx['nv_dates'] = new
    if changed:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(idx, fh, ensure_ascii=False, indent=1)
        print(f'⚠ {os.path.relpath(path)}: ' + '; '.join(changed), file=sys.stderr)
    return changed


def main(root):
    paths = glob.glob(os.path.join(root, 'kpi', '*', 'index.json')) + \
        glob.glob(os.path.join(root, 't', '*', 'kpi', '*', 'index.json'))
    n = sum(1 for p in paths if fix(p))
    print(f'fix_index: kiểm {len(paths)} tháng, sửa {n}')


if __name__ == '__main__':
    main(sys.argv[1])
