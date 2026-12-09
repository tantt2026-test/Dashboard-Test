import 'dart:async';
import 'dart:ffi';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:speech_to_text/speech_to_text.dart' as stt;

import 'qa_engine.dart';
import 'report_find.dart';
import 'report_view.dart';
import 'text_norm.dart';
import 'theme.dart';

/// Nút 🔍 trên thanh tiêu đề (cạnh nút Sáng/Tối): mở tab "🔍 TÌM KIẾM" (TAB_SEARCH).
/// HomeShell gán [SearchNav.open] để chuyển trang.
class SearchNav {
  static VoidCallback? open;
}

/// Ô 🔍 dò mọi báo cáo của tháng đang xem. HomeShell gán danh sách báo cáo, cách tải bản đã xuất, cách mở.
class ReportSearch {
  static List<(String, String)> reports = const []; // (mã, tên)
  static Future<List<Map<String, dynamic>>?> Function(String code)? load;
  /// Báo cáo [code] của ngày d/m(/y): trả (ngày thật sự lấy 'yyyy-mm-dd', items) — ngày chưa có → ngày gần nhất trước đó.
  static Future<(String, List<Map<String, dynamic>>)?> Function(String code, int d, int m, int? y)? loadAt;
  static void Function(String code)? open;
  static final Map<String, List<Map<String, dynamic>>> cache = {};
}

class SearchButton extends StatelessWidget {
  const SearchButton({super.key});

  @override
  Widget build(BuildContext context) => IconButton(
        tooltip: 'Tìm kiếm / hỏi số liệu',
        icon: const Icon(Icons.search),
        onPressed: () {
          final f = SearchNav.open;
          if (f != null) {
            f();
          } else {
            ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('Tháng này chưa có dữ liệu tìm kiếm')));
          }
        },
      );
}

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

Map<String, dynamic> _title(String t) => {
      't': 'h',
      'lv': 4,
      'r': [
        {'x': t}
      ]
    };

Map<String, dynamic> _para(String t, {bool cap = false}) => {
      't': 'p',
      'r': [
        {'x': t}
      ],
      if (cap) 'cap': 1,
    };

Map<String, dynamic> _tbl(List<List<Map<String, dynamic>>> h, List<List<Map<String, dynamic>>> b, {int fz = 1}) =>
    {'t': 'tbl', 'h': h, 'b': b, 'fz': fz};

/// Ô tìm kiếm + kết quả. [data] = item 'search' của App.py (build_search_index).
class SearchPanel extends StatefulWidget {
  final Map<String, dynamic> data;
  final bool wide;
  const SearchPanel({super.key, required this.data, required this.wide});

  @override
  State<SearchPanel> createState() => _SearchPanelState();
}

class _SearchPanelState extends State<SearchPanel> {
  final _ctl = TextEditingController();
  final _focus = FocusNode();
  Timer? _deb;
  String _q = '';
  Map<String, dynamic>? _selKh, _selNv;
  final _stt = stt.SpeechToText();
  bool _sttReady = false, _listening = false;
  // Tên NV + ngày → Performance (BC Hiệu suất bán hàng) của NV đó ngày đó (user chốt 08/12/2026)
  List<String> _pfNv = const [];
  (int, int, int?)? _pfDay;
  (String, List<Map<String, dynamic>>)? _pfDoc, _pfDisp, _pfCat;
  final Map<String, Future<List<Map<String, dynamic>>?>> _futs = {};
  Future<List<List<Map<String, dynamic>>?>>? _kpiFut; // 8 BC KPI lương (tải 1 lần, không nháy khi vẽ lại)
  bool _pfLoading = false;
  int _pfSeq = 0;
  String? _viLocale;

