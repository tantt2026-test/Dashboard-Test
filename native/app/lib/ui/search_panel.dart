import 'dart:async';
import 'dart:ffi';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:speech_to_text/speech_to_text.dart' as stt;

import 'qa_engine.dart';
import 'report_find.dart';
import 'report_view.dart';
import 'search_items.dart';
import 'nearby_page.dart' show NearbyNav;
import 'nearby_qa.dart';
import 'text_norm.dart';
import 'theme.dart';

/// Nút 🔍 trên thanh tiêu đề (cạnh nút Sáng/Tối): mở tab "🔍 TÌM KIẾM" (TAB_SEARCH).
/// HomeShell gán [SearchNav.open] để chuyển trang.
class SearchNav {
  static VoidCallback? open;

  /// Câu đang gõ để dựng lại khi quay về ô 🔍 (vd từ bản đồ lớn 📍).
  static String? restore;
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

/// Ô tìm kiếm + kết quả. [data] = item 'search' của App.py (build_search_index).
class SearchPanel extends StatefulWidget {
  final Map<String, dynamic> data;
  final bool wide;
  const SearchPanel({super.key, required this.data, required this.wide});

  @override
  State<SearchPanel> createState() => _SearchPanelState();
}

class _SearchPanelState extends State<SearchPanel> with SearchCalc {
  @override
  Map<String, dynamic> get data => widget.data;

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
  bool _pfLoading = false;
  int _pfSeq = 0;
  String? _viLocale;

