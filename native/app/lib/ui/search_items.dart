// Nội dung kết quả 🔍 Tìm kiếm (trang KH, trang NV, NV + ngày): chữ / bảng thuần, không Flutter.
// Dùng chung cho app (search_panel.dart) và Zalo Bot (native/zalobot/tim) → sửa 1 chỗ, 2 nơi cùng đổi.
import 'text_norm.dart';

// ---------- định dạng ----------
String _tr(num v) {
  // dữ liệu theo nghìn đồng → triệu đồng, 1 số lẻ kiểu VN: 1.820,2
  final s = (v / 1000).toStringAsFixed(1);
  final parts = s.split('.');
  final neg = parts[0].startsWith('-');
  final ip = neg ? parts[0].substring(1) : parts[0];
  final b = StringBuffer();
  for (var i = 0; i < ip.length; i++) {
    if (i > 0 && (ip.length - i) % 3 == 0) b.write('.');
    b.write(ip[i]);
  }
  return '${neg ? '-' : ''}$b,${parts[1]}';
}

String _pct(num a, num t) => t > 0 ? '${(a / t * 100).round()}%' : '–';

/// Màu cột % của mục Tìm kiếm (user chốt 05/12/2026), mọi tháng như nhau:
/// > 100% tím · 75–100% xanh lá · 50–<75% cam · 25–<50% vàng · < 25% đỏ. ([moc] giữ cho tương thích, không dùng)
String? _stdBg(num v, [num moc = 100]) => v > 100
    ? '#e9d8fd'
    : (v >= 75 ? '#c6f6d5' : (v >= 50 ? '#feebc8' : (v >= 25 ? '#fefcbf' : '#fed7d7')));

String? _pctBg(num a, num t, [num moc = 100]) => t <= 0 ? null : _stdBg(a / t * 100, moc);

/// '43.2%' → 43.2
num? _numPct(String s) => num.tryParse(s.replaceAll('%', '').replaceAll(',', '.').trim());

String? _pctFg(String? bg) => switch (bg) {
      '#c6f6d5' => '#22543d',
      '#fed7d7' => '#742a2a',
      '#e9d8fd' => '#553c9a',
      '#fefcbf' => '#744210',
      '#feebc8' => '#9c4221',
      _ => null,
    };

/// Màu nhóm KH Hội viên A–G (giống tab Tracking Hội Viên)
const _letterColor = {
  'A': '#38a169', 'B': '#319795', 'C': '#3182ce', 'D': '#5a67d8', 'E': '#2f855a', 'F': '#dd6b20', 'G': '#e53e3e',
};

Map<String, dynamic> _c(String x, {bool b = false, String? bg, String? al, String? fg}) {
  final m = <String, dynamic>{'x': x};
  if (b) m['b'] = 1;
  if (fg != null) m['fg'] = fg;
  if (bg != null) {
    m['bg'] = bg;
    final fg = _pctFg(bg);
    if (fg != null) m['fg'] = fg;
  }
  if (al != null) m['al'] = al;
  return m;
}

Map<String, dynamic> _h(String x, {int cs = 1, int rs = 1, String? bg}) => {
      'x': x,
      'b': 1,
      if (bg != null) 'bg': bg,
      if (cs > 1) 'cs': cs,
      if (rs > 1) 'rs': rs,
    };

Map<String, dynamic> srTitle(String t) => {
      't': 'h',
      'lv': 4,
      'r': [
        {'x': t}
      ]
    };

Map<String, dynamic> srPara(String t, {bool cap = false}) => {
      't': 'p',
      'r': [
        {'x': t}
      ],
      if (cap) 'cap': 1,
    };

Map<String, dynamic> srTable(List<List<Map<String, dynamic>>> h, List<List<Map<String, dynamic>>> b, {int fz = 1}) =>
    {'t': 'tbl', 'h': h, 'b': b, 'fz': fz};