  late final List<Map<String, dynamic>> _kh =
      ((widget.data['kh'] as List?) ?? const []).cast<Map<String, dynamic>>();
  late final List<Map<String, dynamic>> _nv =
      ((widget.data['nv'] as List?) ?? const []).cast<Map<String, dynamic>>();
  late final List<String> _ml = ((widget.data['ml'] as List?) ?? const []).cast<String>();
  late final Map<String, String> _brCat =
      ((widget.data['br_cat'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v'));
  late final Map<String, int> _penCat =
      ((widget.data['pen_cat'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', (v as num).toInt()));
  late final Map<String, int> _penBr =
      ((widget.data['pen_br'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', (v as num).toInt()));
  late final List<String> _khKey = [for (final k in _kh) fold('${k['c']} ${k['n']}')];
  late final List<String> _nvKey = [for (final n in _nv) fold('${n['n']}')];
  late final QaEngine _qa = QaEngine(widget.data, _kh, _nv, _ml);
  QaAnswer? _qaAns;
  // dò nội dung mọi báo cáo
  final List<DocIdx> _docs = [];
  bool _docsStarted = false;
  int _docsTotal = 0, _docsDone = 0;

  Future<void> _ensureDocs() async {
    final load = ReportSearch.load;
    if (_docsStarted || load == null) return;
    _docsStarted = true;
    // MCP VISIT nặng nhất (~13 MB) → dò sau cùng
    final reps = ReportSearch.reports.where((r) => r.$1 != 'TAB_SEARCH').toList()
      ..sort((a, b) => (a.$1 == 'TAB_MCP' ? 1 : 0).compareTo(b.$1 == 'TAB_MCP' ? 1 : 0));
    _docsTotal = reps.length;
    var next = 0;
    Future<void> worker() async {
      while (next < reps.length) {
        final r = reps[next++];
        final items = await load(r.$1);
        if (!mounted) return;
        setState(() {
          _docsDone++;
          if (items != null && items.isNotEmpty) _docs.add(DocIdx(r.$1, r.$2, items));
        });
      }
    }

    await Future.wait([worker(), worker(), worker(), worker()]);
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _focus.requestFocus();
    });
  }

  @override
  void dispose() {
    _deb?.cancel();
    if (_listening) _stt.cancel();
    _ctl.dispose();
    _focus.dispose();
    super.dispose();
  }

  /// Giọng nói → chữ: '2 0 0 7 7 6 5' / '2.007.765' → '2007765' (đọc Mã KH), bỏ dấu câu cuối.
  static String _spoken(String t) => t
      .replaceAll(RegExp(r'(?<=\d)[\s.,-]+(?=\d)'), '')
      .replaceAll(RegExp(r'[.?!,]+$'), '')
      .trim();

  /// Windows: plugin giọng nói (SAPI) không có tiếng Việt và làm app văng → dùng "Gõ bằng giọng nói"
  /// có sẵn của Windows (Win + H, có tiếng Việt): đặt con trỏ vào ô tìm rồi bấm giùm Win + H.
  void _winVoiceTyping() {
    _focus.requestFocus();
    Future.delayed(const Duration(milliseconds: 150), () {
      try {
        final kb = DynamicLibrary.open('user32.dll').lookupFunction<
            Void Function(Uint8, Uint8, Uint32, IntPtr), void Function(int, int, int, int)>('keybd_event');
        const win = 0x5B, h = 0x48, up = 0x0002;
        kb(win, 0, 0, 0);
        kb(h, 0, 0, 0);
        kb(h, 0, up, 0);
        kb(win, 0, up, 0);
      } catch (_) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text('Bấm phím Windows + H rồi nói Mã KH / Tên KH / Tên NV.')));
      }
    });
  }

  Future<void> _mic() async {
    if (Platform.isWindows) {
      _winVoiceTyping();
      return;
    }
    if (_listening) {
      await _stt.stop();
      if (mounted) setState(() => _listening = false);
      return;
    }
    try {
      if (!_sttReady) {
        _sttReady = await _stt.initialize(
          onStatus: (s) {
            if ((s == 'done' || s == 'notListening') && mounted) setState(() => _listening = false);
          },
          onError: (e) {
            if (mounted) setState(() => _listening = false);
          },
        );
        if (_sttReady) {
          final ls = await _stt.locales();
          _viLocale = ls.where((l) => l.localeId.toLowerCase().startsWith('vi')).map((l) => l.localeId).firstOrNull;
        }
      }
    } catch (_) {
      _sttReady = false;
    }
    if (!mounted) return;
    if (!_sttReady) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text('Không bật được micro: máy chưa cấp quyền micro / nhận dạng giọng nói cho app KPI Dashboard.')));
      return;
    }
    setState(() => _listening = true);
    await _stt.listen(
      localeId: _viLocale,
      listenFor: const Duration(seconds: 20),
      pauseFor: const Duration(seconds: 3),
      listenOptions: stt.SpeechListenOptions(partialResults: true, listenMode: stt.ListenMode.search),
      onResult: (r) {
        if (!mounted) return;
        final t = _spoken(r.recognizedWords);
        _ctl.value = TextEditingValue(text: t, selection: TextSelection.collapsed(offset: t.length));
        _onChanged(t);
        if (r.finalResult) setState(() => _listening = false);
      },
    );
  }

  void _onChanged(String v) {
    _deb?.cancel();
    _deb = Timer(const Duration(milliseconds: 180), () {
      if (!mounted) return;
      setState(() {
        _q = fold(v.trim());
        _selKh = null;
        _selNv = null;
        try {
          _qaAns = _qa.answer(v);
        } catch (_) {
          _qaAns = null;
        }
        _pfParse(v);
        if (_pfNv.isNotEmpty) _qaAns = null;
        if (_q.length >= 2 && _pfNv.isEmpty) _ensureDocs();
        // gõ đúng 1 Mã KH → mở luôn
        final exact = _kh.where((k) => fold('${k['c']}') == _q).toList();
        if (_q.isNotEmpty && exact.length == 1) _selKh = exact.first;
        final exNv = _nv.where((n) => fold('${n['n']}') == _q).toList();
        if (_q.isNotEmpty && exNv.length == 1) _selNv = exNv.first;
      });
    });
  }

  static final _reDate = RegExp(r'(?<!\d)(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*(\d{2,4}))?(?!\d)');
  static const _pfStop = {'ngay', 'hom', 'performance', 'perf', 'hieu', 'suat', 'cua', 'nv', 'nhan', 'vien',
    'ket', 'qua', 'bao', 'cao', 'kpi', 'xem', 'cho', 'tao', 'toi', 'cac'};

  /// "Trần Minh Thành 08/12", "Thành 8/12", "hiệu suất Thơm ngày 7/12/2026" → NV + ngày.
  void _pfParse(String raw) {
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
        final names = <String>{for (final n in _nv) '${n['n']}'};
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
    final same = day != null && _pfDay != null && day == _pfDay;
    _pfNv = nvs.take(4).toList();
    if (day == null) {
      _pfDay = null;
      _pfDoc = null;
      _pfLoading = false;
      return;
    }
    if (same && (_pfDoc != null || _pfLoading)) return;
    _pfDay = day;
    _pfDoc = null;
    _pfDisp = null;
    _pfCat = null;
    final f = ReportSearch.loadAt;
    if (f == null) return;
    _pfLoading = true;
    final seq = ++_pfSeq;
    Future.wait([
      f('PERFORMANCE', day.$1, day.$2, day.$3),
      f('DISPLAY', day.$1, day.$2, day.$3).catchError((_) => null),
      f('PERF_CAT', day.$1, day.$2, day.$3).catchError((_) => null),
    ]).then((r) {
      if (!mounted || seq != _pfSeq) return;
      setState(() {
        _pfDoc = r[0];
        _pfDisp = r[1];
        _pfCat = r[2];
        _pfLoading = false;
      });
    });
  }

  /// Phần của 1 NV trong BC Hiệu suất bán hàng: thẻ ngày + luỹ kế tháng (mục thu gọn 👤 NV) + dòng NV ở các bảng.
  List<Map<String, dynamic>> _pfItems(List<Map<String, dynamic>> items, String name) {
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
  List<Map<String, dynamic>> _perfCatItems(List<Map<String, dynamic>> items, String name, String lab,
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
        _title('$no📊 TỔNG HỢP TIẾN ĐỘ PERFORMANCE THEO NGÀNH HÀNG · $name · $lab'),
        _tbl([
          [
            _h('Ngành hàng'), _h('Target (Tr)'), _h('Sell out (Tr)'), _h('% MTD'),
            if (tg != null) _h('Cần thêm để đúng tiến độ ${tg.round()}% (Tr)'),
          ]
        ], body),
        _para('Nguồn: BC 16. Performance (TARGETACTUAL BY STD SKU -BY SM).', cap: true),
      ];
    }
    return const [];
  }

