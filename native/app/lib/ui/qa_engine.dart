// Hỏi đáp trong ô 🔍 Tìm kiếm: hiểu câu hỏi tiếng Việt bằng từ khoá (bộ từ khoá do App.py gửi kèm
// dữ liệu → sửa cách hỏi không cần build lại app), rồi tính số chính xác tại máy từ dữ liệu tìm kiếm.
import 'text_norm.dart';

String qaNorm(String s) =>
    fold(s).replaceAll(RegExp(r"[^a-z0-9%]+"), ' ').replaceAll(RegExp(r'\s+'), ' ').trim();

class _Prod {
  final String label;
  final Set<int> groups;
  final String? cat; // alias trỏ đúng 1 ngành hàng → dùng được Chỉ tiêu theo ngành (Performance)
  _Prod(this.label, this.groups, this.cat);
}

class QaAnswer {
  final List<Map<String, dynamic>> items;
  QaAnswer(this.items);
}

class QaEngine {
  final List<Map<String, dynamic>> kh;
  final List<Map<String, dynamic>> nv;
  final List<String> ml;
  final num tg;
  late final List<List<String>> grp; // [tên nhóm STD, nhãn, ngành]
  late final Map<String, String> catVn;
  late final List<String> examples;
  // cụm từ (đã chuẩn hoá) → loại: 'v:<khoá>' / 'p:<chỉ số>' / 'n:<chỉ số>'
  final List<MapEntry<String, String>> _phrases = [];
  final List<_Prod> _prods = [];
  final List<List<String>> _nvAlias = []; // mỗi alias → danh sách tên NV
  final Set<String> _names = {}; // tên KH / NV (chuẩn hoá): gõ đúng tên → tìm tên, không hỏi đáp
  late final Map<int, int> _monthIx; // tháng (6..12) → vị trí trong ml
  // Trưng bày: tên CT, lượt đăng ký [mã KH, tên KH, NV, chỉ số CT, mức ĐK, số bộ ảnh, thứ VT], từ khoá → CT
  List<String> _tbProgs = const [];
  List<List> _tbRows = const [];
  final List<MapEntry<String, List<String>>> _tbKw = [];
  bool ok = false;

  /// Kết quả tách câu hỏi lần gần nhất (để bộ kiểm tra tự động soi; app không dùng).
  Map<String, dynamic>? lastParse;
  List<MapEntry<String, String>> get phrases => _phrases;

