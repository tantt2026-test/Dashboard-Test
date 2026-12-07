"""Xuất dữ liệu ô Tìm kiếm (build_search_index của App.py) ra JSON để chạy native/app/tool/qa_check.dart.
  native/app/build/macpy/python/bin/python3.12 native/pipeline/qa_dump.py /tmp/qa.json [YYYY-MM-DD]
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import export_kpi as E  # noqa: E402

day = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today() - dt.timedelta(days=1)
E._init('App.py')
_b, ns, _s = E._app.run(E._state(f'Thang{day.month:02d}', day, None, '🔍 TÌM KIẾM'))
d = ns['build_search_index'](ns['df'], ns['mcp'], day)
json.dump(d, open(sys.argv[1], 'w'), ensure_ascii=False)
print('ok', (d.get('qa') or {}).get('err'))