  List<Map<String, dynamic>> _kpiLuongItems(List<List<Map<String, dynamic>>?> docs, String name,
      {String no = ''}) {
    const codes = ['TURNOVER', 'PC_BT', 'LPPC', 'ASO_ALL', 'ASO_FOCUS', 'ASO_FOCUS_2', 'PC_ON', 'LPPC_MEAT'];
    final body = <List<Map<String, dynamic>>>[];
    for (var d = 0; d < codes.length; d++) {
      final items = docs[d] ?? const <Map<String, dynamic>>[];
      var title = codes[d];
      for (final it in items) {
        if (it['t'] == 'h' && it['lv'] == 3) {
          title = [for (final r in (it['r'] as List? ?? const [])) '${(r as Map)['x'] ?? ''}'].join();
          title = title.split(RegExp(r'\s+-\s+THÁNG', caseSensitive: false)).first.trim();
          break;
        }
      }
      if (codes[d] == 'TURNOVER') title = 'TURNOVER - Doanh số';
      var salary = '–';
      for (final it in items) {
        if (it['t'] != 'p') continue;
        final tx = [for (final r in (it['r'] as List? ?? const [])) '${(r as Map)['x'] ?? ''}'].join();
        if (tx.startsWith('💰 Mức lương KPI:')) {
          salary = tx.substring(tx.indexOf(':') + 1).trim();
          break;
        }
      }
      var values = <String>['–', '–', '–', '–', '–'];
      Map<String, dynamic>? table;
      for (final it in items) {
        if (it['t'] != 'tbl') continue;
        final hs = (it['h'] as List? ?? const []).cast<List>();
        if (hs.isEmpty) continue;
        String x(Object? c) => '${(c as Map?)?['x'] ?? ''}'.trim();
        final flat = <String>[];
        var subAt = 0;
        for (final c in hs[0]) {
          final cell = (c as Map).cast<String, dynamic>();
          final label = x(cell);
          final rs = (cell['rs'] as num?)?.toInt() ?? 1;
          final cs = (cell['cs'] as num?)?.toInt() ?? 1;
          if (hs.length > 1 && rs != 2 && cs > 1) {
            for (var j = 0; j < cs; j++) {
              flat.add(subAt < hs[1].length ? x(hs[1][subAt]) : label);
              subAt++;
            }
          } else {
            flat.add(label);
            for (var j = 1; j < cs; j++) flat.add(label);
          }
        }
        final low = [for (final s in flat) s.toLowerCase()];
        if (low.contains('tên nvbh') && low.any((s) => s.contains('chỉ tiêu'))) {
          table = it;
          final target = low.indexWhere((s) => s.contains('chỉ tiêu'));
          final th = low.indexWhere((s) => s.contains('thực hiện') || s.contains('th ngày'), target + 1);
          final mtd = low.indexWhere((s) => s.contains('mtd') && !s.contains('%'), target + 1);
          final pct = low.indexWhere((s) => s.contains('% mtd'), target + 1);
          final gap = low.indexWhere((s) => s == 'gap', target + 1);
          values = [for (final i in [target, th, mtd, pct, gap]) i >= 0 ? '$i' : '–'];
          break;
        }
      }
      List? row;
      if (table != null) {
        for (final r in (table['b'] as List? ?? const [])) {
          if ((r as List).any((c) => '${(c as Map)['x'] ?? ''}'.trim() == name)) {
            row = r;
            break;
          }
        }
      }
      String val(int slot) {
        final i = int.tryParse(values[slot]);
        return i != null && row != null && i < row.length ? '${(row[i] as Map)['x'] ?? ''}'.trim() : '–';
      }
      final pctText = val(3);
      final pct = num.tryParse(pctText.replaceAll('%', '').trim());
      body.add([
        _c('${d + 1}'), _c(title, al: 'l', b: true), _c(salary, al: 'l'), _c(val(0)), _c(val(1)), _c(val(2)),
        _c(pctText, b: true, bg: pct == null ? null : _stdBg(pct / (_tg > 0 ? _tg : 100) * 100)), _c(val(4)),
      ]);
    }
    return [
      _title('${no}💰 TỔNG HỢP KPI LƯƠNG · $name · tháng'),
      _tbl([[
        _h('STT'), _h('KPI'), _h('Mức lương KPI'), _h('Chỉ tiêu'), _h('TH ngày'), _h('MTD'), _h('% MTD'), _h('GAP'),
      ]], body),
      _para('Số liệu luỹ kế tới ${widget.data['asof'] ?? ''} · % MTD tô màu so tiến độ ${_tg.round()}% · '
          'Nguồn: BC 1–8 (KPI lương tháng).', cap: true),
    ];
  }