  QaEngine(Map<String, dynamic> data, this.kh, this.nv, this.ml)
      : tg = (data['tg'] as num?) ?? 100 {
    final qa = data['qa'];
    if (qa is! Map || qa['grp'] is! List) {
      grp = const [];
      catVn = const {};
      examples = const [];
      _monthIx = const {};
      return;
    }
    grp = [for (final g in qa['grp'] as List) [for (final x in g as List) '$x']];
    catVn = ((qa['catvn'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v'));
    examples = [for (final e in (qa['ex'] as List? ?? const [])) '$e'];
    _monthIx = {};
    for (var i = 0; i < ml.length; i++) {
      final m = RegExp(r'T(\d+)').firstMatch(ml[i]);
      if (m != null) _monthIx[int.parse(m.group(1)!)] = i;
    }
    // --- sản phẩm: nhóm STD, nhãn, ngành, tên gọi khác
    final brands = <String>{for (final g in grp) if (g[1].isNotEmpty) g[1]};
    final cats = <String>{for (final g in grp) if (g[2].isNotEmpty) g[2]};
    Set<int> where(bool Function(List<String>) f) => {for (var i = 0; i < grp.length; i++) if (f(grp[i])) i};
    void addProd(String alias, _Prod p) {
      final a = qaNorm(alias);
      if (a.isEmpty || p.groups.isEmpty) return;
      // cùng cụm từ: cái thêm sau thắng (tên gọi khác > ngành > nhãn > nhóm SP), vd "xúc xích cao bồi" = cả nhãn
      _phrases.removeWhere((x) => x.key == a && x.value.startsWith('p:'));
      _prods.add(p);
      _phrases.add(MapEntry(a, 'p:${_prods.length - 1}'));
    }

    for (var i = 0; i < grp.length; i++) {
      addProd(grp[i][0], _Prod(grp[i][0], {i}, null));
    }
    for (final b in brands) {
      addProd(b, _Prod(b, where((g) => g[1] == b), null));
    }
    for (final c in cats) {
      final p = _Prod(catVn[c] ?? c, where((g) => g[2] == c), c);
      addProd(c, p);
      if (catVn[c] != null) addProd(catVn[c]!, p);
    }
    final alias = (qa['alias'] as Map?) ?? const {};
    alias.forEach((k, v) {
      final ts = [for (final x in v as List) '$x'];
      final gs = <int>{};
      String? cat;
      for (final t in ts) {
        if (cats.contains(t)) {
          gs.addAll(where((g) => g[2] == t));
          cat = ts.length == 1 ? t : null;
        } else if (brands.contains(t)) {
          gs.addAll(where((g) => g[1] == t));
        } else {
          final nt = qaNorm(t);
          final tw = nt.split(' ');
          // khớp đủ chữ, không cần đúng thứ tự (vd "Mì trộn Omachi Tô" ↔ "Mì Omachi trộn tô xốt spaghetti")
          gs.addAll(where((g) {
            final gn = qaNorm(g[0]);
            if (gn.contains(nt)) return true;
            final gw = gn.split(' ').toSet();
            return tw.length >= 2 && tw.every(gw.contains);
          }));
        }
      }
      final lab = cat != null ? (catVn[cat] ?? cat) : (ts.length == 1 ? ts.first : '$k');
      addProd('$k', _Prod(lab, gs, cat));
    });
    // --- từ khoá câu hỏi
    final voc = (qa['vocab'] as Map?) ?? const {};
    voc.forEach((k, v) {
      for (final w in v as List) {
        final a = qaNorm('$w');
        if (a.isNotEmpty) _phrases.add(MapEntry(a, 'v:$k'));
      }
    });
    // --- tên NV: cả tên, 2 chữ cuối, chữ cuối
    final names = <String>{for (final n in nv) '${n['n']}', for (final k in kh) if ('${k['nv'] ?? ''}'.isNotEmpty) '${k['nv']}'};
    _names.addAll(names.map(qaNorm));
    for (final x in kh) {
      final n = qaNorm('${x['n'] ?? ''}');
      if (n.isNotEmpty) _names.add(n);
    }
    final am = <String, Set<String>>{};
    for (final n in names) {
      final w = qaNorm(n).split(' ');
      for (final a in {w.join(' '), if (w.length >= 2) w.sublist(w.length - 2).join(' '), w.last}) {
        if (a.length >= 2) am.putIfAbsent(a, () => {}).add(n);
      }
    }
    am.forEach((a, ns) {
      _nvAlias.add(ns.toList()..sort());
      _phrases.add(MapEntry(a, 'n:${_nvAlias.length - 1}'));
    });
    // dài trước; bằng nhau: từ thường (stop) > NV > SP > từ khoá
    int pri(String t) => t == 'v:stop' ? -1 : (t.startsWith('n:') ? 0 : (t.startsWith('p:') ? 1 : 2));
    _phrases.sort((a, b) {
      final c = b.key.length.compareTo(a.key.length);
      return c != 0 ? c : pri(a.value).compareTo(pri(b.value));
    });
    final tb = qa['tb'];
    if (tb is Map && tb['r'] is List) {
      _tbProgs = [for (final x in tb['p'] as List) '$x'];
      _tbRows = [for (final x in tb['r'] as List) x as List];
      ((tb['kw'] as Map?) ?? const {}).forEach((k, v) {
        _tbKw.add(MapEntry(qaNorm('$k'), [for (final x in v as List) qaNorm('$x')]));
      });
      _tbKw.sort((a, b) => b.key.length.compareTo(a.key.length));
    }
    ok = grp.isNotEmpty;
  }

  int get _cur => ml.length - 1;

  /// Sản phẩm dài nhất nhắc trong câu (nhãn / nhóm SP / ngành / tên gọi khác) — dùng cho hỏi 📍 theo bán kính.
  /// brands: các nhãn; groups: tên nhóm STD; single: câu nhắc đúng 1 nhóm STD (không phải cả nhãn / ngành).
  ({Set<String> brands, Set<String> groups, String label, bool single, String phrase, bool alias})? productIn(String q) {
    if (!ok) return null;
    final t = ' ${qaNorm(q)} ';
    for (final p in _phrases) {
      if (!p.value.startsWith('p:') || !t.contains(' ${p.key} ')) continue;
      var pr = _prods[int.parse(p.value.substring(2))];
      // nhắc cả nhãn nhưng kèm chữ của 1 nhóm SP ("Omachi tô" → nhóm "Mì Omachi Tô"; bỏ chữ đầu 'mì', 'nước'…)
      if (pr.groups.length > 1) {
        final sub = [
          for (final g in pr.groups)
            if (() {
              final w = qaNorm(grp[g][0]).split(' ');
              return w.length > 2 && w.skip(1).every((x) => t.contains(' $x '));
            }())
              g,
        ];
        if (sub.length == 1) pr = _Prod(grp[sub.first][0], {sub.first}, null);
      }
      final br = {for (final g in pr.groups) grp[g][1]}..remove('');
      final gs = {for (final g in pr.groups) grp[g][0]};
      return (
        brands: br,
        groups: gs,
        label: pr.label,
        single: pr.groups.length == 1 && qaNorm(grp[pr.groups.first][0]) == qaNorm(pr.label),
        phrase: p.key,
        // tên gọi khác gom nhiều nhóm SP (vd "mì tô") — không phải cả nhãn / cả ngành
        alias: pr.cat == null && pr.groups.length > 1 && !br.any((b) => qaNorm(b) == qaNorm(pr.label)),
      );
    }
    return null;
  }

  // ================= hiểu câu hỏi =================
  QaAnswer? answer(String q) {
    if (!ok) return null;
    var t = ' ${qaNorm(q)} ';
    lastParse = null;
    if (t.trim().isEmpty) return null;
    String? khCode;
    for (final m in RegExp(r' (\d{6,9}) ').allMatches(t)) {
      final c = m.group(1)!;
      if (kh.any((k) => '${k['c']}' == c)) {
        khCode = c;
        t = t.replaceFirst(' $c ', ' | ');
        break;
      }
    }
    int? topN;
    final tm = RegExp(r' top (\d{1,3}) ').firstMatch(t);
    if (tm != null) {
      topN = int.parse(tm.group(1)!);
      t = t.replaceFirst(tm.group(0)!, ' | top | ');
    } else {
      // "10 kh mua nhiều nhất", "5 nv …" → top N
      final tn = RegExp(r'(?<! thang| t| ngay) (\d{1,3}) (?=(?:kh|khach|khach hang|nv|nhan vien|ban|sp|san pham|cua hang|tiem|nhan|nganh) )')
          .firstMatch(t);
      // "Wake up 247 bạn nào…": 247 là tên SP, không phải top 247
      if (tn != null &&
          !_phrases.any((p) => p.value.startsWith('p:') && ' ${p.key}'.endsWith(' ${tn.group(1)}') && t.contains(' ${p.key} '))) {
        topN = int.parse(tn.group(1)!);
        t = t.replaceFirst(tn.group(0)!, ' | top | ');
      }
    }
    // "so (với) T11", "so sánh T11 với T10" → tháng sau "so / với" là kỳ so sánh (lấy chỗ cuối câu;
    // bỏ "doanh số T11": "số" bỏ dấu cũng là "so")
    int? baseMonth;
    final bms = RegExp(t.contains(' so sanh ')
            ? r'(?<!doanh) (?:so voi|so|voi|vs) (?:t|thang) ?(\d{1,2})(?= )'
            : r'(?<!doanh) (?:so voi|so|vs) (?:t|thang) ?(\d{1,2})(?= )')
        .allMatches(t)
        .toList();
    final bm = bms.isEmpty ? null : bms.last;
    if (bm != null && _monthIx[int.parse(bm.group(1)!)] != null) {
      baseMonth = _monthIx[int.parse(bm.group(1)!)];
      t = t.replaceFirst(bm.group(0)!, ' | ');
    }
    final months = <int>[];
    final badMonths = <int>[];
    for (final m in RegExp(r' (?:t|thang) ?(\d{1,2})(?= )').allMatches(t).toList()) {
      final mo = int.parse(m.group(1)!);
      final ix = _monthIx[mo];
      if (ix != null) {
        if (!months.contains(ix)) months.add(ix);
      } else {
        badMonths.add(mo);
      }
    }
    t = t.replaceAll(RegExp(r' (?:t|thang) ?\d{1,2}(?= )'), ' | ');
    final keys = <String>{};
    final prods = <_Prod>[];
    final nvSet = <String>{};
    for (final ph in _phrases) {
      final pat = ' ${ph.key} ';
      while (t.contains(pat)) {
        t = t.replaceFirst(pat, ' | ');
        final v = ph.value;
        if (v.startsWith('v:')) {
          keys.add(v.substring(2));
          // "giảm mạnh nhất", "tăng nhiều" → có ý so sánh với kỳ trước
          if ((v == 'v:top' || v == 'v:bot') && RegExp(r'\b(tang|giam)\b').hasMatch(ph.key)) keys.add('cmp');
        } else if (v.startsWith('p:')) {
          final p = _prods[int.parse(v.substring(2))];
          if (!prods.any((x) => x.label == p.label)) prods.add(p);
        } else {
          nvSet.addAll(_nvAlias[int.parse(v.substring(2))]);
        }
      }
    }
    if (baseMonth != null) keys.add('cmp');
    // "mì Omachi": bỏ cụm rộng (ngành Mì) khi đã có cụm hẹp nằm trong nó (nhãn Omachi)
    prods.removeWhere((p) => prods.any((o) =>
        !identical(o, p) && o.groups.length < p.groups.length && p.groups.containsAll(o.groups)));
    lastParse = {
      'keys': keys,
      'prods': [for (final p in prods) p.label],
      'nvs': nvSet,
      'kh': khCode,
      'months': months,
      'base': baseMonth,
      'left': t.replaceAll('|', ' ').replaceAll(RegExp(r'\s+'), ' ').trim(),
    };
    const metricKeys = {'ds', 'ct', 'pct', 'od', 'kh', 'chua', 'rot', 'top', 'bot', 'cmp', 'cur', 'prev', 'ngay',
      'by_nv', 'by_kh', 'by_br', 'by_cat', 'by_grp', 'by_m', 'tb', 'tb_dk', 'tb_chup', 'tb_chua', 'tb_6', 'tb_lt6',
      'by_ct', 'by_muc'};
    final hasIntent = keys.any(metricKeys.contains) || prods.isNotEmpty || months.isNotEmpty || topN != null;
    if (!hasIntent) return null; // chỉ gõ tên NV / Mã KH / tên KH → tìm kiếm thường
    // có ý hỏi rõ (chỉ số, kỳ, xếp hạng…) hay chỉ là tên SP / tên NV lẫn trong tên KH ("Cà Phê Cô Loan")
    final strong = keys.any((x) => metricKeys.contains(x) && x != 'by_kh' && x != 'by_nv') ||
        months.isNotEmpty ||
        topN != null;
    final left = '${lastParse!['left']}';
    if (!strong && left.isNotEmpty) return null; // còn chữ lạ, không có ý hỏi → tìm tên KH
    // gõ đúng tên 1 KH / NV → tìm tên (trừ khi chỉ là đúng 1 tên SP, vd "Cafe")
    final whole = qaNorm(q);
    if (_names.contains(whole) && !(prods.length == 1 && nvSet.isEmpty && keys.isEmpty && left.isEmpty)) {
      return null;
    }
    // chỉ 'kh'/'nv' trơn (vd "kh Cô Thoa") mà không có gì khác → tìm thường
    if (prods.isEmpty && months.isEmpty && topN == null &&
        keys.difference({'by_kh', 'by_nv', 'team'}).isEmpty) {
      return null;
    }
    const tbKeys = {'tb', 'tb_dk', 'tb_chup', 'tb_chua', 'tb_6', 'tb_lt6'};
    if (keys.any(tbKeys.contains) && _tbRows.isNotEmpty) {
      return _display(keys, nvSet, khCode, qaNorm(q), topN);
    }
    return _run(_Q(
      keys: keys,
      prods: prods,
      nvs: nvSet,
      kh: khCode,
      months: months,
      baseMonth: baseMonth,
      badMonths: badMonths,
      topN: topN,
    ));
  }

  // ================= tính =================
  QaAnswer _run(_Q q) {
    final notes = <String>[];
    final k = q.keys;
    final cur = _cur;
    // --- kỳ
    var sel = [...q.months]..sort();
    if (q.baseMonth != null) {
      sel = [q.baseMonth!, sel.isNotEmpty ? sel.last : cur];
    } else if (sel.isEmpty) {
      if (k.contains('prev') && !k.contains('cur')) {
        sel = [cur - 1];
      } else if (k.contains('prev') && k.contains('cur')) {
        sel = [cur - 1, cur];
      } else {
        sel = [cur];
      }
    } else if (k.contains('cur') && !sel.contains(cur)) {
      sel = [...sel, cur]..sort();
    }
    if (q.badMonths.isNotEmpty) notes.add('Không có số tháng ${q.badMonths.join(', ')} (chỉ có ${ml.join(', ')}).');
    if (k.contains('ngay')) notes.add('Hỏi đáp tính theo tháng (tháng này là MTD); số theo ngày / tuần xem báo cáo Weekly.');
    final series = k.contains('by_m');
    int a = sel.last; // kỳ chính
    int? b; // kỳ so sánh
    if (!series) {
      if (sel.length >= 2) {
        b = sel.first;
        if (b == a) b = null;
      } else if (k.contains('cmp') || k.contains('rot') || (q.kh != null && q.months.isEmpty)) {
        b = a - 1 >= 0 ? a - 1 : null;
      }
    }
    // --- chỉ số
    String metric = 'ds';
    if (k.contains('chua')) {
      metric = 'chua';
    } else if (k.contains('rot')) {
      metric = 'rot';
    } else if (k.contains('pct') || (k.contains('ds') && k.contains('ct'))) {
      metric = 'pct'; // "doanh số / chỉ tiêu" = % đạt chỉ tiêu
    } else if (k.contains('ct') && !k.contains('ds')) {
      metric = 'ct';
    } else if (k.contains('kh')) {
      metric = 'kh';
    } else if (k.contains('od')) {
      metric = 'od';
    }
    // --- sản phẩm
    final Set<int>? gset = q.prods.isEmpty ? null : {for (final p in q.prods) ...p.groups};
    final catOnly = q.prods.isNotEmpty && q.prods.every((p) => p.cat != null);
    final prodLab = q.prods.map((p) => p.label).join(' + ');
    // --- nhóm theo
    String? by;
    for (final x in const ['by_kh', 'by_grp', 'by_br', 'by_cat', 'by_nv']) {
      if (k.contains(x)) {
        by = x.substring(3);
        break;
      }
    }
    if (series) by = 'm';
    if (metric == 'chua' || metric == 'rot') by = 'kh';
    if (by == null) {
      if (q.kh != null) {
        by = gset != null ? 'grp' : null;
      } else if (q.nvs.length == 1) {
        by = gset != null ? 'grp' : (metric == 'kh' || metric == 'od' ? null : 'cat');
      } else {
        by = 'nv';
      }
    }
    if (metric == 'od' && gset != null) {
      notes.add('Số đơn không tách theo sản phẩm → hiện Số KH mua.');
      metric = 'kh';
    }
    if (metric == 'od' && (by == 'br' || by == 'cat' || by == 'grp')) {
      notes.add('Số đơn không tách theo nhãn / ngành → hiện Số KH mua.');
      metric = 'kh';
    }
    final official = (metric == 'ds' || metric == 'ct' || metric == 'pct') &&
        (gset == null || catOnly) &&
        q.kh == null &&
        (by == null || by == 'nv' || by == 'cat' || by == 'm');
    // chỉ tiêu theo nhóm SP của từng NV (nv['gt'], nếu data có) → nhãn / SP cũng có Chỉ tiêu, % TH
    final hasGt = !official && q.kh == null && !series && by != 'kh' && by != null && nv.any((n) => n['gt'] is Map);
    if ((metric == 'ct' || metric == 'pct') && !official && !hasGt) {
      notes.add('Chỉ tiêu chỉ có theo NV × ngành hàng (báo cáo Performance) → hiện Doanh số.');
      metric = 'ds';
    }
    final desc = !k.contains('bot');
    final limit = q.topN ?? ((k.contains('top') || k.contains('bot')) && by != 'nv' ? 10 : (by == 'kh' ? 50 : 1000));

    // ---- mô tả "Hiểu là"
    final mName = const {
      'ds': 'Doanh số', 'ct': 'Chỉ tiêu DS', 'pct': '% TH Chỉ tiêu', 'od': 'Số đơn', 'kh': 'Số KH mua',
      'chua': 'KH chưa mua', 'rot': 'KH rớt (kỳ trước có mua, kỳ này chưa)',
    }[metric]!;
    final byName = const {
      'nv': 'theo NV', 'kh': 'theo KH', 'br': 'theo nhãn hàng', 'cat': 'theo ngành hàng', 'grp': 'theo nhóm SP',
      'm': 'từng tháng',
    };
    final und = [
      mName,
      if (prodLab.isNotEmpty) prodLab,
      if (q.nvs.isNotEmpty) 'NV ${q.nvs.join(', ')}',
      if (q.kh != null) 'KH ${q.kh}',
      series ? 'các tháng' : (b != null ? '${ml[a]} so ${ml[b]}' : ml[a]),
      if (by != null) byName[by]!,
      if (k.contains('top') || k.contains('bot') || q.topN != null)
        '${desc ? 'cao' : 'thấp'} → ${desc ? 'thấp' : 'cao'}${q.topN != null ? ' (top ${q.topN})' : ''}',
    ].join(' · ');

    final items = <Map<String, dynamic>>[
      {
        't': 'h',
        'lv': 4,
        'r': [
          {'x': '🤖 $und'}
        ]
      }
    ];
    if (metric == 'chua' || metric == 'rot') {
      items.addAll(_khList(metric, q, gset, prodLab, a, b, limit));
    } else if (official) {
      items.addAll(_official(metric, q, catOnly ? {for (final p in q.prods) p.cat!} : null, by, series, a, b, desc,
          limit, k.contains('top') || k.contains('bot')));
    } else {
      items.addAll(_cube(metric, q, gset, by, series, a, b, desc, limit, k.contains('top') || k.contains('bot'), hasGt));
    }
    for (final n in notes) {
      items.add(_p('⚠ $n'));
    }
    return QaAnswer(items);
  }

  // ---- Trưng bày (như Báo cáo Trưng bày) ----
  QaAnswer _display(Set<String> keys, Set<String> nvs, String? kh, String whole, int? topN) {
    final k = {...keys};
    final notes = <String>[];
    // chương trình: từ khoá trong câu → CT có tên chứa cụm tương ứng; nhiều từ khoá → CT khớp tất cả
    final pn = [for (final p in _tbProgs) ' ${qaNorm(p)} '];
    var t = ' $whole ';
    final sets = <Set<int>>[];
    final hit = <String>[];
    for (final kw in _tbKw) {
      if (!t.contains(' ${kw.key} ')) continue;
      t = t.replaceFirst(' ${kw.key} ', ' | ');
      hit.add(kw.key);
      sets.add({
        for (var i = 0; i < pn.length; i++)
          if (kw.value.any((v) => pn[i].contains(' $v '))) i
      });
    }
    if (hit.any((h) => h.contains('khach') || h.split(' ').contains('kh'))) k.remove('by_kh');
    Set<int>? sel;
    if (sets.isNotEmpty) {
      sel = sets.reduce((a, b) => a.intersection(b));
      if (sel.isEmpty) {
        sel = sets.reduce((a, b) => a.union(b));
        if (sel.isNotEmpty) notes.add('Không có CT khớp đủ các từ "${hit.join(', ')}" → lấy CT khớp 1 trong các từ.');
      }
      if (sel.isEmpty) {
        notes.add('Không có CT trưng bày nào khớp "${hit.join(', ')}" → tính tất cả CT.');
        sel = null;
      }
    }
    final rows = [
      for (final r in _tbRows)
        if ((nvs.isEmpty || nvs.contains('${r[2]}')) &&
            (kh == null || '${r[0]}' == kh) &&
            (sel == null || sel.contains(r[3] as int)))
          r
    ];
    int anh(List r) => (r[5] as num).toInt();
    final ctLab = sel == null
        ? 'tất cả CT'
        : (sel.length <= 3 ? [for (final i in sel) _tbProgs[i]].join(' + ') : '${sel.length} CT');
    String? by;
    if (k.contains('by_ct')) {
      by = 'ct';
    } else if (k.contains('by_muc')) {
      by = 'muc';
    } else if (k.contains('by_nv')) {
      by = 'nv';
    } else if (k.contains('by_kh')) {
      by = 'kh';
    }
    // danh sách KH: chưa chụp / chưa đủ 6 bộ (trừ khi hỏi theo NV / CT / mức) hoặc hỏi "KH nào"
    final listMode = by == 'kh' || (by == null && (k.contains('tb_chua') || k.contains('tb_lt6')));
    final what = k.contains('tb_chua')
        ? 'chưa chụp ảnh'
        : k.contains('tb_lt6')
            ? 'chưa đủ 6 bộ ảnh'
            : k.contains('tb_6')
                ? 'đủ ≥ 6 bộ ảnh'
                : k.contains('tb_chup')
                    ? 'đã chụp ảnh'
                    : '';
    final und = [
      'Trưng bày',
      if (what.isNotEmpty) 'CH $what',
      ctLab,
      if (nvs.isNotEmpty) 'NV ${nvs.join(', ')}',
      if (kh != null) 'KH $kh',
      listMode
          ? 'danh sách KH'
          : const {'ct': 'theo chương trình', 'muc': 'theo mức ĐK', 'nv': 'theo NV'}[by ?? 'nv']!,
      if (k.contains('top') || k.contains('bot') || topN != null)
        '${k.contains('bot') ? 'thấp → cao' : 'cao → thấp'}${topN != null ? ' (top $topN)' : ''}',
    ].join(' · ');
    final items = <Map<String, dynamic>>[
      {
        't': 'h',
        'lv': 4,
        'r': [
          {'x': '🤖 $und'}
        ]
      }
    ];
    if (listMode) {
      bool keep(List r) => k.contains('tb_chua')
          ? anh(r) < 1
          : k.contains('tb_lt6')
              ? anh(r) < 6
              : k.contains('tb_6')
                  ? anh(r) >= 6
                  : k.contains('tb_chup')
                      ? anh(r) >= 1
                      : true;
      final ls = rows.where(keep).toList()
        ..sort((a, b) {
          final c = '${a[2]}'.compareTo('${b[2]}');
          return c != 0 ? c : anh(a).compareTo(anh(b));
        });
      final lim = topN ?? 200;
      items.add(_p('${ls.length} lượt CH${what.isEmpty ? ' đăng ký' : ' $what'} / ${rows.length} lượt đăng ký'
          '${ls.length > lim ? ' · hiện $lim' : ''}.'));
      if (ls.isNotEmpty) {
        items.add({
          't': 'tbl',
          'h': [
            [_hc('#'), _hc('Mã KH'), _hc('Tên KH'), _hc('NV'), _hc('Chương trình'), _hc('Mức ĐK'), _hc('Số bộ ảnh'),
              _hc('Thứ VT')]
          ],
          'b': [
            for (var i = 0; i < ls.length && i < lim; i++)
              [
                _cc('${i + 1}', al: 'c'),
                _cc('${ls[i][0]}'),
                _cc('${ls[i][1]}', al: 'l'),
                _cc('${ls[i][2]}', al: 'l'),
                _cc(_tbProgs[ls[i][3] as int], al: 'l'),
                _cc('${ls[i][4]}'),
                _cc('${anh(ls[i])}', b: true, fg: anh(ls[i]) >= 6 ? '#38a169' : (anh(ls[i]) < 1 ? '#e53e3e' : null)),
                _cc('${ls[i][6]}'),
              ]
          ],
          'fz': 3,
        });
      }
    } else {
      String keyOf(List r) => switch (by) {
            'ct' => _tbProgs[r[3] as int],
            'muc' => '${r[4]}'.isEmpty ? '(trống)' : '${r[4]}',
            _ => '${r[2]}',
          };
      final agg = <String, List<int>>{}; // [ĐK, đã chụp, >= 6]
      for (final r in rows) {
        final e = agg.putIfAbsent(keyOf(r), () => [0, 0, 0]);
        e[0]++;
        if (anh(r) >= 1) e[1]++;
        if (anh(r) >= 6) e[2]++;
      }
      double pc(int a, int b) => b > 0 ? a / b * 100 : 0;
      final keysL = agg.keys.toList();
      final ranked = k.contains('top') || k.contains('bot');
      double sortV(List<int> e) => k.contains('tb_6') || k.contains('tb_lt6')
          ? pc(e[2], e[0])
          : (k.contains('tb_dk') && !k.contains('tb_chup') && !k.contains('tb_chua') ? e[0].toDouble() : pc(e[1], e[0]));
      keysL.sort((a, b) {
        final va = sortV(agg[a]!), vb = sortV(agg[b]!);
        // mặc định như báo cáo: % chưa chụp cao trước (= % đã chụp thấp trước); "top" → cao trước
        final desc = ranked ? !k.contains('bot') : (k.contains('tb_dk') && !k.contains('tb_chup') && !k.contains('tb_chua'));
        final c = desc ? vb.compareTo(va) : va.compareTo(vb);
        return c != 0 ? c : agg[b]![0].compareTo(agg[a]![0]);
      });
      final show = keysL.take(topN ?? 1000).toList();
      List<Map<String, dynamic>> row(String no, String key, List<int> e) => [
            _cc(no, al: 'c'),
            _cc(key, al: 'l', b: true),
            _cc('${e[0]}', b: true),
            _cc('${e[1]}'),
            _cc(_pctS(pc(e[1], e[0])), b: true, bg: _bg(e[1], e[0])),
            _cc('${e[0] - e[1]}', fg: e[0] - e[1] > 0 ? '#e53e3e' : null),
            _cc(_pctS(pc(e[0] - e[1], e[0]))),
            _cc('${e[2]}'),
            _cc(_pctS(pc(e[2], e[0])), b: true, bg: _bg(e[2], e[0])),
          ];
      final body = [for (var i = 0; i < show.length; i++) row('${i + 1}', show[i], agg[show[i]]!)];
      if (keysL.length > 1) {
        final tot = [0, 0, 0];
        for (final e in agg.values) {
          for (var j = 0; j < 3; j++) {
            tot[j] += e[j];
          }
        }
        body.add(row('', 'TỔNG', tot));
      }
      if (body.isEmpty) {
        items.add(_p('Không có CH đăng ký trưng bày phù hợp.'));
      } else {
        items.add({
          't': 'tbl',
          'h': [
            [
              _hc('#'),
              _hc(by == 'ct' ? 'Chương trình' : (by == 'muc' ? 'Mức ĐK' : 'Tên NV')),
              _hc('CH ĐK'),
              _hc('Đã chụp'),
              _hc('% Đã chụp'),
              _hc('Chưa chụp'),
              _hc('% Chưa chụp'),
              _hc('≥ 6 bộ ảnh'),
              _hc('% ≥ 6 bộ'),
            ]
          ],
          'b': body,
          'fz': 2,
        });
      }
    }
    items.add(_p('Nguồn: Báo cáo Trưng bày (file kết quả CH tham gia CT). Đếm theo lượt đăng ký (KH × CT); '
        'đã chụp = ≥ 1 bộ ảnh.', cap: true));
    for (final n in notes) {
      items.add(_p('⚠ $n'));
    }
    return QaAnswer(items);
  }

  List<num> _nums(Object? v) => [for (final x in (v as List? ?? const [])) x as num];

  // ---- Performance (số chính thức: DS + Chỉ tiêu theo NV × ngành) ----
  List<Map<String, dynamic>> _official(String metric, _Q q, Set<String>? cats, String? by, bool series, int a, int? b,
      bool desc, int limit, bool ranked) {
    final rowsNv = nv.where((n) => q.nvs.isEmpty || q.nvs.contains('${n['n']}')).toList();
    // giá trị (DS, CT) của 1 NV, tháng mi, ngành c (null = tổng / tập ngành đã lọc)
    (num, num) val(Map<String, dynamic> n, int mi, String? c) {
      final cm = (n['cat'] as Map?) ?? const {};
      if (c != null) {
        final x = cm[c] as Map?;
        return x == null ? (0, 0) : (_nums(x['a'])[mi], _nums(x['t'])[mi]);
      }
      if (cats == null) return (_nums(n['a'])[mi], _nums(n['t'])[mi]);
      num s = 0, t = 0;
      for (final cc in cats) {
        final x = cm[cc] as Map?;
        if (x != null) {
          s += _nums(x['a'])[mi];
          t += _nums(x['t'])[mi];
        }
      }
      return (s, t);
    }

    // key → (DS a, CT a, DS b, CT b)
    final keys = <String>[];
    final agg = <String, List<num>>{};
    void add(String key, (num, num) va, (num, num)? vb) {
      final e = agg.putIfAbsent(key, () {
        keys.add(key);
        return [0, 0, 0, 0];
      });
      e[0] += va.$1;
      e[1] += va.$2;
      if (vb != null) {
        e[2] += vb.$1;
        e[3] += vb.$2;
      }
    }

    if (series) {
      for (var mi = 0; mi < ml.length; mi++) {
        for (final n in rowsNv) {
          add(ml[mi], val(n, mi, null), null);
        }
      }
    } else {
      for (final n in rowsNv) {
        if (by == 'cat') {
          final cm = (n['cat'] as Map?) ?? const {};
          for (final c in cm.keys) {
            if (cats != null && !cats.contains(c)) continue;
            add(catVn['$c'] ?? '$c', val(n, a, '$c'), b == null ? null : val(n, b, '$c'));
          }
        } else {
          add(by == 'nv' ? '${n['n']}' : 'Tổng', val(n, a, null), b == null ? null : val(n, b, null));
        }
      }
    }
    if (!series) keys.removeWhere((x) => agg[x]!.every((v) => v == 0));
    final label = by == 'nv' ? 'Tên NV' : (by == 'cat' ? 'Ngành hàng' : (series ? 'Tháng' : ''));
    return _table(
      metric: metric,
      label: label.isEmpty ? 'Kết quả' : label,
      keys: keys,
      agg: agg,
      a: series ? null : a,
      b: series ? null : b,
      desc: desc,
      limit: limit,
      sort: !series && keys.length > 1,
      ranked: ranked,
      foot: 'Nguồn: báo cáo Performance (TARGETACTUAL theo NV × ngành). DS, Chỉ tiêu: triệu đồng.',
      total: keys.length > 1 && !series,
    );
  }

  // ---- data đơn hàng: KH × nhóm SP × tháng ----
  List<Map<String, dynamic>> _cube(String metric, _Q q, Set<int>? gset, String? by, bool series, int a, int? b,
      bool desc, int limit, bool ranked, [bool hasGt = false]) {
    final keys = <String>[];
    final agg = <String, List<num>>{}; // [a, -, b, -]
    final buyers = <String, List<Set<String>>>{};
    final allBuy = [<String>{}, <String>{}];
    final extra = <String, String>{}; // KH → NV
    List<num> ent(String key) => agg.putIfAbsent(key, () {
          keys.add(key);
          return [0, 0, 0, 0];
        });
    for (final it in kh) {
      if (q.kh != null && '${it['c']}' != q.kh) continue;
      final nvn = '${it['nv'] ?? ''}';
      if (q.nvs.isNotEmpty && !q.nvs.contains(nvn)) continue;
      final code = '${it['c']}';
      String khKey() {
        final n = '${it['n'] ?? ''}';
        final kk = n.isEmpty ? code : '$code – $n';
        extra[kk] = nvn;
        return kk;
      }

      // các phần (khoá nhóm, giá trị theo tháng)
      final parts = <MapEntry<String, List<num>>>[];
      final g = (it['g'] as Map?) ?? const {};
      final needGrp = gset != null || by == 'br' || by == 'cat' || by == 'grp';
      if (!needGrp) {
        final v = metric == 'od' ? _nums(it['od']) : _nums(it['a']);
        if (v.isEmpty) continue;
        final key = switch (by) { 'nv' => nvn.isEmpty ? '(chưa gán NV)' : nvn, 'kh' => khKey(), _ => 'Tổng' };
        parts.add(MapEntry(key, v));
      } else {
        g.forEach((gi, v) {
          final i = int.parse('$gi');
          if (gset != null && !gset.contains(i)) return;
          final gg = grp[i];
          final key = switch (by) {
            'nv' => nvn.isEmpty ? '(chưa gán NV)' : nvn,
            'kh' => khKey(),
            'br' => gg[1].isEmpty ? gg[0] : gg[1],
            'cat' => catVn[gg[2]] ?? gg[2],
            'grp' => gg[0],
            _ => 'Tổng',
          };
          parts.add(MapEntry(key, _nums(v)));
        });
      }
      for (final p in parts) {
        if (series) {
          for (var mi = 0; mi < ml.length; mi++) {
            final key = ml[mi];
            if (metric == 'kh') {
              if (p.value[mi] > 0) buyers.putIfAbsent(key, () => [{}, {}])[0].add(code);
              ent(key);
            } else {
              ent(key)[0] += p.value[mi];
            }
          }
          continue;
        }
        if (metric == 'kh') {
          final s = buyers.putIfAbsent(p.key, () => [{}, {}]);
          ent(p.key);
          if (p.value[a] > 0) {
            s[0].add(code);
            allBuy[0].add(code);
          }
          if (b != null && p.value[b] > 0) {
            s[1].add(code);
            allBuy[1].add(code);
          }
        } else {
          final e = ent(p.key);
          e[0] += p.value[a];
          if (b != null) e[2] += p.value[b];
        }
      }
    }
    if (metric == 'kh') {
      buyers.forEach((key, s) {
        agg[key]![0] = s[0].length;
        agg[key]![2] = s[1].length;
      });
    }
    // bỏ dòng = 0 cả 2 kỳ
    keys.removeWhere((x) => agg[x]![0] == 0 && agg[x]![2] == 0);
    if (hasGt && (metric == 'ds' || metric == 'ct' || metric == 'pct')) {
      for (final n in nv) {
        if (q.nvs.isNotEmpty && !q.nvs.contains('${n['n']}')) continue;
        ((n['gt'] as Map?) ?? const {}).forEach((gi, v) {
          final i = int.parse('$gi');
          final t = _nums(v)[a];
          if (t <= 0 || (gset != null && !gset.contains(i))) return;
          final gg = grp[i];
          final key = switch (by) {
            'nv' => '${n['n']}',
            'br' => gg[1].isEmpty ? gg[0] : gg[1],
            'cat' => catVn[gg[2]] ?? gg[2],
            _ => gg[0],
          };
          if (!keys.contains(key)) {
            agg.remove(key); // có chỉ tiêu mà chưa bán → vẫn hiện (DS 0)
          }
          ent(key)[1] += t;
        });
      }
    }
    final label = switch (by) {
      'nv' => 'Tên NV',
      'kh' => 'KH',
      'br' => 'Nhãn hàng',
      'cat' => 'Ngành hàng',
      'grp' => 'Nhóm SP',
      _ => series ? 'Tháng' : 'Kết quả',
    };
    final totalRow = metric == 'kh' ? [allBuy[0].length, 0, allBuy[1].length, 0] : null;
    return _table(
      metric: metric,
      label: label,
      keys: keys,
      agg: agg,
      a: series ? null : a,
      b: series ? null : b,
      desc: desc,
      limit: limit,
      sort: !series,
      ranked: ranked,
      nvOf: by == 'kh' ? extra : null,
      totalOverride: totalRow,
      total: keys.length > 1 && !series,
      foot: 'Nguồn: data đơn hàng (data-2 các tháng trước + đơn tháng này), KH tính cho NV đang phụ trách. '
          '${hasGt && metric != 'od' && metric != 'kh' ? 'Chỉ tiêu: file TARGETACTUAL theo NV × nhóm SP. DS, Chỉ tiêu: triệu đồng.' : (metric == 'ds' ? 'DS: triệu đồng.' : '')}',
    );
  }

  // ---- KH chưa mua / KH rớt ----
  List<Map<String, dynamic>> _khList(String metric, _Q q, Set<int>? gset, String prodLab, int a, int? b, int limit) {
    final pb = b ?? (a - 1 >= 0 ? a - 1 : a);
    num val(Map<String, dynamic> it, int mi) {
      if (gset == null) return _nums(it['a']).elementAtOrNull(mi) ?? 0;
      num s = 0;
      ((it['g'] as Map?) ?? const {}).forEach((gi, v) {
        if (gset.contains(int.parse('$gi'))) s += _nums(v)[mi];
      });
      return s;
    }

    final rows = <(Map<String, dynamic>, num, num)>[];
    for (final it in kh) {
      if (it['mcp'] != 1 && metric == 'chua') continue; // chưa mua: chỉ KH trong MCP
      final nvn = '${it['nv'] ?? ''}';
      if (q.nvs.isNotEmpty && !q.nvs.contains(nvn)) continue;
      if (q.kh != null && '${it['c']}' != q.kh) continue;
      final va = val(it, a), vb = val(it, pb);
      if (va > 0) continue;
      if (metric == 'rot' && vb <= 0) continue;
      rows.add((it, va, vb));
    }
    // ưu tiên KH kỳ trước mua nhiều (dễ lấy lại), rồi DS tổng kỳ này
    rows.sort((x, y) {
      final c = y.$3.compareTo(x.$3);
      return c != 0 ? c : (_nums(y.$1['a']).elementAtOrNull(a) ?? 0).compareTo(_nums(x.$1['a']).elementAtOrNull(a) ?? 0);
    });
    final what = prodLab.isEmpty ? 'hàng' : prodLab;
    final hdr = [
      _hc('#'),
      _hc('Mã KH'),
      _hc('Tên KH'),
      _hc('NV'),
      _hc('DS $what ${ml[pb]}'),
      if (gset != null) _hc('DS tổng ${ml[a]}'),
    ];
    final body = <List<Map<String, dynamic>>>[];
    var i = 0;
    for (final r in rows.take(limit)) {
      i++;
      body.add([
        _cc('$i', al: 'c'),
        _cc('${r.$1['c']}'),
        _cc('${r.$1['n'] ?? ''}', al: 'l'),
        _cc('${r.$1['nv'] ?? ''}', al: 'l'),
        _cc(r.$3 > 0 ? _tr(r.$3) : '–', al: 'r'),
        if (gset != null) _cc(_tr(_nums(r.$1['a']).elementAtOrNull(a) ?? 0), al: 'r'),
      ]);
    }
    return [
      _p(metric == 'chua'
          ? '${rows.length} KH (trong MCP) chưa mua $what ở ${ml[a]}'
              '${rows.length > limit ? ' · hiện $limit KH, xếp theo DS $what ${ml[pb]} cao trước' : ''}.'
          : '${rows.length} KH có mua $what ở ${ml[pb]} nhưng ${ml[a]} chưa mua lại'
              '${rows.length > limit ? ' · hiện $limit KH DS cao nhất' : ''}.'),
      if (body.isNotEmpty) {'t': 'tbl', 'h': [hdr], 'b': body, 'fz': 1},
      _p('DS: triệu đồng. Tháng ${ml[a]} tính tới ngày dữ liệu (TG ${_pctS(tg)}).', cap: true),
    ];
  }

  // ---- bảng kết quả chung ----
  List<Map<String, dynamic>> _table({
    required String metric,
    required String label,
    required List<String> keys,
    required Map<String, List<num>> agg,
    required int? a,
    required int? b,
    required bool desc,
    required int limit,
    required bool sort,
    required bool ranked,
    required String foot,
    required bool total,
    Map<String, String>? nvOf,
    List<num>? totalOverride,
  }) {
    final isMoney = metric == 'ds' || metric == 'ct' || metric == 'pct';
    String f(num v) => isMoney ? _tr(v) : _int(v);
    final curA = a != null && a == _cur;
    final partial = curA && b != null && b != _cur; // tháng này MTD so tháng đủ → quy cùng kỳ theo TG
    num base(num vb) => partial ? vb * tg / 100 : vb;
    num diff(List<num> e) => e[0] - base(e[2]);
    num mainV(List<num> e) => metric == 'pct' ? (e[1] > 0 ? e[0] / e[1] : 0) : (metric == 'ct' ? e[1] : e[0]);
    if (sort) {
      keys.sort((x, y) {
        final ex = agg[x]!, ey = agg[y]!;
        final vx = b != null && ranked ? diff(ex) : mainV(ex);
        final vy = b != null && ranked ? diff(ey) : mainV(ey);
        return desc ? vy.compareTo(vx) : vx.compareTo(vy);
      });
    }
    final show = keys.take(limit).toList();
    final hdr = <Map<String, dynamic>>[_hc('#'), _hc(label), if (nvOf != null) _hc('NV')];
    if (b != null) {
      final vName = metric == 'kh' ? 'Số KH' : (metric == 'od' ? 'Số đơn' : 'DS');
      hdr.addAll([
        _hc('$vName ${ml[b]}'),
        _hc('$vName ${ml[a!]}'),
        if (metric == 'pct' || metric == 'ct') ...[_hc('CT ${ml[a]}'), _hc('% TH ${ml[a]}')],
        _hc(partial ? '± so cùng kỳ*' : '±'),
        _hc('%±'),
      ]);
    } else if (metric == 'ds' || metric == 'ct' || metric == 'pct') {
      final hasT = agg.values.any((e) => e[1] != 0);
      hdr.addAll([
        _hc(a == null ? 'DS' : 'DS ${ml[a]}'),
        if (hasT) ...[_hc('Chỉ tiêu'), _hc('% TH'), _hc('Còn thiếu')],
        if (!hasT && a != null) _hc('Tỷ trọng'),
      ]);
    } else {
      hdr.add(_hc(metric == 'kh' ? 'Số KH mua${a == null ? '' : ' ${ml[a]}'}' : 'Số đơn${a == null ? '' : ' ${ml[a]}'}'));
    }
    final hasT = agg.values.any((e) => e[1] != 0);
    final sumA = keys.fold<num>(0, (s, x) => s + agg[x]![0]);
    List<Map<String, dynamic>> row(String no, String key, List<num> e, {bool bold = false}) {
      final cells = <Map<String, dynamic>>[
        _cc(no, al: 'c', b: bold),
        _cc(key, al: 'l', b: true),
        if (nvOf != null) _cc(nvOf[key] ?? '', al: 'l'),
      ];
      if (b != null) {
        final d = diff(e);
        final bb = base(e[2]);
        cells.addAll([
          _cc(f(e[2]), al: 'r', b: bold),
          _cc(f(e[0]), al: 'r', b: true),
          if (metric == 'pct' || metric == 'ct') ...[
            _cc(_tr(e[1]), al: 'r'),
            _cc(e[1] > 0 ? _pctS(e[0] / e[1] * 100) : '–', al: 'c', b: true, bg: _bg(e[0], e[1])),
          ],
          _cc('${d >= 0 ? '+' : ''}${f(d)}', al: 'r', fg: d >= 0 ? '#38a169' : '#e53e3e', b: true),
          _cc(bb > 0 ? '${d >= 0 ? '+' : ''}${_pctS(d / bb * 100)}' : '–',
              al: 'c', fg: d >= 0 ? '#38a169' : '#e53e3e', b: true),
        ]);
      } else if (metric == 'ds' || metric == 'ct' || metric == 'pct') {
        cells.add(_cc(_tr(e[0]), al: 'r', b: true));
        if (hasT) {
          cells.addAll([
            _cc(_tr(e[1]), al: 'r'),
            _cc(e[1] > 0 ? _pctS(e[0] / e[1] * 100) : '–', al: 'c', b: true, bg: _bg(e[0], e[1])),
            _cc(e[1] > e[0] ? _tr(e[1] - e[0]) : '–', al: 'r'),
          ]);
        } else if (a != null) {
          cells.add(_cc(sumA > 0 ? _pctS(e[0] / sumA * 100) : '–', al: 'c'));
        }
      } else {
        cells.add(_cc(_int(e[0]), al: 'r', b: true));
      }
      return cells;
    }

    final body = <List<Map<String, dynamic>>>[];
    var i = 0;
    for (final key in show) {
      i++;
      body.add(row('$i', key, agg[key]!));
    }
    if (total && keys.isNotEmpty) {
      final t = totalOverride ??
          [for (var j = 0; j < 4; j++) keys.fold<num>(0, (s, x) => s + agg[x]![j])];
      final tr = row('', keys.length > show.length ? 'TỔNG (${keys.length} dòng)' : 'TỔNG', t, bold: true);
      for (final c in tr) {
        c['b'] = 1;
      }
      body.add(tr);
    }
    if (body.isEmpty) {
      return [_p('Không có số liệu phù hợp${a != null ? ' ở ${ml[a]}${b != null ? ' và ${ml[b]}' : ''}' : ''}.')];
    }
    return [
      {'t': 'tbl', 'h': [hdr], 'b': body, 'fz': 2},
      if (keys.length > show.length) _p('Hiện ${show.length}/${keys.length} dòng.', cap: true),
      _p('$foot${partial ? ' *Tháng này tính tới ngày dữ liệu → so với ${ml[b]} × TG ${_pctS(tg)} (cùng kỳ ước tính).' : ''}',
          cap: true),
    ];
  }
}

class _Q {
  final Set<String> keys;
  final List<_Prod> prods;
  final Set<String> nvs;
  final String? kh;
  final List<int> months;
  final int? baseMonth;
  final List<int> badMonths;
  final int? topN;
  _Q({
    required this.keys,
    required this.prods,
    required this.nvs,
    required this.kh,
    required this.months,
    required this.baseMonth,
    required this.badMonths,
    required this.topN,
  });
}

// ---------- định dạng ----------
String _tr(num v) {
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

String _int(num v) {
  final ip = v.round().abs().toString();
  final b = StringBuffer();
  for (var i = 0; i < ip.length; i++) {
    if (i > 0 && (ip.length - i) % 3 == 0) b.write('.');
    b.write(ip[i]);
  }
  return '${v < 0 ? '-' : ''}$b';
}

String _pctS(num v) => '${v.toStringAsFixed(1).replaceAll('.', ',')}%';

String? _bg(num a, num t) {
  if (t <= 0) return null;
  final v = a / t * 100;
  return v > 100 ? '#e9d8fd' : (v >= 75 ? '#c6f6d5' : (v >= 50 ? '#feebc8' : (v >= 25 ? '#fefcbf' : '#fed7d7')));
}

Map<String, dynamic> _hc(String x) => {'x': x, 'b': 1};

Map<String, dynamic> _cc(String x, {String? al, bool b = false, String? bg, String? fg}) => {
      'x': x,
      if (al != null) 'al': al,
      if (b) 'b': 1,
      if (bg != null) 'bg': bg,
      if (fg != null) 'fg': fg,
    };

Map<String, dynamic> _p(String t, {bool cap = false}) => {
      't': 'p',
      'r': [
        {'x': t}
      ],
      if (cap) 'cap': 1,
    };