/// [data] = item 'search' của App.py (build_search_index).
mixin SearchCalc {
  Map<String, dynamic> get data;

  late final List<Map<String, dynamic>> sKh =
      ((data['kh'] as List?) ?? const []).cast<Map<String, dynamic>>();
  late final List<Map<String, dynamic>> sNv =
      ((data['nv'] as List?) ?? const []).cast<Map<String, dynamic>>();
  late final List<String> sMl = ((data['ml'] as List?) ?? const []).cast<String>();
  late final Map<String, String> _brCat =
      ((data['br_cat'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v'));
  late final Map<String, int> _penCat =
      ((data['pen_cat'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', (v as num).toInt()));
  late final Map<String, int> _penBr =
      ((data['pen_br'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', (v as num).toInt()));
  late final List<String> sKhKey = [for (final k in sKh) fold('${k['c']} ${k['n']}')];
  late final List<String> sNvKey = [for (final n in sNv) fold('${n['n']}')];

  static final _reDate = RegExp(r'(?<!\d)(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*(\d{2,4}))?(?!\d)');
  static const _pfStop = {'ngay', 'hom', 'performance', 'perf', 'hieu', 'suat', 'cua', 'nv', 'nhan', 'vien',
    'ket', 'qua', 'bao', 'cao', 'kpi', 'xem', 'cho', 'tao', 'toi', 'cac'};

  /// "Trần Minh Thành 08/12", "Thành 8/12", "hiệu suất Thơm ngày 7/12/2026" → (các NV, ngày | null).
  (List<String>, (int, int, int?)?) pfQuery(String raw) {
    final m = _reDate.firstMatch(raw);
    var nvs = <String>[];
    (int, int, int?)? day;
    if (m != null) {
      final d = int.parse(m.group(1)!), mo = int.parse(m.group(2)!);
      var y = m.group(3) == null ? null : int.parse(m.group(3)!);
      if (y != null && y < 100) y += 2000;
      final rest = ('${raw.substring(0, m.start)} ${raw.substring(m.end)}')
          .toLowerCase()
          .replaceAll(RegExp(r'chỉ số|chi so'), ' ');
      final ws = [
        for (final w in rest.split(RegExp(r'[^\p{L}\p{N}]+', unicode: true)))
          if (w.isNotEmpty && !_pfStop.contains(fold(w))) w
      ];
      if (d >= 1 && d <= 31 && mo >= 1 && mo <= 12 && ws.isNotEmpty) {
        final names = <String>{for (final n in sNv) '${n['n']}'};
        // khớp có dấu trước ("Thành" ≠ "Thanh"), không ra thì khớp bỏ dấu
        for (final acc in [true, false]) {
          String nz(String x) => acc ? ' ${x.toLowerCase()}' : ' ${fold(x)}';
          nvs = [
            for (final n in names)
              if (ws.every((w) => nz(n).contains(' ${acc ? w : fold(w)}'))) n
          ];
          if (nvs.isNotEmpty) break;
        }
        if (nvs.isNotEmpty) day = (d, mo, y);
      }
    }
    return (nvs, day);
  }

  /// Mục 1 của trang NV: luỹ kế tháng trong BC Hiệu suất bán hàng (mục 👤 NV).
  List<Map<String, dynamic>> nvPerfItems(List<Map<String, dynamic>>? doc, String nm) {
    final ch = <Map<String, dynamic>>[];
    for (final it in doc ?? const <Map<String, dynamic>>[]) {
      if (it['t'] == 'exp' && '${it['title'] ?? ''}'.contains(nm)) {
        var on = false;
        for (final x in (it['ch'] as List? ?? const [])) {
          final m = (x as Map).cast<String, dynamic>();
          final tx = [for (final r in (m['r'] as List? ?? const [])) '${(r as Map)['x'] ?? ''}'].join();
          if (m['t'] == 'p' && fold(tx).startsWith('luy ke')) on = true;
          if (on) ch.add(m);
        }
      }
    }
    return [
      srTitle('1. 📈 TIẾN ĐỘ PERFORMANCE · $nm'),
      if (ch.isEmpty) srPara('Chưa có số liệu luỹ kế trong BC Hiệu suất bán hàng.', cap: true),
      ...ch,
    ];
  }

  /// Phần của 1 NV trong BC Hiệu suất bán hàng: thẻ ngày + luỹ kế tháng (mục thu gọn 👤 NV) + dòng NV ở các bảng.
  List<Map<String, dynamic>> pfItems(List<Map<String, dynamic>> items, String name) {
    final head = <Map<String, dynamic>>[], tbls = <Map<String, dynamic>>[];
    Map<String, dynamic>? title;
    for (final it in items) {
      final t = it['t'];
      if (t == 'h') {
        final tx = [for (final r in (it['r'] as List? ?? const [])) '${(r as Map)['x'] ?? ''}'].join();
        title = tx.toUpperCase().startsWith('BÁO CÁO') ? null : it;
      } else if (t == 'tbl') {
        final rows = [
          for (final r in (it['b'] as List? ?? const []))
            if ((r as List).any((c) => '${(c as Map)['x'] ?? ''}'.trim() == name)) r
        ];
        if (rows.isNotEmpty) {
          if (title != null) tbls.add(title);
          tbls.add({...it, 'b': rows});
        }
      } else if (t == 'exp' && '${it['title'] ?? ''}'.contains(name)) {
        for (final c in (it['ch'] as List? ?? const [])) {
          if ((c as Map)['t'] != 'filters') head.add(c.cast<String, dynamic>());
        }
      }
    }
    return [...head, ...tbls];
  }

  /// Bảng "TỔNG HỢP PERFORMANCE THEO NHÂN VIÊN" (BC 16. Performance) xoay dọc cho 1 NV:
  /// Ngành hàng | Target | Sell out | % MTD (+ GAP tiến độ khi biết % timegone [tg]). Đơn vị triệu đồng.
  List<Map<String, dynamic>> perfCatItems(List<Map<String, dynamic>> items, String name, String lab,
      {num? tg, String no = ''}) {
    String x(Object? c) => '${(c as Map?)?['x'] ?? ''}'.trim();
    num n(String v) => num.tryParse(v.replaceAll('.', '').replaceAll(',', '.').replaceAll('%', '')) ?? 0;
    for (final t in items) {
      if (t['t'] != 'tbl') continue;
      final h = (t['h'] as List? ?? const []).cast<List>();
      if (h.length < 2) continue;
      final top = [for (final c in h[0]) x(c)];
      final sub = [for (final c in h[1]) x(c)];
      if (!top.contains('TÊN NVBH') || !sub.contains('SELL OUT')) continue;
      final row = [
        for (final r in (t['b'] as List? ?? const []))
          if ((r as List).any((c) => x(c) == name)) [for (final c in r) x(c)]
      ];
      if (row.isEmpty) return const [];
      final r = row.first;
      final cats = top.skip(2).toList();
      final body = <List<Map<String, dynamic>>>[];
      for (var i = 0; i < cats.length; i++) {
        final b = 2 + i * 3;
        if (b + 2 >= r.length) break;
        final tot = i == cats.length - 1;
        final tv = n(r[b]), sv = n(r[b + 1]);
        final pct = tv > 0 ? sv / tv * 100 : 0;
        final gap = tg == null ? 0 : tv * tg / 100 - sv;
        body.add([
          _c(tot ? 'TỔNG' : cats[i], al: 'l', b: true),
          _c(r[b], b: tot),
          _c(r[b + 1], b: true),
          _c(r[b + 2], b: true, bg: tv > 0 ? _stdBg(tg == null ? pct : pct / (tg > 0 ? tg : 100) * 100) : null),
          if (tg != null) _c(gap > 0.05 ? gap.toStringAsFixed(1).replaceAll('.', ',') : '✓ đạt', b: gap <= 0.05),
        ]);
      }
      return [
        srTitle('$no📊 TỔNG HỢP TIẾN ĐỘ PERFORMANCE THEO NGÀNH HÀNG · $name · $lab'),
        srTable([
          [
            _h('Ngành hàng'), _h('Target (Tr)'), _h('Sell out (Tr)'), _h('% MTD'),
            if (tg != null) _h('Cần thêm để đúng tiến độ ${tg.round()}% (Tr)'),
          ]
        ], body),
        srPara('Nguồn: BC 16. Performance (TARGETACTUAL BY STD SKU -BY SM).', cap: true),
      ];
    }
    return const [];
  }

  /// Trưng bày của 1 NV (BC Trưng bày cùng ngày): dòng tổng hợp, từng chương trình NV có CH đăng ký, chi tiết KH.
  List<Map<String, dynamic>> pfDispItems(List<Map<String, dynamic>> items, String name, String day,
      {String no = ''}) {
    final tbls = [for (final it in items) if (it['t'] == 'tbl') it];
    String x(Object? c) => '${(c as Map?)?['x'] ?? ''}'.trim();
    List<List> rowsOf(Map it) => [
          for (final r in (it['b'] as List? ?? const []))
            if ((r as List).any((c) => x(c) == name)) r
        ];
    final out = <Map<String, dynamic>>[srTitle('$no🖼️ TRƯNG BÀY · $name · tới ngày $day')];
    var any = false;
    for (final t in tbls) {
      final h = (t['h'] as List? ?? const []).cast<List>();
      final rows = rowsOf(t);
      if (rows.isEmpty || h.isEmpty) continue;
      final sub = h.length > 1 ? [for (final c in h[1]) x(c)] : const <String>[];
      final top = [for (final c in h[0]) x(c)];
      if (sub.where((c) => c == 'CH ĐĂNG KÝ').length > 1) {
        // bảng theo chương trình: mỗi CT 5 cột → xoay dọc, chỉ CT NV có CH đăng ký
        final r = [for (final c in rows.first) x(c)];
        final prog = top.skip(2).toList();
        final body = <List<Map<String, dynamic>>>[];
        for (var i = 0; i < prog.length; i++) {
          final b = 2 + i * 5;
          if (b + 4 >= r.length) break;
          if ((num.tryParse(r[b]) ?? 0) <= 0) continue;
          final pct = num.tryParse(r[b + 2].replaceAll('%', '')) ?? 0;
          body.add([
            _c(prog[i], al: 'l', b: true),
            _c(r[b]),
            _c(r[b + 1], b: true),
            _c(r[b + 2], b: true, bg: _stdBg(pct)),
            _c(r[b + 3]),
            _c(r[b + 4]),
          ]);
        }
        if (body.isNotEmpty) {
          out.add(srPara('Theo từng chương trình (chỉ CT có CH đăng ký):'));
          out.add(srTable([
            [_h('Chương trình'), _h('CH ĐK'), _h('Đã chụp'), _h('% Đã chụp'), _h('Chưa chụp'), _h('≥ 6 bộ ảnh')]
          ], body));
          any = true;
        }
      } else if (top.contains('Mã KH')) {
        out.add({
          't': 'exp',
          'title': '📋 Chi tiết từng KH trưng bày của $name (${rows.length} dòng)',
          'ch': [
            {...t, 'b': rows}
          ],
        });
        any = true;
      } else {
        out.add({...t, 'b': rows});
        any = true;
      }
    }
    if (!any) out.add(srPara('NV không có CH đăng ký trưng bày.', cap: true));
    return out;
  }

  /// Tiêu đề "N. …" → "N+[by]. …"
  Map<String, dynamic> renumTitle(Map<String, dynamic> h, int by) {
    if (by == 0) return h;
    final r = [for (final x in (h['r'] as List? ?? const [])) (x as Map).cast<String, dynamic>()];
    if (r.isEmpty) return h;
    final m = RegExp(r'^(\d+)\.').firstMatch('${r.first['x'] ?? ''}');
    if (m == null) return h;
    final tx = '${r.first['x']}';
    return {...h, 'r': [{...r.first, 'x': '${int.parse(m.group(1)!) + by}${tx.substring(m.group(1)!.length)}'}, ...r.skip(1)]};
  }

  List<int> matchKeys(List<String> keys, String q) {
    if (q.isEmpty) return const [];
    final words = q.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
    return [
      for (var i = 0; i < keys.length; i++)
        if (words.every(keys[i].contains)) i
    ];
  }

  List<num> _nums(Object? v) => [for (final x in (v as List? ?? const [])) x as num];

  num get sTg => (data['tg'] as num?) ?? 100;
  List<String> get _hvl => ((data['hvl'] as List?) ?? const ['', '']).map((e) => '$e').toList();
  List<List<String>> get _cbp => [
        for (final x in (data['cbp'] as List? ?? const [])) [for (final y in x as List) '$y']
      ];

  /// % TH tô màu: tháng T so tiến độ (timegone), tháng T-1 so 100%
  String? _bgTg(num a, num t, num tg) => _pctBg(a, t, tg);

  static const _letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G'];

  Map<String, dynamic> _gCell(Object? g) {
    final s = '${g ?? ''}'.trim();
    return _c(s.isEmpty ? '–' : s, b: true, fg: _letterColor[s]);
  }

  // ----- Hội viên của 1 KH: tháng T-1 và tháng T -----
  List<Map<String, dynamic>> _khHv(Map<String, dynamic> k, int no) {
    final hv = k['hv'] as Map?, hp = k['hvp'] as Map?;
    final out = <Map<String, dynamic>>[srTitle('$no. ${('${data['hvname'] ?? 'HỘI VIÊN'}').toUpperCase()} – SO SÁNH ${_hvl[0]} / ${_hvl[1]}')];
    if (hv == null && hp == null) {
      out.add(srPara('KH không thuộc chương trình Hội viên tháng ${_hvl[1]} và ${_hvl[0]}.', cap: true));
      return out;
    }
    List<Map<String, dynamic>> row(String lab, Map? h, num tg) {
      if (h == null) return [_c(lab, b: true), _c('Không tham gia'), _c('–'), _c('–'), _c('–'), _c('–'), _c('–'), _c('–')];
      final t = h['t'] as num, a = h['a'] as num;
      return [
        _c(lab, b: true),
        _c('${h['mt']}'),
        _c(_tr(t)),
        _c(_tr(a), b: true),
        _c(_pct(a, t), b: true, bg: _bgTg(a, t, tg)),
        _c(t > a ? _tr(t - a) : '–'),
        _gCell(h['g']),
        _c('${h['nb']}'.isEmpty ? '–' : '${h['nb']}', al: 'l'),
      ];
    }
    out.add(srTable([
      [_h('Tháng'), _h('Member type'), _h('CT (Tr)'), _h('TH (Tr)'), _h('% TH'), _h('GAP 100%'), _h('Nhóm'), _h('Brand chưa mua')]
    ], [
      row(_hvl[0], hp, 100),
      row('${_hvl[1]} (tới ${data['asof'] ?? ''})', hv, sTg),
    ]));
    if (hv != null && hp != null) {
      final pT = (hv['t'] as num) > 0 ? (hv['a'] as num) / (hv['t'] as num) * 100 : 0;
      final pP = (hp['t'] as num) > 0 ? (hp['a'] as num) / (hp['t'] as num) * 100 : 0;
      out.add(srPara(
          '${_hvl[1]}: % TH ${pT.round()}% so tiến độ ${sTg.round()}% · ${_hvl[0]} cả tháng ${pP.round()}% · '
          'CT ${_hvl[1]} ${(hv['t'] as num) >= (hp['t'] as num) ? 'tăng' : 'giảm'} ${_tr(((hv['t'] as num) - (hp['t'] as num)).abs())} Tr so ${_hvl[0]}.',
          cap: true));
    }
    final cap = k['cap'] as List?;
    if (hv != null && cap != null && cap.isNotEmpty) out.addAll(_khCap(hv, cap));
    return out;
  }

  // ----- Hạn mức tính thưởng từng SP của 1 KH, tháng T: CV 561 (T12, mọi SP trong danh mục MOQ) / 13 SP trọng yếu (T11) -----
  List<Map<String, dynamic>> _khCap(Map hv, List cap) {
    final names = (data['capn'] as Map?) ?? const {};
    final moi = data['capv'] == 561;
    String d(num v) => _fmtNum(v * 1000); // nghìn → đồng, có dấu chấm
    num sumDs = 0, sumIn = 0, sumEx = 0, sumGap = 0, sumCap = 0, sumCt = 0;
    final rows = <List<Map<String, dynamic>>>[];
    final list = [for (final r in cap) [for (final x in r as List) x as num]]
      ..sort((x, y) => (y[3] - y[2]).compareTo(x[3] - x[2])); // vượt nhiều nhất lên đầu
    for (final r in list) {
      final std = r[0], ct = r[1], cp = r[2], ds = r[3];
      final ex = ds > cp ? ds - cp : 0, gap = ds < cp ? cp - ds : 0;
      sumDs += ds;
      sumIn += ds - ex;
      sumEx += ex;
      sumGap += gap;
      sumCap += cp;
      sumCt += ct;
      rows.add([
        _c(std.toInt().toString().padLeft(4, '0')),
        _c('${names['${std.toInt()}'] ?? ''}', al: 'l'),
        _c(ct > 0 ? d(ct) : '–'),
        _c(d(cp)),
        _c(ds > 0 ? d(ds) : '0', b: true),
        _c(gap > 0 ? d(gap) : '–', b: gap > 0, bg: gap > 0 ? '#c6f6d5' : null),
        _c(ex > 0 ? d(ex) : '–', b: ex > 0, bg: ex > 0 ? '#fed7d7' : null),
      ]);
    }
    final a = hv['a'] as num;
    final out = <Map<String, dynamic>>[
      srPara('Chi tiết DS MTD ${_hvl[1]} (tới ${data['asof'] ?? ''}) – ${moi ? 'hạn mức tính thưởng từng SP theo CV 561' : 'chặn trần 13 SP trọng yếu'} (đồng):'),
      srTable([
        [_h('DS ${_hvl[1]} MTD'), _h(moi ? 'DS SP trong danh mục MOQ' : 'DS 13 SP trọng yếu'), _h('Trong Cap'), _h('GAP Cap trần'), _h('Vượt Cap trần'), _h('DS tính thưởng')]
      ], [
        [
          _c(d(a), b: true),
          _c(d(sumDs)),
          _c(d(sumIn)),
          _c(sumGap > 0 ? d(sumGap) : '–', b: true, bg: sumGap > 0 ? '#c6f6d5' : null),
          _c(sumEx > 0 ? d(sumEx) : '–', b: true, bg: sumEx > 0 ? '#fed7d7' : null),
          _c(d(a - sumEx > 0 ? a - sumEx : 0), b: true),
        ]
      ], fz: 0),
      srPara(moi ? 'Chi tiết từng SP trong danh mục MOQ (có mua hoặc có chỉ tiêu):' : 'Chi tiết từng SP trong nhóm Cap trần:'),
      srTable([
        [_h('Mã STD'), _h('Sản phẩm'), _h('Chỉ tiêu tháng'), _h(moi ? 'Hạn mức tính thưởng' : 'Cap (115% CT)'), _h('DS MTD'), _h('GAP Cap trần'), _h('Vượt Cap trần')]
      ], [
        ...rows,
        [_c('TỔNG', b: true), _c('', b: true), _c(d(sumCt), b: true), _c(d(sumCap), b: true), _c(d(sumDs), b: true),
          _c(d(sumGap), b: true), _c(d(sumEx), b: true)],
      ], fz: 2),
      srPara('GAP Cap trần (xanh): còn được bán thêm tới trần · Vượt Cap trần (đỏ): DS vượt trần không tính thưởng. '
          '${moi ? 'Hạn mức: 4 nhãn trọng điểm = Roundup(Max(500.000; 115% CT)/MOQ)×MOQ; nhãn khác = Roundup(115% CT/MOQ)×MOQ, không có CT → 0. '
              'CT ngoài 13 SP trong file trần là app ước tính (DS bình quân T6–T9 × hệ số chia CT Wincare).'
              : 'Cap = file RAW TRACKING CAP TRẦN (Roundup 115% CT theo MOQ); SP không có CT → Cap = MOQ.'}', cap: true),
    ];
    return out;
  }

  // ----- Hội viên tổng quan NV -----
  List<Map<String, dynamic>> _nvHv(String name, int no) {
    final out = <Map<String, dynamic>>[
      srTitle('$no. ${('${data['hvname'] ?? 'HỘI VIÊN'}').toUpperCase()} – TỔNG QUAN ${_hvl[0]} / ${_hvl[1]}')
    ];
    List<Map<String, dynamic>> agg(String key, String lab, num tg) {
      var n = 0;
      num t = 0, a = 0;
      final cnt = <String, int>{};
      for (final k in sKh) {
        final h = k[key] as Map?;
        if (h == null || h['nv'] != name) continue;
        n++;
        t += h['t'] as num;
        a += h['a'] as num;
        cnt['${h['g']}'] = (cnt['${h['g']}'] ?? 0) + 1;
      }
      if (n == 0) return [_c(lab, b: true), _c('0'), for (var i = 0; i < 4 + _letters.length; i++) _c('–')];
      return [
        _c(lab, b: true),
        _c('$n', b: true),
        _c(_tr(t)),
        _c(_tr(a), b: true),
        _c(_pct(a, t), b: true, bg: _bgTg(a, t, tg)),
        _c(t > a ? _tr(t - a) : '–'),
        for (final l in _letters) _c(cnt[l] == null ? '–' : '${cnt[l]}', b: cnt[l] != null, fg: cnt[l] == null ? null : _letterColor[l]),
      ];
    }
    out.add(srTable([
      [_h('Tháng', rs: 2), _h('Số KH', rs: 2), _h('CT (Tr)', rs: 2), _h('TH (Tr)', rs: 2), _h('% TH', rs: 2), _h('GAP 100%', rs: 2), _h('Số KH theo nhóm', cs: 7)],
      [for (final l in _letters) _h(l, bg: _letterColor[l])],
    ], [
      agg('hvp', _hvl[0], 100),
      agg('hv', '${_hvl[1]} (tới ${data['asof'] ?? ''})', sTg),
    ]));
    // từng KH Hội viên của NV: % TH T-1 so T
    final rows = <List<Map<String, dynamic>>>[];
    final ks = sKh.where((k) => (k['hv'] as Map?)?['nv'] == name || (k['hvp'] as Map?)?['nv'] == name).toList()
      ..sort((x, y) => (((y['hv'] as Map?)?['t'] as num?) ?? 0).compareTo(((x['hv'] as Map?)?['t'] as num?) ?? 0));
    for (final k in ks) {
      final hv = k['hv'] as Map?, hp = k['hvp'] as Map?;
      final tP = (hp?['t'] as num?) ?? 0, aP = (hp?['a'] as num?) ?? 0;
      final tT = (hv?['t'] as num?) ?? 0, aT = (hv?['a'] as num?) ?? 0;
      rows.add([
        _c('${k['c']}'),
        _c('${k['n']}', al: 'l'),
        _c(hp == null ? '–' : _pct(aP, tP), b: true, bg: hp == null ? null : _bgTg(aP, tP, 100)),
        _c(hv == null ? '–' : _tr(tT)),
        _c(hv == null ? '–' : _tr(aT)),
        _c(hv == null ? '–' : _pct(aT, tT), b: true, bg: hv == null ? null : _bgTg(aT, tT, sTg)),
        _c(hv == null || tT <= aT ? '–' : _tr(tT - aT)),
        _gCell(hv?['g']),
        _c('${hv?['nb'] ?? ''}'.isEmpty ? '–' : '${hv?['nb']}', al: 'l'),
      ]);
    }
    if (rows.isNotEmpty) {
      out.add(srTable([
        [_h('Mã KH'), _h('Tên KH'), _h('% TH ${_hvl[0]}'), _h('CT ${_hvl[1]}'), _h('TH ${_hvl[1]}'), _h('% TH ${_hvl[1]}'), _h('GAP 100%'), _h('Nhóm'), _h('Brand chưa mua')]
      ], rows, fz: 2));
    }
    return out;
  }

  /// '63618' → '63.618' (như báo cáo Combo); chuỗi khác giữ nguyên
  String _fmtNum(Object? v) {
    final n = num.tryParse('$v');
    if (n == null || '$v'.contains('%')) return '$v';
    final s = n.round().abs().toString();
    final b = StringBuffer();
    for (var i = 0; i < s.length; i++) {
      if (i > 0 && (s.length - i) % 3 == 0) b.write('.');
      b.write(s[i]);
    }
    return '${n < 0 ? '-' : ''}$b';
  }

  /// Khoá ghép CT Combo giữa 2 tháng (tên CT đổi theo tháng): nhóm + mốc "1 ĐH xxxK"
  String _progKey(int idx) {
    final g = _cbp[idx][0];
    final m = RegExp(r'1\s*ĐH\s*(\d+)\s*K', caseSensitive: false).firstMatch(_cbp[idx][1]);
    return '$g|${m?.group(1) ?? _cbp[idx][1]}';
  }

  // ----- Combo tổng quan NV: tháng T-1 và tháng T (header 2 tầng như báo cáo ĐH Combo) -----
  List<Map<String, dynamic>> _nvCombo(Map<String, dynamic> n, int no) {
    final name = '${n['n']}';
    final out = <Map<String, dynamic>>[srTitle('$no. COMBO – SO SÁNH ${_hvl[0]} / ${_hvl[1]} (tới ${data['asof'] ?? ''})')];
    final keys = ((data['cbk'] as List?) ?? const []).map((e) => '$e').toList();
    final months = [('cb1', _hvl[0]), ('cb', _hvl[1])];
    final chs = ['OFF', 'ON'].where((ch) => months.any((m) => (n[m.$1] as Map?)?[ch] != null)).toList();
    if (chs.isNotEmpty) {
      out.add(srTable([
        [_h('Tháng', rs: 2), for (final ch in chs) _h('Kênh $ch', cs: keys.length)],
        [for (final _ in chs) for (final k in keys) _h(k)],
      ], [
        for (final (key, lab) in months)
          [
            _c(lab, b: true),
            for (final ch in chs)
              for (var i = 0; i < keys.length; i++)
                () {
                  final v = ((n[key] as Map?)?[ch] as List?);
                  if (v == null) return _c('–');
                  final x = '${v[i]}';
                  if (keys[i].startsWith('%')) {
                    final pv = _numPct(x);
                    return _c(x, b: true, bg: pv == null ? null : _stdBg(pv));
                  }
                  return _c(_fmtNum(x));
                }(),
          ],
      ], fz: 1));
      out.add(srPara(
          'Target / MTD CH: số CH trong DS Combo / số CH đã có ĐH Combo · Chỉ tiêu DS, TH DS: nghìn đồng (như báo cáo Combo). '
          'Màu %: > 100% tím · 75–100% xanh · 50–<75% cam · 25–<50% vàng · < 25% đỏ.',
          cap: true));
    }
    // theo từng chương trình: hàng = CT, cột = tháng (Số KH · Đã TG · Chưa TG · %)
    final agg = <String, Map<String, List<int>>>{}; // khoá CT → tháng → [số KH, đã tham gia]
    final label = <String, int>{}; // khoá CT → chỉ số tên (ưu tiên tháng T)
    final orders = <String, List<num>>{}; // mã KH → [ĐH T-1, ĐH T]
    for (final (key, lab) in months) {
      for (final k in sKh) {
        final c = k[key] as Map?;
        if (c == null) continue;
        final mine = (c['nv'] == name) || (c['nv'] == '' && k['nv'] == name);
        if (!mine) continue;
        for (final p in (c['p'] as List? ?? const [])) {
          final idx = (p as List)[0] as int;
          final pk = _progKey(idx);
          if (key == 'cb' || !label.containsKey(pk)) label[pk] = idx;
          final e = agg.putIfAbsent(pk, () => {}).putIfAbsent(lab, () => [0, 0]);
          e[0]++;
          if (_joined(c, p)) e[1]++;
        }
        final nn = (c['n'] as num?) ?? 0;
        if (nn > 0) (orders['${k['c']}'] ??= [0, 0])[key == 'cb1' ? 0 : 1] = nn;
      }
    }
    if (agg.isNotEmpty) {
      final names = _cbp;
      final pks = agg.keys.toList()..sort();
      out.add(srTable([
        [_h('Nhóm Combo', rs: 2), _h('Chương trình (${_hvl[1]})', rs: 2), for (final (_, lab) in months) _h(lab, cs: 4)],
        [for (final _ in months) ...[_h('Số KH áp dụng'), _h('Đã tham gia'), _h('Chưa tham gia'), _h('% tham gia')]],
      ], [
        for (final pk in pks)
          [
            _c(names[label[pk]!][0], b: true),
            _c(names[label[pk]!][1], al: 'l'),
            for (final (_, lab) in months)
              ...() {
                final e = agg[pk]![lab];
                if (e == null) return [_c('–'), _c('–'), _c('–'), _c('–')];
                return [
                  _c('${e[0]}'),
                  _c('${e[1]}', b: true),
                  _c('${e[0] - e[1]}'),
                  _c(_pct(e[1], e[0]), b: true, bg: _pctBg(e[1], e[0])),
                ];
              }(),
          ],
      ], fz: 2));
    }
    if (orders.isNotEmpty) {
      final byCode = {for (final k in sKh) '${k['c']}': k};
      final codes = orders.keys.toList()
        ..sort((x, y) => (orders[y]![1] * 1000 + orders[y]![0]).compareTo(orders[x]![1] * 1000 + orders[x]![0]));
      out.add(srPara('KH có ĐH Combo ${_hvl[0]} / ${_hvl[1]} (${codes.length} KH):'));
      out.add(srTable([
        [_h('Mã KH', rs: 2), _h('Tên KH', rs: 2), _h('Kênh', rs: 2), _h('Số ĐH Combo', cs: 2), _h('Ngày ĐH gần nhất', cs: 2)],
        [_h(_hvl[0]), _h(_hvl[1]), _h(_hvl[0]), _h(_hvl[1])],
      ], [
        for (final c in codes)
          [
            _c(c),
            _c('${byCode[c]?['n'] ?? ''}', al: 'l'),
            _c('${((byCode[c]?['cb'] ?? byCode[c]?['cb1']) as Map?)?['ch'] ?? ''}'),
            _c(orders[c]![0] > 0 ? '${orders[c]![0]}' : '–'),
            _c(orders[c]![1] > 0 ? '${orders[c]![1]}' : '–', b: true,
                bg: orders[c]![1] == 0 && orders[c]![0] > 0 ? '#fed7d7' : null),
            _c('${(byCode[c]?['cb1'] as Map?)?['last'] ?? ''}'.isEmpty ? '–' : '${(byCode[c]?['cb1'] as Map?)?['last']}'),
            _c('${(byCode[c]?['cb'] as Map?)?['last'] ?? ''}'.isEmpty ? '–' : '${(byCode[c]?['cb'] as Map?)?['last']}'),
          ],
      ], fz: 2));
      out.add(srPara('Ô đỏ: KH có ĐH Combo ${_hvl[0]} nhưng ${_hvl[1]} chưa có.', cap: true));
    }
    return out;
  }

  // Đã tham gia = có ĐH Combo trong tháng (cùng logic báo cáo ĐH Combo) hoặc file Combo ghi "Đã tham gia"
  bool _joined(Map? c, List p) => ((c?['n'] as num?) ?? 0) > 0 || '${p[1]}'.startsWith('Đã');

  // ----- Combo của 1 KH: tháng T-1 và tháng T (header 2 tầng) -----
  List<Map<String, dynamic>> _khCombo(Map<String, dynamic> k, int no) {
    final out = <Map<String, dynamic>>[srTitle('$no. COMBO – SO SÁNH ${_hvl[0]} / ${_hvl[1]}')];
    final c1 = k['cb1'] as Map?, c0 = k['cb'] as Map?;
    if (c1 == null && c0 == null) {
      out.add(srPara('KH không có trong DS Combo và chưa có ĐH Combo ở ${_hvl[0]} và ${_hvl[1]}.', cap: true));
      return out;
    }
    final months = [(_hvl[0], c1), ('${_hvl[1]} (tới ${data['asof'] ?? ''})', c0)];
    List<Map<String, dynamic>> cells(Map? c) {
      if (c == null) return [_c('–'), _c('Không có'), _c('–'), _c('–'), _c('–')];
      final ps = (c['p'] as List? ?? const []);
      final da = ps.where((p) => _joined(c, p as List)).length;
      final n = (c['n'] as num?) ?? 0;
      return [
        _c('${c['ch']}'),
        _c(ps.isEmpty ? 'Không trong DS' : '${ps.length} CT'),
        _c(ps.isEmpty ? '–' : '$da/${ps.length}', b: true),
        _c(n > 0 ? '$n' : '0', b: true, bg: n > 0 ? '#c6f6d5' : '#fed7d7'),
        _c('${c['last'] ?? ''}'.isEmpty ? '–' : '${c['last']}'),
      ];
    }
    out.add(srTable([
      [for (final (lab, _) in months) _h(lab, cs: 5)],
      [for (final _ in months) ...[_h('Kênh'), _h('DS áp dụng'), _h('Đã tham gia'), _h('Số ĐH Combo'), _h('Ngày ĐH gần nhất')]],
    ], [
      [for (final (_, c) in months) ...cells(c)],
    ], fz: 0));
    // từng CT: hàng = CT, cột = trạng thái từng tháng
    final names = _cbp;
    final st = <String, Map<int, String>>{}; // khoá CT → tháng(0/1) → trạng thái
    final label = <String, int>{};
    for (var mi = 0; mi < 2; mi++) {
      final c = mi == 0 ? c1 : c0;
      for (final p in (c?['p'] as List? ?? const [])) {
        final idx = (p as List)[0] as int;
        final pk = _progKey(idx);
        if (mi == 1 || !label.containsKey(pk)) label[pk] = idx;
        st.putIfAbsent(pk, () => {})[mi] = _joined(c, p) ? 'Đã tham gia' : 'Chưa tham gia';
      }
    }
    if (st.isNotEmpty) {
      final pks = st.keys.toList()..sort();
      Map<String, dynamic> stCell(String? v) => v == null
          ? _c('Không áp dụng')
          : _c(v, b: true, bg: v.startsWith('Đã') ? '#c6f6d5' : '#fed7d7');
      out.add(srTable([
        [_h('Nhóm Combo', rs: 2), _h('Chương trình (${_hvl[1]})', rs: 2), _h('Trạng thái tham gia', cs: 2)],
        [_h(_hvl[0]), _h(_hvl[1])],
      ], [
        for (final pk in pks)
          [
            _c(names[label[pk]!][0], b: true),
            _c(names[label[pk]!][1], al: 'l'),
            stCell(st[pk]![0]),
            stCell(st[pk]![1]),
          ],
      ], fz: 2));
    }
    return out;
  }

  // ---------- KH ----------
  List<Map<String, dynamic>> khItems(Map<String, dynamic> k) {
    final a = _nums(k['a']);
    final items = <Map<String, dynamic>>[];
    final info = [
      'NV phụ trách: ${(k['nv'] as String?)?.isNotEmpty == true ? k['nv'] : '–'}',
      if ('${k['ad'] ?? ''}'.isNotEmpty) 'Địa chỉ: ${k['ad']}',
      if ('${k['l1'] ?? ''}'.isNotEmpty) 'Kênh: ${k['l1']}',
      if ('${k['ty'] ?? ''}'.isNotEmpty) 'Loại: ${k['ty']}',
      if ('${k['th'] ?? ''}'.isNotEmpty) 'Thứ VT: ${k['th']}',
      if (k['mcp'] != 1) 'Không có trong MCP tháng này',
    ];
    items.add({
      't': 'cards',
      'it': [
        {'l': 'Mã KH ${k['c']}', 'v': '${k['n']}', 's': info, 'c': '#034ea2', 'bg': '#ebf8ff'},
        {
          'l': 'THDS ${sMl.isNotEmpty ? '${sMl.first}–${sMl.last}' : ''}',
          'v': '${_tr(a.fold<num>(0, (s, x) => s + x))} Tr',
          's': ['${data['rr'] ?? 'RR'}: ${_tr(k['rr'] as num? ?? 0)} Tr / tháng'],
          'c': '#22543d',
          'bg': '#f0fff4'
        },
      ]
    });
    // 1. THDS các tháng
    items.add(srTitle('1. THDS CÁC THÁNG (triệu đồng)'));
    items.add(srTable([
      [_h('Chỉ số'), for (final m in sMl) _h(m), _h('${data['rr'] ?? 'RR'}')]
    ], [
      [_c('THDS', b: true), for (final v in a) _c(_tr(v)), _c(_tr(k['rr'] as num? ?? 0), b: true)]
    ]));
    // 2. Ngành hàng
    final cat = ((k['cat'] as Map?) ?? const {}).map((x, v) => MapEntry('$x', (v as num)));
    final catTot = cat.values.fold<num>(0, (s, x) => s + x);
    final cats = cat.keys.toList()..sort((x, y) => cat[y]!.compareTo(cat[x]!));
    items.add(srTitle('2. THDS THEO NGÀNH HÀNG (${sMl.isNotEmpty ? '${sMl.first}–${sMl.last}' : ''})'));
    if (cats.isEmpty) {
      items.add(srPara('Chưa phát sinh doanh số.', cap: true));
    } else {
      items.add(srTable([
        [_h('Ngành hàng'), _h('THDS (Tr)'), _h('Tỷ trọng')]
      ], [
        for (final c in cats)
          [_c(c, b: true, al: 'l'), _c(_tr(cat[c]!)), _c(catTot > 0 ? '${(cat[c]! / catTot * 100).toStringAsFixed(1)}%' : '–')],
        [_c('TỔNG', b: true), _c(_tr(catTot), b: true), _c('100%', b: true)],
      ]));
    }
    // 3. Nhãn hàng
    final br = ((k['br'] as Map?) ?? const {}).map((x, v) => MapEntry('$x', (v as num)));
    final brs = br.keys.toList()..sort((x, y) => br[y]!.compareTo(br[x]!));
    items.add(srTitle('3. THDS THEO NHÃN HÀNG (${sMl.length > 1 ? '${sMl.first}–${sMl[sMl.length - 2]}' : ''})'));
    if (brs.isEmpty) {
      items.add(srPara('Chưa phát sinh doanh số theo nhãn hàng.', cap: true));
    } else {
      final brTot = br.values.fold<num>(0, (s, x) => s + x);
      items.add(srTable([
        [_h('Nhãn hàng'), _h('Ngành hàng'), _h('THDS (Tr)'), _h('Tỷ trọng')]
      ], [
        for (final b in brs)
          [
            _c(b, b: true, al: 'l'),
            _c(_brCat[b] ?? ''),
            _c(_tr(br[b]!)),
            _c(brTot > 0 ? '${(br[b]! / brTot * 100).toStringAsFixed(1)}%' : '–')
          ],
        [_c('TỔNG', b: true), _c(''), _c(_tr(brTot), b: true), _c('100%', b: true)],
      ]));
    }
    // 4. Đề xuất
    final nKh = sKh.length;
    final missCat = _penCat.keys.where((c) => !cat.containsKey(c)).toList()
      ..sort((x, y) => _penCat[y]!.compareTo(_penCat[x]!));
    final missBr = _penBr.keys.where((b) => !br.containsKey(b)).toList()
      ..sort((x, y) => _penBr[y]!.compareTo(_penBr[x]!));
    items.add(srTitle('4. ĐỀ XUẤT – NGÀNH HÀNG CHƯA MUA'));
    items.add(missCat.isEmpty
        ? srPara('KH đã mua đủ các ngành hàng.', cap: true)
        : srTable([
            [_h('STT'), _h('Ngành hàng chưa mua'), _h('Số KH team đã mua'), _h('% KH team')]
          ], [
            for (var i = 0; i < missCat.length; i++)
              [
                _c('${i + 1}'),
                _c(missCat[i], b: true, al: 'l'),
                _c('${_penCat[missCat[i]]}'),
                _c(nKh > 0 ? '${(_penCat[missCat[i]]! / nKh * 100).round()}%' : '–')
              ]
          ]));
    items.add(srTitle('5. ĐỀ XUẤT – NHÃN HÀNG CHƯA MUA (phổ biến nhất trong team)'));
    items.add(missBr.isEmpty
        ? srPara('KH đã mua đủ các nhãn hàng.', cap: true)
        : srTable([
            [_h('STT'), _h('Nhãn hàng chưa mua'), _h('Ngành hàng'), _h('Số KH team đã mua'), _h('% KH team')]
          ], [
            for (var i = 0; i < missBr.length && i < 20; i++)
              [
                _c('${i + 1}'),
                _c(missBr[i], b: true, al: 'l'),
                _c(_brCat[missBr[i]] ?? ''),
                _c('${_penBr[missBr[i]]}'),
                _c(nKh > 0 ? '${(_penBr[missBr[i]]! / nKh * 100).round()}%' : '–')
              ]
          ]));
    items.addAll(_khHv(k, 6));
    items.addAll(_khCombo(k, 7));
    items.addAll(_khOrders(k, 8));
    items.add(srPara(
        'THDS: data-2 (DS sau CK, đã bỏ dòng trùng) các tháng trước + RPT tháng này tới ${data['asof'] ?? ''}. '
        'Nhãn hàng chỉ có ở các tháng trước (RPT không có cột nhãn hàng). Đề xuất xếp theo số KH trong team đã mua.',
        cap: true));
    return items;
  }

  // ----- Chi tiết ĐH tháng T-1 & T của 1 KH (App.py _search_orders, user chốt 08/12/2026) -----
  List<Map<String, dynamic>> _khOrders(Map<String, dynamic> k, int no) {
    final ml = [for (final x in (data['odm'] as List? ?? const [])) '$x'];
    if (ml.length < 2) return const [];
    final pn = [for (final x in (data['odp'] as List? ?? const [])) '$x'];
    final ods = (k['odl'] as List? ?? const []).cast<List>();
    String d(num v) => _fmtNum(v * 1000);
    final out = <Map<String, dynamic>>[srTitle('$no. CHI TIẾT ĐƠN HÀNG ${ml[0]} & ${ml[1]}')];
    if (ods.isEmpty) {
      out.add(srPara('KH chưa có đơn hàng nào trong ${ml[0]} và ${ml[1]} (đã bỏ đơn hủy).', cap: true));
      return out;
    }
    final n = [0, 0], v = [0, 0];
    for (final o in ods) {
      final m = (o[0] as num).toInt();
      n[m]++;
      v[m] += (o[4] as num).toInt();
    }
    out.add(srTable([
      [_h('Tháng'), _h('Số ĐH'), _h('Tổng tiền (đồng)'), _h('TB / ĐH (đồng)')]
    ], [
      for (final m in [1, 0])
        [
          _c(m == 1 ? '${ml[1]} (tới ${data['asof'] ?? ''})' : ml[0], b: true),
          _c('${n[m]}', b: true),
          _c(d(v[m]), b: true),
          _c(n[m] > 0 ? d((v[m] / n[m]).round()) : '–'),
        ]
    ]));
    out.add(srPara('Bấm từng đơn để xem sản phẩm. Mới nhất ở trên, đã bỏ đơn hủy.', cap: true));
    for (final o in ods) {
      final lines = (o[6] as List).cast<List>();
      out.add({
        't': 'exp',
        'title': '${ml[(o[0] as num).toInt()]} · ${o[1]} · ${d(o[4] as num)} đ · ${o[3]} · ${lines.length} SP · ${o[2]}',
        'ch': [
          srPara('NV: ${o[5]}', cap: true),
          srTable([
            [_h('STT'), _h('Sản phẩm'), _h('SL chẵn'), _h('SL lẻ'), _h('Tổng tiền (đồng)')]
          ], [
            for (var i = 0; i < lines.length; i++)
              [
                _c('${i + 1}'),
                _c('${((lines[i][0] as num).toInt() < pn.length) ? pn[(lines[i][0] as num).toInt()] : ''}'
                    '${(lines[i][4] as num) > 0 ? ' (KM)' : ''}', al: 'l', fg: (lines[i][4] as num) > 0 ? '#2f855a' : null),
                _c('${lines[i][1]}'),
                _c('${lines[i][2]}'),
                _c(d(lines[i][3] as num), b: true),
              ],
            [_c('TỔNG', b: true), _c(''), _c(''), _c(''), _c(d(o[4] as num), b: true)],
          ]),
        ],
      });
    }
    return out;
  }

  // ---------- NV ----------
  List<Map<String, dynamic>> nvItems(Map<String, dynamic> n) {
    final name = '${n['n']}';
    final a = _nums(n['a']), t = _nums(n['t']);
    final myKh = sKh.where((k) => k['nv'] == name).toList();
    final mcpKh = myKh.where((k) => k['mcp'] == 1).length;
    final items = <Map<String, dynamic>>[];
    final lastA = a.isNotEmpty ? a.last : 0, lastT = t.isNotEmpty ? t.last : 0;
    items.add({
      't': 'cards',
      'it': [
        {
          'l': 'Nhân viên',
          'v': name,
          's': ['$mcpKh KH trong MCP · ${myKh.length - mcpKh} KH ngoài MCP có DS'],
          'c': '#034ea2',
          'bg': '#ebf8ff'
        },
        {
          'l': sMl.isNotEmpty ? sMl.last : '',
          'v': '${_tr(lastA)} / ${_tr(lastT)} Tr',
          's': ['% TH ${_pct(lastA, lastT)}'],
          'c': '#22543d',
          'bg': '#f0fff4'
        },
      ]
    });
    // 1. THDS vs Chỉ tiêu từng tháng
    items.add(srTitle('1. THDS SO CHỈ TIÊU DOANH SỐ TỪNG THÁNG (triệu đồng)'));
    if (n['noperf'] == 1) {
      items.add(srPara('NV chưa có dòng trong file TARGETACTUAL BY STD SKU -BY SM (báo cáo Performance).', cap: true));
    }
    items.add(srTable([
      [_h('Chỉ số'), for (final m in sMl) _h(m)]
    ], [
      [_c('Chỉ tiêu DS', b: true), for (final v in t) _c(_tr(v))],
      [_c('THDS', b: true), for (final v in a) _c(_tr(v), b: true)],
      [
        _c('% TH', b: true),
        for (var i = 0; i < a.length; i++) _c(_pct(a[i], t[i]), b: true, bg: _pctBg(a[i], t[i], i == a.length - 1 ? sTg : 100))
      ],
      [_c('Còn thiếu', b: true), for (var i = 0; i < a.length; i++) _c(t[i] > a[i] ? _tr(t[i] - a[i]) : '–')],
    ]));
    // 2. Ngành hàng × tháng
    final cat = ((n['cat'] as Map?) ?? const {}).cast<String, dynamic>();
    if (cat.isNotEmpty) {
      final cats = cat.keys.toList()
        ..sort((x, y) => (_nums(cat[y]['t']).fold<num>(0, (s, v) => s + v))
            .compareTo(_nums(cat[x]['t']).fold<num>(0, (s, v) => s + v)));
      items.add(srTitle('2. THDS / CHỈ TIÊU THEO NGÀNH HÀNG (triệu đồng)'));
      items.add(srTable([
        [_h('Ngành hàng', rs: 2), for (final m in sMl) _h(m, cs: 3)],
        [for (final _ in sMl) ...[_h('CT'), _h('TH'), _h('%')]],
      ], [
        for (final c in cats)
          [
            _c(c, b: true, al: 'l'),
            for (var i = 0; i < sMl.length; i++) ...() {
              final ca = _nums(cat[c]['a']), ct = _nums(cat[c]['t']);
              final av = i < ca.length ? ca[i] : 0, tv = i < ct.length ? ct[i] : 0;
              return [_c(_tr(tv)), _c(_tr(av)), _c(_pct(av, tv), b: true, bg: _pctBg(av, tv, i == sMl.length - 1 ? sTg : 100))];
            }(),
          ],
        [
          _c('TỔNG', b: true),
          for (var i = 0; i < sMl.length; i++) ...[
            _c(_tr(i < t.length ? t[i] : 0), b: true),
            _c(_tr(i < a.length ? a[i] : 0), b: true),
            _c(_pct(i < a.length ? a[i] : 0, i < t.length ? t[i] : 0), b: true)
          ],
        ],
      ]));
    }
    // 3. Nhãn hàng của KH thuộc NV (các tháng trước) + độ phủ
    final brSum = <String, num>{}, brKh = <String, int>{};
    for (final k in myKh) {
      final br = (k['br'] as Map?) ?? const {};
      br.forEach((b, v) {
        brSum['$b'] = (brSum['$b'] ?? 0) + (v as num);
        brKh['$b'] = (brKh['$b'] ?? 0) + 1;
      });
    }
    final nMy = mcpKh > 0 ? mcpKh : myKh.length;
    if (brSum.isNotEmpty) {
      final brs = brSum.keys.toList()..sort((x, y) => brSum[y]!.compareTo(brSum[x]!));
      items.add(srTitle('3. THDS THEO NHÃN HÀNG (KH của NV, ${sMl.length > 1 ? '${sMl.first}–${sMl[sMl.length - 2]}' : ''})'));
      items.add(srTable([
        [_h('Nhãn hàng'), _h('Ngành hàng'), _h('THDS (Tr)'), _h('Số KH đã mua'), _h('% phủ KH')]
      ], [
        for (final b in brs)
          [
            _c(b, b: true, al: 'l'),
            _c(_brCat[b] ?? ''),
            _c(_tr(brSum[b]!)),
            _c('${brKh[b]}'),
            _c(nMy > 0 ? '${(brKh[b]! / nMy * 100).round()}%' : '–')
          ],
      ]));
    }
    // 4. Đề xuất: ngành / nhãn phủ thấp hơn mặt bằng team
    final nKh = sKh.length;
    final catKh = <String, int>{};
    for (final k in myKh) {
      for (final c in ((k['cat'] as Map?) ?? const {}).keys) {
        catKh['$c'] = (catKh['$c'] ?? 0) + 1;
      }
    }
    final cats2 = _penCat.keys.toList()..sort((x, y) => _penCat[y]!.compareTo(_penCat[x]!));
    items.add(srTitle('4. ĐỀ XUẤT – NGÀNH HÀNG CHƯA MUA (số KH của NV chưa mua)'));
    items.add(srTable([
      [_h('Ngành hàng'), _h('KH đã mua'), _h('KH chưa mua'), _h('% phủ NV'), _h('% phủ team')]
    ], [
      for (final c in cats2)
        [
          _c(c, b: true, al: 'l'),
          _c('${catKh[c] ?? 0}'),
          _c('${(myKh.length - (catKh[c] ?? 0)).clamp(0, 1 << 30)}', b: true),
          _c(myKh.isNotEmpty ? '${((catKh[c] ?? 0) / myKh.length * 100).round()}%' : '–'),
          _c(nKh > 0 ? '${(_penCat[c]! / nKh * 100).round()}%' : '–'),
        ],
    ]));
    final gap = _penBr.keys.where((b) {
      final team = nKh > 0 ? _penBr[b]! / nKh : 0;
      final mine = myKh.isNotEmpty ? (brKh[b] ?? 0) / myKh.length : 0;
      return mine < team;
    }).toList()
      ..sort((x, y) => _penBr[y]!.compareTo(_penBr[x]!));
    if (gap.isNotEmpty) {
      items.add(srTitle('5. ĐỀ XUẤT – NHÃN HÀNG CHƯA MUA (NV phủ thấp hơn mặt bằng team)'));
      items.add(srTable([
        [_h('STT'), _h('Nhãn hàng'), _h('Ngành hàng'), _h('KH chưa mua'), _h('% phủ NV'), _h('% phủ team')]
      ], [
        for (var i = 0; i < gap.length && i < 20; i++)
          [
            _c('${i + 1}'),
            _c(gap[i], b: true, al: 'l'),
            _c(_brCat[gap[i]] ?? ''),
            _c('${myKh.length - (brKh[gap[i]] ?? 0)}', b: true),
            _c(myKh.isNotEmpty ? '${((brKh[gap[i]] ?? 0) / myKh.length * 100).round()}%' : '–'),
            _c(nKh > 0 ? '${(_penBr[gap[i]]! / nKh * 100).round()}%' : '–'),
          ],
      ]));
    }
    items.addAll(_nvHv(name, 6));
    items.addAll(_nvCombo(n, 7));
    items.add(srPara(
        'Chỉ tiêu DS & THDS theo NV: file TARGETACTUAL BY STD SKU -BY SM (cùng logic báo cáo Performance; tháng này THDS lấy từ RPT). '
        'Nhãn hàng / độ phủ: KH đang thuộc NV (MCP) theo data-2 các tháng trước.',
        cap: true));
    return items;
  }
}