  /// Trưng bày của 1 NV (BC Trưng bày cùng ngày): dòng tổng hợp, từng chương trình NV có CH đăng ký, chi tiết KH.
  List<Map<String, dynamic>> _pfDispItems(List<Map<String, dynamic>> items, String name, String day,
      {String no = ''}) {
    final tbls = [for (final it in items) if (it['t'] == 'tbl') it];
    String x(Object? c) => '${(c as Map?)?['x'] ?? ''}'.trim();
    List<List> rowsOf(Map it) => [
          for (final r in (it['b'] as List? ?? const []))
            if ((r as List).any((c) => x(c) == name)) r
        ];
    final out = <Map<String, dynamic>>[_title('$no🖼️ TRƯNG BÀY · $name · tới ngày $day')];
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
          out.add(_para('Theo từng chương trình (chỉ CT có CH đăng ký):'));
          out.add(_tbl([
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
    if (!any) out.add(_para('NV không có CH đăng ký trưng bày.', cap: true));
    return out;
  }

  List<Widget> _pfView() {
    final d = _pfDay!;
    final want = '${d.$1.toString().padLeft(2, '0')}/${d.$2.toString().padLeft(2, '0')}';
    final out = <Widget>[];
    if (_pfLoading) {
      out.add(Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Text('⏳ Đang tải Performance ngày $want…', style: TextStyle(color: mutedText(context))),
      ));
      return out;
    }
    final doc = _pfDoc;
    if (doc == null) {
      out.add(_note('Chưa có báo cáo Hiệu suất bán hàng ngày $want (tháng đó chưa xuất / mất mạng).'));
      return out;
    }
    final used = doc.$1.split('-');
    final usedLab = used.length == 3 ? '${used[2]}/${used[1]}' : doc.$1;
    if (usedLab != want) {
      out.add(_note('Chưa có số ngày $want → hiện ngày gần nhất có data: $usedLab.'));
    }
    for (final n in _pfNv) {
      final its = _pfItems(doc.$2, n);
      out.add(Card(
        margin: const EdgeInsets.symmetric(vertical: 5),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(10, 4, 10, 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            InkWell(
              onTap: () => ReportSearch.open?.call('PERFORMANCE'),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(children: [
                  const Icon(Icons.insights, size: 18, color: Brand.blue),
                  const SizedBox(width: 6),
                  Expanded(
                      child: Text('PERFORMANCE · $n · ngày $usedLab',
                          style: const TextStyle(fontWeight: FontWeight.w800, color: Brand.blue))),
                  const Text('Mở BC ›', style: TextStyle(color: Brand.blue, fontSize: 12.5)),
                ]),
              ),
            ),
            if (its.isEmpty)
              const Text('NV không có số liệu trong báo cáo ngày này.')
            else
              ReportItems(items: its, wide: widget.wide),
            if (_pfCat != null)
              ReportItems(items: _perfCatItems(_pfCat!.$2, n, 'tới ngày $usedLab'), wide: widget.wide),
            if (_pfDisp != null)
              ReportItems(
                  items: _pfDispItems(_pfDisp!.$2, n, () {
                    final u = _pfDisp!.$1.split('-');
                    return u.length == 3 ? '${u[2]}/${u[1]}' : _pfDisp!.$1;
                  }()),
                  wide: widget.wide),
          ]),
        ),
      ));
    }
    return out;
  }

  /// Tiêu đề "N. …" → "N+[by]. …"
  Map<String, dynamic> _renum(Map<String, dynamic> h, int by) {
    if (by == 0) return h;
    final r = [for (final x in (h['r'] as List? ?? const [])) (x as Map).cast<String, dynamic>()];
    if (r.isEmpty) return h;
    final m = RegExp(r'^(\d+)\.').firstMatch('${r.first['x'] ?? ''}');
    if (m == null) return h;
    final tx = '${r.first['x']}';
    return {...h, 'r': [{...r.first, 'x': '${int.parse(m.group(1)!) + by}${tx.substring(m.group(1)!.length)}'}, ...r.skip(1)]};
  }

  Widget _note(String t) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Text(t, style: TextStyle(fontSize: 12.5, color: mutedText(context), fontWeight: FontWeight.w600)),
      );

  List<int> _match(List<String> keys) {
    if (_q.isEmpty) return const [];
    final words = _q.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
    return [
      for (var i = 0; i < keys.length; i++)
        if (words.every(keys[i].contains)) i
    ];
  }

  @override
  Widget build(BuildContext context) {
    final dark = isDark(context);
    final field = TextField(
      controller: _ctl,
      focusNode: _focus,
      onChanged: _onChanged,
      textInputAction: TextInputAction.search,
      decoration: InputDecoration(
        prefixIcon: const Icon(Icons.search),
        hintText: _listening
            ? 'Đang nghe… đọc Mã KH, Tên KH, Tên NV hoặc câu hỏi'
            : 'Gõ bất kỳ: tên báo cáo, Mã / Tên KH, Tên NV, SP… hoặc hỏi "DS Omachi theo NV" (🎤 nói)',
        isDense: true,
        filled: true,
        fillColor: dark ? Brand.darkTileBg : Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
        suffixIcon: Row(mainAxisSize: MainAxisSize.min, children: [
          if (_ctl.text.isNotEmpty)
            IconButton(
              icon: const Icon(Icons.clear),
              onPressed: () {
                _ctl.clear();
                _onChanged('');
              },
            ),
          IconButton(
            tooltip: _listening ? 'Đang nghe… bấm để dừng' : 'Tìm bằng giọng nói',
            icon: Icon(_listening ? Icons.mic : Icons.mic_none,
                color: _listening ? Colors.red : null),
            onPressed: _mic,
          ),
        ]),
      ),
    );
    final children = <Widget>[field, const SizedBox(height: 10)];
    if (_selKh != null) {
      children.add(_back());
      children.add(ReportItems(items: _khItems(_selKh!), wide: widget.wide));
    } else if (_selNv != null) {
      children.add(_back());
      final nm = '${_selNv!['n']}';
      final nvIts = _nvItems(_selNv!);
      // KPI lương tháng → 1. Tiến độ Performance → 2. Theo ngành hàng → các mục cũ (đánh số lại từ 4)
      children.add(ReportItems(items: nvIts.take(1).toList(), wide: widget.wide));
      final ld = ReportSearch.load;
      if (ld != null) {
        const kpiCodes = ['TURNOVER', 'PC_BT', 'LPPC', 'ASO_ALL', 'ASO_FOCUS', 'ASO_FOCUS_2', 'PC_ON', 'LPPC_MEAT'];
        children.add(FutureBuilder<List<List<Map<String, dynamic>>?>>(
          future: _kpiFut ??=
              Future.wait(kpiCodes.map((code) => (_futs[code] ??= ld(code)).catchError((_) => null))),
          builder: (c, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return Text('⏳ Đang tải KPI lương…', style: TextStyle(color: mutedText(context)));
            }
            return ReportItems(items: _kpiLuongItems(snap.data ?? const [], nm, no: '1. '), wide: widget.wide);
          },
        ));
        // Luỹ kế tháng của NV (BC Hiệu suất bán hàng, mục 👤 NV): KPI / Thực đạt / Target / % đạt / Tiến độ + Combo, HV
        children.add(FutureBuilder<List<Map<String, dynamic>>?>(
          future: _futs['PERFORMANCE'] ??= ld('PERFORMANCE'),
          builder: (c, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return Text('⏳ Đang tải luỹ kế Performance…', style: TextStyle(color: mutedText(context)));
            }
            final ch = <Map<String, dynamic>>[];
            for (final it in snap.data ?? const <Map<String, dynamic>>[]) {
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
            return ReportItems(items: [
              _title('2. 📈 TIẾN ĐỘ PERFORMANCE · $nm'),
              if (ch.isEmpty) _para('Chưa có số liệu luỹ kế trong BC Hiệu suất bán hàng.', cap: true),
              ...ch,
            ], wide: widget.wide);
          },
        ));
        children.add(FutureBuilder<List<Map<String, dynamic>>?>(
          future: _futs['PERF_CAT'] ??= ld('PERF_CAT'),
          builder: (c, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return Text('⏳ Đang tải tổng hợp Performance…', style: TextStyle(color: mutedText(context)));
            }
            final its = snap.data == null
                ? const <Map<String, dynamic>>[]
                : _perfCatItems(snap.data!, nm, 'luỹ kế tới ${widget.data['asof'] ?? ''}', tg: _tg, no: '3. ');
            return ReportItems(
                items: its.isNotEmpty
                    ? its
                    : [
                        _title('3. 📊 TỔNG HỢP TIẾN ĐỘ PERFORMANCE THEO NGÀNH HÀNG · $nm'),
                        _para('Chưa có số liệu trong BC Performance.', cap: true),
                      ],
                wide: widget.wide);
          },
        ));
        children.add(FutureBuilder<List<Map<String, dynamic>>?>(
          future: _futs['DISPLAY'] ??= ld('DISPLAY'),
          builder: (c, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return Text('⏳ Đang tải trưng bày…', style: TextStyle(color: mutedText(context)));
            }
            return ReportItems(
                items: snap.data == null
                    ? [
                        _title('4. 🖼️ TRƯNG BÀY · $nm'),
                        _para('Chưa có số liệu trong BC Trưng bày.', cap: true),
                      ]
                    : _pfDispItems(snap.data!, nm, '${widget.data['asof'] ?? ''}', no: '4. '),
                wide: widget.wide);
          },
        ));
      }
      children.add(ReportItems(items: [
        for (final it in nvIts.skip(1))
          if (it['t'] == 'h') _renum(it, ReportSearch.load != null ? 4 : 0) else it
      ], wide: widget.wide));
    } else if (_q.isEmpty) {
      children.add(Text(
        'Gõ từ khoá bất kỳ (vd "hội viên", "trưng bày", "nhóm G") → dò tên + nội dung mọi báo cáo trong app.\n'
        'Tìm theo Mã KH / Tên KH → NV phụ trách, THDS các tháng, ngành hàng – nhãn hàng, đề xuất hàng chưa mua.\n'
        'Tìm theo Tên NV → bảng KPI lương tháng, THDS so Chỉ tiêu DS từng tháng, theo ngành hàng, nhãn hàng.\n'
        'Tên NV + ngày (vd "Thành 7/12") → chỉ số Performance (Hiệu suất bán hàng) + Trưng bày của NV ngày đó.\n'
        '${_kh.length} KH · ${_nv.length} NV · THDS ${_ml.join(', ')} · số liệu tới ${widget.data['asof'] ?? ''}',
        style: TextStyle(fontSize: 12.5, color: mutedText(context)),
      ));
      if (_qa.ok) children.add(_examples('Hoặc hỏi số liệu, ví dụ:'));
    } else if (_pfNv.isNotEmpty && _pfDay != null) {
      children.addAll(_pfView());
    } else {
      final nvHit = _match(_nvKey);
      final khHit = _match(_khKey);
      final qa = _qaAns;
      if (qa != null) {
        children.add(ReportItems(items: qa.items, wide: widget.wide));
        if (nvHit.isNotEmpty || khHit.isNotEmpty) {
          children.add(Padding(
            padding: const EdgeInsets.only(top: 12, bottom: 2),
            child: Text('KH / NV có tên khớp:', style: TextStyle(fontSize: 12.5, color: mutedText(context))),
          ));
        }
      }
      final words = DocIdx.words(_q);
      final rptHit = [
        for (final r in ReportSearch.reports)
          if (r.$1 != 'TAB_SEARCH' && DocIdx.hit(' ${DocIdx.words(r.$2).join(' ')}', words)) r
      ];
      for (final r in rptHit) {
        children.add(_hitTile(Icons.description_outlined, r.$2, 'Báo cáo · bấm để mở', () => ReportSearch.open?.call(r.$1)));
      }
      for (final i in nvHit.take(qa != null ? 3 : 10)) {
        final n = _nv[i];
        children.add(_hitTile(Icons.person, '${n['n']}', 'Nhân viên bán hàng', () => setState(() => _selNv = n)));
      }
      for (final i in khHit.take(qa != null ? 5 : 40)) {
        final k = _kh[i];
        children.add(_hitTile(Icons.storefront, '${k['c']} – ${k['n']}',
            'NV: ${(k['nv'] as String?)?.isNotEmpty == true ? k['nv'] : '–'}${k['mcp'] == 1 ? '' : ' · ngoài MCP'}',
            () => setState(() => _selKh = k)));
      }
      if (words.isNotEmpty && _q.length >= 2 && (qa == null || words.length <= 3)) {
        children.addAll(_contentHits(words, rptHit.isNotEmpty || nvHit.isNotEmpty || khHit.isNotEmpty || qa != null));
      }
      if (qa == null && khHit.length > 40) {
        children.add(Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text('… còn ${khHit.length - 40} KH, gõ thêm để lọc gọn',
              style: TextStyle(fontSize: 12, color: mutedText(context))),
        ));
      }
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
  }

  /// Kết quả dò trong nội dung mọi báo cáo: tiêu đề / đoạn chữ / dòng bảng có đủ các chữ đã gõ.
  List<Widget> _contentHits(List<String> words, bool hasOther) {
    final out = <Widget>[];
    var nRpt = 0;
    for (final d in _docs) {
      final items = <Map<String, dynamic>>[];
      var nText = 0;
      for (final t in d.texts) {
        if (nText < 4 && DocIdx.hit(t.$2, words)) {
          items.add(_para('• ${t.$1.length > 220 ? '${t.$1.substring(0, 220)}…' : t.$1}'));
          nText++;
        }
      }
      var nTbl = 0;
      for (final tb in d.tables) {
        if (nTbl >= 3) break;
        final idx = [
          for (var i = 0; i < tb.$3.length; i++)
            if (DocIdx.hit(tb.$3[i], words)) i
        ];
        if (idx.isEmpty) continue;
        nTbl++;
        final tbl = tb.$2;
        final body = (tbl['b'] as List).cast<List>();
        final rowspan = body.any((r) => r.any((c) => (((c as Map)['rs'] as int?) ?? 1) > 1));
        if (tb.$1.isNotEmpty) items.add(_title(tb.$1));
        if (rowspan) {
          for (final i in idx.take(10)) {
            items.add(_para('• ${[for (final c in body[i]) '${(c as Map)['x'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')}'));
          }
        } else {
          items.add({
            't': 'tbl',
            'h': tbl['h'],
            'b': [for (final i in idx.take(10)) body[i]],
            'fz': tbl['fz'] ?? 1,
          });
        }
        if (idx.length > 10) items.add(_para('… còn ${idx.length - 10} dòng khớp, mở báo cáo để xem hết', cap: true));
      }
      if (items.isEmpty) continue;
      nRpt++;
      out.add(Card(
        margin: const EdgeInsets.symmetric(vertical: 5),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(10, 4, 10, 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            InkWell(
              onTap: () => ReportSearch.open?.call(d.code),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(children: [
                  const Icon(Icons.description_outlined, size: 18, color: Brand.blue),
                  const SizedBox(width: 6),
                  Expanded(child: Text(d.name, style: const TextStyle(fontWeight: FontWeight.w800, color: Brand.blue))),
                  const Text('Mở ›', style: TextStyle(color: Brand.blue, fontSize: 12.5)),
                ]),
              ),
            ),
            ReportItems(items: items, wide: widget.wide),
          ]),
        ),
      ));
    }
    final loading = _docsDone < _docsTotal;
    final head = <Widget>[
      Padding(
        padding: const EdgeInsets.only(top: 14, bottom: 2),
        child: Text(
          '🔎 Trong nội dung các báo cáo: ${nRpt == 0 ? (loading ? 'đang dò' : 'không thấy') : '$nRpt báo cáo có'}'
          '${loading ? ' · đã dò $_docsDone/$_docsTotal báo cáo…' : ''}',
          style: TextStyle(fontSize: 12.5, color: mutedText(context), fontWeight: FontWeight.w600),
        ),
      ),
    ];
    if (nRpt == 0 && !loading && !hasOther) {
      head.add(const Text('Không tìm thấy trong tên báo cáo, KH / NV, nội dung báo cáo, cũng chưa hiểu câu hỏi.'));
      if (_qa.ok) head.add(_examples('Thử hỏi kiểu:'));
    }
    return [...head, ...out];
  }

  /// Câu hỏi mẫu (App.py QA_EXAMPLES): bấm → điền vào ô tìm.
  Widget _examples(String title) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: TextStyle(fontSize: 12.5, color: mutedText(context), fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final e in _qa.examples)
              ActionChip(
                label: Text(e, style: const TextStyle(fontSize: 12.5)),
                visualDensity: VisualDensity.compact,
                onPressed: () {
                  _ctl.value = TextEditingValue(text: e, selection: TextSelection.collapsed(offset: e.length));
                  _onChanged(e);
                },
              ),
          ]),
        ]),
      );

  Widget _back() => Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          icon: const Icon(Icons.arrow_back, size: 18),
          label: const Text('Kết quả tìm'),
          onPressed: () => setState(() {
            _selKh = null;
            _selNv = null;
            if (_q.isNotEmpty && _match(_khKey).length + _match(_nvKey).length <= 1) {
              _ctl.clear();
              _q = '';
            }
          }),
        ),
      );

  Widget _hitTile(IconData icon, String title, String sub, VoidCallback onTap) => Card(
        margin: const EdgeInsets.symmetric(vertical: 3),
        child: ListTile(
          dense: true,
          leading: Icon(icon, color: Brand.blue),
          title: Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
          subtitle: Text(sub),
          trailing: const Icon(Icons.chevron_right),
          onTap: onTap,
        ),
      );

  List<num> _nums(Object? v) => [for (final x in (v as List? ?? const [])) x as num];

  num get _tg => (widget.data['tg'] as num?) ?? 100;
  List<String> get _hvl => ((widget.data['hvl'] as List?) ?? const ['', '']).map((e) => '$e').toList();
  List<List<String>> get _cbp => [
        for (final x in (widget.data['cbp'] as List? ?? const [])) [for (final y in x as List) '$y']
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
    final out = <Map<String, dynamic>>[_title('$no. ${('${widget.data['hvname'] ?? 'HỘI VIÊN'}').toUpperCase()} – SO SÁNH ${_hvl[0]} / ${_hvl[1]}')];
    if (hv == null && hp == null) {
      out.add(_para('KH không thuộc chương trình Hội viên tháng ${_hvl[1]} và ${_hvl[0]}.', cap: true));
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
    out.add(_tbl([
      [_h('Tháng'), _h('Member type'), _h('CT (Tr)'), _h('TH (Tr)'), _h('% TH'), _h('GAP 100%'), _h('Nhóm'), _h('Brand chưa mua')]
    ], [
      row(_hvl[0], hp, 100),
      row('${_hvl[1]} (tới ${widget.data['asof'] ?? ''})', hv, _tg),
    ]));
    if (hv != null && hp != null) {
      final pT = (hv['t'] as num) > 0 ? (hv['a'] as num) / (hv['t'] as num) * 100 : 0;
      final pP = (hp['t'] as num) > 0 ? (hp['a'] as num) / (hp['t'] as num) * 100 : 0;
      out.add(_para(
          '${_hvl[1]}: % TH ${pT.round()}% so tiến độ ${_tg.round()}% · ${_hvl[0]} cả tháng ${pP.round()}% · '
          'CT ${_hvl[1]} ${(hv['t'] as num) >= (hp['t'] as num) ? 'tăng' : 'giảm'} ${_tr(((hv['t'] as num) - (hp['t'] as num)).abs())} Tr so ${_hvl[0]}.',
          cap: true));
    }
    final cap = k['cap'] as List?;
    if (hv != null && cap != null && cap.isNotEmpty) out.addAll(_khCap(hv, cap));
    return out;
  }

  // ----- Cap trần 13 SP trọng yếu (CV 549) của 1 KH, tháng T -----
  List<Map<String, dynamic>> _khCap(Map hv, List cap) {
    final names = (widget.data['capn'] as Map?) ?? const {};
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
      _para('Chi tiết DS MTD ${_hvl[1]} (tới ${widget.data['asof'] ?? ''}) – chặn trần 13 SP trọng yếu (đồng):'),
      _tbl([
        [_h('DS ${_hvl[1]} MTD'), _h('DS 13 SP trọng yếu'), _h('Trong Cap'), _h('GAP Cap trần'), _h('Vượt Cap trần'), _h('DS tính thưởng')]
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
      _para('Chi tiết từng SP trong nhóm Cap trần:'),
      _tbl([
        [_h('Mã STD'), _h('Sản phẩm'), _h('Chỉ tiêu tháng'), _h('Cap (115% CT)'), _h('DS MTD'), _h('GAP Cap trần'), _h('Vượt Cap trần')]
      ], [
        ...rows,
        [_c('TỔNG', b: true), _c('', b: true), _c(d(sumCt), b: true), _c(d(sumCap), b: true), _c(d(sumDs), b: true),
          _c(d(sumGap), b: true), _c(d(sumEx), b: true)],
      ], fz: 2),
      _para('GAP Cap trần (xanh): còn được bán thêm tới trần · Vượt Cap trần (đỏ): DS vượt trần không tính thưởng. '
          'Cap = file RAW TRACKING CAP TRẦN (Roundup 115% CT theo MOQ); SP không có CT → Cap = MOQ.', cap: true),
    ];
    return out;
  }

  // ----- Hội viên tổng quan NV -----
  List<Map<String, dynamic>> _nvHv(String name, int no) {
    final out = <Map<String, dynamic>>[
      _title('$no. ${('${widget.data['hvname'] ?? 'HỘI VIÊN'}').toUpperCase()} – TỔNG QUAN ${_hvl[0]} / ${_hvl[1]}')
    ];
    List<Map<String, dynamic>> agg(String key, String lab, num tg) {
      var n = 0;
      num t = 0, a = 0;
      final cnt = <String, int>{};
      for (final k in _kh) {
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
    out.add(_tbl([
      [_h('Tháng', rs: 2), _h('Số KH', rs: 2), _h('CT (Tr)', rs: 2), _h('TH (Tr)', rs: 2), _h('% TH', rs: 2), _h('GAP 100%', rs: 2), _h('Số KH theo nhóm', cs: 7)],
      [for (final l in _letters) _h(l, bg: _letterColor[l])],
    ], [
      agg('hvp', _hvl[0], 100),
      agg('hv', '${_hvl[1]} (tới ${widget.data['asof'] ?? ''})', _tg),
    ]));
    // từng KH Hội viên của NV: % TH T-1 so T
    final rows = <List<Map<String, dynamic>>>[];
    final ks = _kh.where((k) => (k['hv'] as Map?)?['nv'] == name || (k['hvp'] as Map?)?['nv'] == name).toList()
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
        _c(hv == null ? '–' : _pct(aT, tT), b: true, bg: hv == null ? null : _bgTg(aT, tT, _tg)),
        _c(hv == null || tT <= aT ? '–' : _tr(tT - aT)),
        _gCell(hv?['g']),
        _c('${hv?['nb'] ?? ''}'.isEmpty ? '–' : '${hv?['nb']}', al: 'l'),
      ]);
    }
    if (rows.isNotEmpty) {
      out.add(_tbl([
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
    final out = <Map<String, dynamic>>[_title('$no. COMBO – SO SÁNH ${_hvl[0]} / ${_hvl[1]} (tới ${widget.data['asof'] ?? ''})')];
    final keys = ((widget.data['cbk'] as List?) ?? const []).map((e) => '$e').toList();
    final months = [('cb1', _hvl[0]), ('cb', _hvl[1])];
    final chs = ['OFF', 'ON'].where((ch) => months.any((m) => (n[m.$1] as Map?)?[ch] != null)).toList();
    if (chs.isNotEmpty) {
      out.add(_tbl([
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
      out.add(_para(
          'Target / MTD CH: số CH trong DS Combo / số CH đã có ĐH Combo · Chỉ tiêu DS, TH DS: nghìn đồng (như báo cáo Combo). '
          'Màu %: > 100% tím · 75–100% xanh · 50–<75% cam · 25–<50% vàng · < 25% đỏ.',
          cap: true));
    }
    // theo từng chương trình: hàng = CT, cột = tháng (Số KH · Đã TG · Chưa TG · %)
    final agg = <String, Map<String, List<int>>>{}; // khoá CT → tháng → [số KH, đã tham gia]
    final label = <String, int>{}; // khoá CT → chỉ số tên (ưu tiên tháng T)
    final orders = <String, List<num>>{}; // mã KH → [ĐH T-1, ĐH T]
    for (final (key, lab) in months) {
      for (final k in _kh) {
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
      out.add(_tbl([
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
      final byCode = {for (final k in _kh) '${k['c']}': k};
      final codes = orders.keys.toList()
        ..sort((x, y) => (orders[y]![1] * 1000 + orders[y]![0]).compareTo(orders[x]![1] * 1000 + orders[x]![0]));
      out.add(_para('KH có ĐH Combo ${_hvl[0]} / ${_hvl[1]} (${codes.length} KH):'));
      out.add(_tbl([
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
      out.add(_para('Ô đỏ: KH có ĐH Combo ${_hvl[0]} nhưng ${_hvl[1]} chưa có.', cap: true));
    }
    return out;
  }

  // Đã tham gia = có ĐH Combo trong tháng (cùng logic báo cáo ĐH Combo) hoặc file Combo ghi "Đã tham gia"
  bool _joined(Map? c, List p) => ((c?['n'] as num?) ?? 0) > 0 || '${p[1]}'.startsWith('Đã');

  // ----- Combo của 1 KH: tháng T-1 và tháng T (header 2 tầng) -----
  List<Map<String, dynamic>> _khCombo(Map<String, dynamic> k, int no) {
    final out = <Map<String, dynamic>>[_title('$no. COMBO – SO SÁNH ${_hvl[0]} / ${_hvl[1]}')];
    final c1 = k['cb1'] as Map?, c0 = k['cb'] as Map?;
    if (c1 == null && c0 == null) {
      out.add(_para('KH không có trong DS Combo và chưa có ĐH Combo ở ${_hvl[0]} và ${_hvl[1]}.', cap: true));
      return out;
    }
    final months = [(_hvl[0], c1), ('${_hvl[1]} (tới ${widget.data['asof'] ?? ''})', c0)];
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
    out.add(_tbl([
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
      out.add(_tbl([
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
  List<Map<String, dynamic>> _khItems(Map<String, dynamic> k) {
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
          'l': 'THDS ${_ml.isNotEmpty ? '${_ml.first}–${_ml.last}' : ''}',
          'v': '${_tr(a.fold<num>(0, (s, x) => s + x))} Tr',
          's': ['${widget.data['rr'] ?? 'RR'}: ${_tr(k['rr'] as num? ?? 0)} Tr / tháng'],
          'c': '#22543d',
          'bg': '#f0fff4'
        },
      ]
    });
    // 1. THDS các tháng
    items.add(_title('1. THDS CÁC THÁNG (triệu đồng)'));
    items.add(_tbl([
      [_h('Chỉ số'), for (final m in _ml) _h(m), _h('${widget.data['rr'] ?? 'RR'}')]
    ], [
      [_c('THDS', b: true), for (final v in a) _c(_tr(v)), _c(_tr(k['rr'] as num? ?? 0), b: true)]
    ]));
    // 2. Ngành hàng
    final cat = ((k['cat'] as Map?) ?? const {}).map((x, v) => MapEntry('$x', (v as num)));
    final catTot = cat.values.fold<num>(0, (s, x) => s + x);
    final cats = cat.keys.toList()..sort((x, y) => cat[y]!.compareTo(cat[x]!));
    items.add(_title('2. THDS THEO NGÀNH HÀNG (${_ml.isNotEmpty ? '${_ml.first}–${_ml.last}' : ''})'));
    if (cats.isEmpty) {
      items.add(_para('Chưa phát sinh doanh số.', cap: true));
    } else {
      items.add(_tbl([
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
    items.add(_title('3. THDS THEO NHÃN HÀNG (${_ml.length > 1 ? '${_ml.first}–${_ml[_ml.length - 2]}' : ''})'));
    if (brs.isEmpty) {
      items.add(_para('Chưa phát sinh doanh số theo nhãn hàng.', cap: true));
    } else {
      final brTot = br.values.fold<num>(0, (s, x) => s + x);
      items.add(_tbl([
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
    final nKh = _kh.length;
    final missCat = _penCat.keys.where((c) => !cat.containsKey(c)).toList()
      ..sort((x, y) => _penCat[y]!.compareTo(_penCat[x]!));
    final missBr = _penBr.keys.where((b) => !br.containsKey(b)).toList()
      ..sort((x, y) => _penBr[y]!.compareTo(_penBr[x]!));
    items.add(_title('4. ĐỀ XUẤT – NGÀNH HÀNG CHƯA MUA'));
    items.add(missCat.isEmpty
        ? _para('KH đã mua đủ các ngành hàng.', cap: true)
        : _tbl([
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
    items.add(_title('5. ĐỀ XUẤT – NHÃN HÀNG CHƯA MUA (phổ biến nhất trong team)'));
    items.add(missBr.isEmpty
        ? _para('KH đã mua đủ các nhãn hàng.', cap: true)
        : _tbl([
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
    items.add(_para(
        'THDS: data-2 (DS sau CK, đã bỏ dòng trùng) các tháng trước + RPT tháng này tới ${widget.data['asof'] ?? ''}. '
        'Nhãn hàng chỉ có ở các tháng trước (RPT không có cột nhãn hàng). Đề xuất xếp theo số KH trong team đã mua.',
        cap: true));
    return items;
  }

  // ----- Chi tiết ĐH tháng T-1 & T của 1 KH (App.py _search_orders, user chốt 08/12/2026) -----
  List<Map<String, dynamic>> _khOrders(Map<String, dynamic> k, int no) {
    final ml = [for (final x in (widget.data['odm'] as List? ?? const [])) '$x'];
    if (ml.length < 2) return const [];
    final pn = [for (final x in (widget.data['odp'] as List? ?? const [])) '$x'];
    final ods = (k['odl'] as List? ?? const []).cast<List>();
    String d(num v) => _fmtNum(v * 1000);
    final out = <Map<String, dynamic>>[_title('$no. CHI TIẾT ĐƠN HÀNG ${ml[0]} & ${ml[1]}')];
    if (ods.isEmpty) {
      out.add(_para('KH chưa có đơn hàng nào trong ${ml[0]} và ${ml[1]} (đã bỏ đơn hủy).', cap: true));
      return out;
    }
    final n = [0, 0], v = [0, 0];
    for (final o in ods) {
      final m = (o[0] as num).toInt();
      n[m]++;
      v[m] += (o[4] as num).toInt();
    }
    out.add(_tbl([
      [_h('Tháng'), _h('Số ĐH'), _h('Tổng tiền (đồng)'), _h('TB / ĐH (đồng)')]
    ], [
      for (final m in [1, 0])
        [
          _c(m == 1 ? '${ml[1]} (tới ${widget.data['asof'] ?? ''})' : ml[0], b: true),
          _c('${n[m]}', b: true),
          _c(d(v[m]), b: true),
          _c(n[m] > 0 ? d((v[m] / n[m]).round()) : '–'),
        ]
    ]));
    out.add(_para('Bấm từng đơn để xem sản phẩm. Mới nhất ở trên, đã bỏ đơn hủy.', cap: true));
    for (final o in ods) {
      final lines = (o[6] as List).cast<List>();
      out.add({
        't': 'exp',
        'title': '${ml[(o[0] as num).toInt()]} · ${o[1]} · ${d(o[4] as num)} đ · ${o[3]} · ${lines.length} SP · ${o[2]}',
        'ch': [
          _para('NV: ${o[5]}', cap: true),
          _tbl([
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
  List<Map<String, dynamic>> _nvItems(Map<String, dynamic> n) {
    final name = '${n['n']}';
    final a = _nums(n['a']), t = _nums(n['t']);
    final myKh = _kh.where((k) => k['nv'] == name).toList();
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
          'l': _ml.isNotEmpty ? _ml.last : '',
          'v': '${_tr(lastA)} / ${_tr(lastT)} Tr',
          's': ['% TH ${_pct(lastA, lastT)}'],
          'c': '#22543d',
          'bg': '#f0fff4'
        },
      ]
    });
    // 1. THDS vs Chỉ tiêu từng tháng
    items.add(_title('1. THDS SO CHỈ TIÊU DOANH SỐ TỪNG THÁNG (triệu đồng)'));
    if (n['noperf'] == 1) {
      items.add(_para('NV chưa có dòng trong file TARGETACTUAL BY STD SKU -BY SM (báo cáo Performance).', cap: true));
    }
    items.add(_tbl([
      [_h('Chỉ số'), for (final m in _ml) _h(m)]
    ], [
      [_c('Chỉ tiêu DS', b: true), for (final v in t) _c(_tr(v))],
      [_c('THDS', b: true), for (final v in a) _c(_tr(v), b: true)],
      [
        _c('% TH', b: true),
        for (var i = 0; i < a.length; i++) _c(_pct(a[i], t[i]), b: true, bg: _pctBg(a[i], t[i], i == a.length - 1 ? _tg : 100))
      ],
      [_c('Còn thiếu', b: true), for (var i = 0; i < a.length; i++) _c(t[i] > a[i] ? _tr(t[i] - a[i]) : '–')],
    ]));
    // 2. Ngành hàng × tháng
    final cat = ((n['cat'] as Map?) ?? const {}).cast<String, dynamic>();
    if (cat.isNotEmpty) {
      final cats = cat.keys.toList()
        ..sort((x, y) => (_nums(cat[y]['t']).fold<num>(0, (s, v) => s + v))
            .compareTo(_nums(cat[x]['t']).fold<num>(0, (s, v) => s + v)));
      items.add(_title('2. THDS / CHỈ TIÊU THEO NGÀNH HÀNG (triệu đồng)'));
      items.add(_tbl([
        [_h('Ngành hàng', rs: 2), for (final m in _ml) _h(m, cs: 3)],
        [for (final _ in _ml) ...[_h('CT'), _h('TH'), _h('%')]],
      ], [
        for (final c in cats)
          [
            _c(c, b: true, al: 'l'),
            for (var i = 0; i < _ml.length; i++) ...() {
              final ca = _nums(cat[c]['a']), ct = _nums(cat[c]['t']);
              final av = i < ca.length ? ca[i] : 0, tv = i < ct.length ? ct[i] : 0;
              return [_c(_tr(tv)), _c(_tr(av)), _c(_pct(av, tv), b: true, bg: _pctBg(av, tv, i == _ml.length - 1 ? _tg : 100))];
            }(),
          ],
        [
          _c('TỔNG', b: true),
          for (var i = 0; i < _ml.length; i++) ...[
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
      items.add(_title('3. THDS THEO NHÃN HÀNG (KH của NV, ${_ml.length > 1 ? '${_ml.first}–${_ml[_ml.length - 2]}' : ''})'));
      items.add(_tbl([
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
    final nKh = _kh.length;
    final catKh = <String, int>{};
    for (final k in myKh) {
      for (final c in ((k['cat'] as Map?) ?? const {}).keys) {
        catKh['$c'] = (catKh['$c'] ?? 0) + 1;
      }
    }
    final cats2 = _penCat.keys.toList()..sort((x, y) => _penCat[y]!.compareTo(_penCat[x]!));
    items.add(_title('4. ĐỀ XUẤT – NGÀNH HÀNG CHƯA MUA (số KH của NV chưa mua)'));
    items.add(_tbl([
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
      items.add(_title('5. ĐỀ XUẤT – NHÃN HÀNG CHƯA MUA (NV phủ thấp hơn mặt bằng team)'));
      items.add(_tbl([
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
    items.add(_para(
        'Chỉ tiêu DS & THDS theo NV: file TARGETACTUAL BY STD SKU -BY SM (cùng logic báo cáo Performance; tháng này THDS lấy từ RPT). '
        'Nhãn hàng / độ phủ: KH đang thuộc NV (MCP) theo data-2 các tháng trước.',
        cap: true));
    return items;
  }
}