  late final QaEngine _qa = QaEngine(widget.data, sKh, sNv, sMl);
  QaAnswer? _qaAns;
  NbQuery? _nbQ; // hỏi 📍 theo bán kính (vd "trong 300m CH nào có bán Vivant")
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
    final r = SearchNav.restore;
    SearchNav.restore = null;
    if (r != null && r.isNotEmpty) {
      _ctl.text = r;
      _onChanged(r);
    }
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
        try {
          _nbQ = NearbyNav.load == null ? null : parseNearbyQuery(v, _qa);
        } catch (_) {
          _nbQ = null;
        }
        if (_nbQ != null) _qaAns = null;
        if (_q.length >= 2 && _pfNv.isEmpty) _ensureDocs();
        // gõ đúng 1 Mã KH → mở luôn
        final exact = sKh.where((k) => fold('${k['c']}') == _q).toList();
        if (_q.isNotEmpty && exact.length == 1) _selKh = exact.first;
        final exNv = sNv.where((n) => fold('${n['n']}') == _q).toList();
        if (_q.isNotEmpty && exNv.length == 1) _selNv = exNv.first;
      });
    });
  }

  /// "Trần Minh Thành 08/12", "Thành 8/12", "hiệu suất Thơm ngày 7/12/2026" → NV + ngày.
  void _pfParse(String raw) {
    final (nvs, day) = pfQuery(raw);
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
      final its = pfItems(doc.$2, n);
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
              ReportItems(items: perfCatItems(_pfCat!.$2, n, 'tới ngày $usedLab'), wide: widget.wide),
            if (_pfDisp != null)
              ReportItems(
                  items: pfDispItems(_pfDisp!.$2, n, () {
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

  Widget _note(String t) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Text(t, style: TextStyle(fontSize: 12.5, color: mutedText(context), fontWeight: FontWeight.w600)),
      );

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
      children.add(ReportItems(items: khItems(_selKh!), wide: widget.wide));
    } else if (_selNv != null) {
      children.add(_back());
      final nm = '${_selNv!['n']}';
      final nvIts = nvItems(_selNv!);
      // thẻ NV + T MTD → 1. Tiến độ Performance (+ mức lương KPI) → 2. Theo ngành hàng → 3. Trưng bày → các mục cũ (từ 4)
      children.add(ReportItems(items: nvIts.take(1).toList(), wide: widget.wide));
      final ld = ReportSearch.load;
      if (ld != null) {
        // Luỹ kế tháng của NV (BC Hiệu suất bán hàng, mục 👤 NV): KPI / Thực đạt / Target / % đạt / Tiến độ + Combo, HV
        children.add(FutureBuilder<List<Map<String, dynamic>>?>(
          future: _futs['PERFORMANCE'] ??= ld('PERFORMANCE'),
          builder: (c, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return Text('⏳ Đang tải luỹ kế Performance…', style: TextStyle(color: mutedText(context)));
            }
            return ReportItems(items: nvPerfItems(snap.data, nm), wide: widget.wide);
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
                : perfCatItems(snap.data!, nm, 'luỹ kế tới ${widget.data['asof'] ?? ''}', tg: sTg, no: '2. ');
            return ReportItems(
                items: its.isNotEmpty
                    ? its
                    : [
                        srTitle('2. 📊 TỔNG HỢP TIẾN ĐỘ PERFORMANCE THEO NGÀNH HÀNG · $nm'),
                        srPara('Chưa có số liệu trong BC Performance.', cap: true),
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
                        srTitle('3. 🖼️ TRƯNG BÀY · $nm'),
                        srPara('Chưa có số liệu trong BC Trưng bày.', cap: true),
                      ]
                    : pfDispItems(snap.data!, nm, '${widget.data['asof'] ?? ''}', no: '3. '),
                wide: widget.wide);
          },
        ));
      }
      children.add(ReportItems(items: [
        for (final it in nvIts.skip(1))
          if (it['t'] == 'h') renumTitle(it, ReportSearch.load != null ? 3 : 0) else it
      ], wide: widget.wide));
    } else if (_q.isEmpty) {
      children.add(Text(
        'Gõ từ khoá bất kỳ (vd "hội viên", "trưng bày", "nhóm G") → dò tên + nội dung mọi báo cáo trong app.\n'
        'Tìm theo Mã KH / Tên KH → NV phụ trách, THDS các tháng, ngành hàng – nhãn hàng, đề xuất hàng chưa mua.\n'
        'Tìm theo Tên NV → tiến độ KPI tháng + mức lương KPI, THDS so Chỉ tiêu DS từng tháng, theo ngành hàng, nhãn hàng.\n'
        'Tên NV + ngày (vd "Thành 7/12") → chỉ số Performance (Hiệu suất bán hàng) + Trưng bày của NV ngày đó.\n'
        '${sKh.length} KH · ${sNv.length} NV · THDS ${sMl.join(', ')} · số liệu tới ${widget.data['asof'] ?? ''}',
        style: TextStyle(fontSize: 12.5, color: mutedText(context)),
      ));
      if (_qa.ok) children.add(_examples('Hoặc hỏi số liệu, ví dụ:'));
    } else if (_pfNv.isNotEmpty && _pfDay != null) {
      children.addAll(_pfView());
    } else {
      final nvHit = matchKeys(sNvKey, _q);
      final khHit = matchKeys(sKhKey, _q);
      final nb = _nbQ;
      if (nb != null) children.add(NearbyQaView(key: ValueKey(nb.sig), q: nb, query: _ctl.text));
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
        final n = sNv[i];
        children.add(_hitTile(Icons.person, '${n['n']}', 'Nhân viên bán hàng', () => setState(() => _selNv = n)));
      }
      for (final i in khHit.take(qa != null ? 5 : 40)) {
        final k = sKh[i];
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
          items.add(srPara('• ${t.$1.length > 220 ? '${t.$1.substring(0, 220)}…' : t.$1}'));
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
        if (tb.$1.isNotEmpty) items.add(srTitle(tb.$1));
        if (rowspan) {
          for (final i in idx.take(10)) {
            items.add(srPara('• ${[for (final c in body[i]) '${(c as Map)['x'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')}'));
          }
        } else {
          items.add({
            't': 'tbl',
            'h': tbl['h'],
            'b': [for (final i in idx.take(10)) body[i]],
            'fz': tbl['fz'] ?? 1,
          });
        }
        if (idx.length > 10) items.add(srPara('… còn ${idx.length - 10} dòng khớp, mở báo cáo để xem hết', cap: true));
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
            if (_q.isNotEmpty && matchKeys(sKhKey, _q).length + matchKeys(sNvKey, _q).length <= 1) {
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
}
