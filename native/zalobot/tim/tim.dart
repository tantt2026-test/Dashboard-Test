// Bộ não 🔍 Tìm kiếm của app cho Zalo Bot: dùng thẳng qa_engine / search_items / report_find của app → trả lời y như app.
//   tim <search.json>   (stdin: 1 yêu cầu JSON, stdout: 1 trả lời JSON). Dựng: tim/build.sh
// op 'ask'  {q, qd}      → {kind: qa|kh|nv|pf|list|none, …}   (qd: câu đã đổi "hôm qua" thành dd/mm)
// op 'nv'   {name, docs} → {items}   docs: {PERFORMANCE|PERF_CAT|DISPLAY: items đã xuất}
// op 'pf'   {nvs, lab, docs} → {items}   NV + ngày
// op 'docs' {q, docs: [{code, name, items}]} → {items, n}   dò nội dung báo cáo
import 'dart:convert';
import 'dart:io';

import '../../app/lib/ui/qa_engine.dart';
import '../../app/lib/ui/report_find.dart';
import '../../app/lib/ui/search_items.dart';
import '../../app/lib/ui/text_norm.dart';

typedef Items = List<Map<String, dynamic>>;

Items _items(Object? v) => [for (final x in (v as List? ?? const [])) (x as Map).cast<String, dynamic>()];
List<String> _ws(String s) => s.toLowerCase().split(RegExp(r'[^\p{L}\p{N}]+', unicode: true)).where((w) => w.isNotEmpty).toList();

class Tim with SearchCalc {
  @override
  final Map<String, dynamic> data;
  Tim(this.data);
  late final QaEngine qa = QaEngine(data, sKh, sNv, sMl);

  /// Bỏ từ đệm trong câu nói ("cho tao xem … đi bro") để còn lại tên / mã cần tìm.
  String _bare(String q, Set<String> kinds) {
    var t = ' ${_ws(q).join(' ')} ';
    final voc = ((data['qa'] as Map?)?['vocab'] as Map?) ?? const {};
    final ph = [for (final k in kinds) for (final w in (voc[k] as List? ?? const [])) _ws('$w').join(' ')]
      ..addAll(['khách hàng', 'cửa hàng', 'nhân viên', 'nv', 'kh', 'ch', 'mã', 'tên', 'tìm', 'chi tiết', 'ngày', 'hôm', 'với', 'giùm', 'dùm'])
      ..removeWhere((w) => w.isEmpty)
      ..sort((a, b) => b.length.compareTo(a.length));
    for (final p in ph) {
      while (t.contains(' $p ')) {
        t = t.replaceFirst(' $p ', ' ');
      }
    }
    return t.trim();
  }

  /// Chỉ số khớp, chữ có dấu đúng nguyên từ xếp trước (gõ "Thành" → Thành trước Thanh).
  List<int> _find(List<String> keys, List<Map<String, dynamic>> rows, String q) {
    final hit = matchKeys(keys, fold(q));
    final w = _ws(q);
    int score(int i) {
      final n = _ws('${rows[i]['c'] ?? ''} ${rows[i]['n']}');
      final f = [for (final x in n) fold(x)];
      if (w.every(n.contains)) return 0;
      return w.every((x) => f.contains(fold(x))) ? 1 : 2;
    }

    final sc = {for (final i in hit) i: score(i)};
    if (hit.any((i) => sc[i]! < 2)) hit.removeWhere((i) => sc[i] == 2); // khớp nguyên từ rồi thì bỏ khớp lưng chừng
    return hit..sort((a, b) => sc[a] != sc[b] ? sc[a]!.compareTo(sc[b]!) : a.compareTo(b));
  }

  Map<String, dynamic> _kh1(Map<String, dynamic> k) => {'kind': 'kh', 'title': '${k['c']} – ${k['n']}', 'items': khItems(k)};
  Map<String, dynamic> _pf((List<String>, (int, int, int?)?) r) =>
      {'kind': 'pf', 'nvs': r.$1.take(4).toList(), 'd': r.$2!.$1, 'm': r.$2!.$2, 'y': r.$2!.$3};

  Map<String, dynamic> ask(String raw, String rawD) {
    final q = raw.replaceAll(RegExp(r'^[\s?!.,;:]+|[\s?!.,;:]+$'), '');
    final bareD = RegExp(r'\d{1,2}/\d{1,2}(?:/\d{2,4})?').firstMatch(rawD);
    // có tên sản phẩm ("mì của Thành 12/12") → câu hỏi số, không phải trang NV ("mì" không phải "Minh")
    final coSp = bareD != null && qa.answer(q) != null && ((qa.lastParse?['prods'] as List?) ?? const []).isNotEmpty;
    if (bareD != null && !coSp) {
      var r = pfQuery(rawD);
      if (r.$2 == null && qa.answer(q) == null) {  // có ý hỏi số ("Thơm bán được bao nhiêu") → trả lời đúng câu hỏi
        final rest = _bare('${rawD.substring(0, bareD.start)} ${rawD.substring(bareD.end)}', {'stop', 'by_nv'});
        if (rest.isNotEmpty) r = pfQuery('$rest ${bareD.group(0)}');
      }
      if (r.$2 != null) return _pf(r);
    }
    for (final s in {q, _bare(q, {'stop'})}) {
      final f = fold(s);
      for (final k in sKh) {
        if (fold('${k['c']}') == f) return _kh1(k);
      }
      for (final n in sNv) {
        if (fold('${n['n']}') == f) return {'kind': 'nv', 'name': '${n['n']}'};
      }
    }
    // "kh Cô Long": tìm đúng tên KH, không lẫn sang tên NV
    final pre = RegExp(r'^(?:khách hàng|khach hang|khách|khach|kh|cửa hàng|ch)\s+', caseSensitive: false).firstMatch(q);
    final onlyKh = pre != null;
    final a = qa.answer(q);
    final dungTen = onlyKh && sKh.any((k) => fold('${k['n']}') == fold(q.substring(pre.end)));
    final plain = dungTen || onlyKh &&
        ((qa.lastParse?['keys'] as Set?) ?? const {}).difference({'by_kh', 'stop'}).isEmpty &&
        _find(sKhKey, sKh, q.substring(pre.end)).isNotEmpty;
    if (a != null && !plain) return {'kind': 'qa', 'items': a.items, 'left': '${qa.lastParse?['left'] ?? ''}'};
    for (final s in {onlyKh ? q.substring(pre.end) : q, _bare(q, {'stop'}), _bare(q, {'stop', 'ds', 'by_nv', 'by_kh'})}) {
      if (fold(s).length < 2) continue;
      final nv = onlyKh ? <int>[] : _find(sNvKey, sNv, s);
      // NV: chỉ nhận khi khớp nguyên từ ("an" không ra mọi tên có chữ "an")
      nv.removeWhere((i) {
        final f = [for (final x in _ws('${sNv[i]['n']}')) fold(x)];
        return !_ws(s).every((w) => f.contains(fold(w)));
      });
      final kh = _find(sKhKey, sKh, s);
      final same = kh.where((i) => fold('${sKh[i]['n']}') == fold(s)).toList();
      final acc = nv.where((i) => _ws(s).every(_ws('${sNv[i]['n']}').contains)).toList();
      final nv1 = acc.length == 1 ? acc : nv;
      if (nv1.length == 1) return {'kind': 'nv', 'name': '${sNv[nv1.first]['n']}', 'more': kh.length, 'key': s};
      if (nv.isEmpty && kh.length == 1) return _kh1(sKh[kh.first]);
      if (nv.isEmpty && same.length == 1 && fold(s).contains(' ')) {
        return {..._kh1(sKh[same.first]), 'more': kh.length - 1, 'key': s};
      }
      if (nv.isNotEmpty || kh.isNotEmpty) {
        return {
          'kind': 'list',
          'key': s,
          'nv': [for (final i in nv) '${sNv[i]['n']}'],
          'kh': [for (final i in kh.take(20)) [sKh[i]['c'], sKh[i]['n'], sKh[i]['nv'] ?? '', sKh[i]['mcp'] == 1]],
          'n': kh.length,
        };
      }
    }
    return {'kind': 'none', 'key': _bare(q, {'stop'}), 'ex': qa.examples};
  }

  Items nvPage(String name, Map docs) {
    final n = sNv.firstWhere((x) => x['n'] == name);
    final its = nvItems(n);
    Items? d(String c) => docs[c] == null ? null : _items(docs[c]);
    final asof = '${data['asof'] ?? ''}';
    final pc = d('PERF_CAT') == null ? const <Map<String, dynamic>>[] : perfCatItems(d('PERF_CAT')!, name, 'luỹ kế tới $asof', tg: sTg, no: '2. ');
    return [
      its.first,
      ...nvPerfItems(d('PERFORMANCE'), name),
      if (pc.isEmpty) srTitle('2. 📊 TỔNG HỢP TIẾN ĐỘ PERFORMANCE THEO NGÀNH HÀNG · $name'),
      if (pc.isEmpty) srPara('Chưa có số liệu trong BC Performance.', cap: true),
      ...pc,
      if (d('DISPLAY') == null) srTitle('3. 🖼️ TRƯNG BÀY · $name'),
      if (d('DISPLAY') == null) srPara('Chưa có số liệu trong BC Trưng bày.', cap: true),
      if (d('DISPLAY') != null) ...pfDispItems(d('DISPLAY')!, name, asof, no: '3. '),
      for (final it in its.skip(1))
        if (it['t'] == 'h') renumTitle(it, 3) else it,
    ];
  }

  Items pfPage(List nvs, String lab, Map docs) {
    final out = <Map<String, dynamic>>[];
    for (final name in nvs.cast<String>()) {
      final its = docs['PERFORMANCE'] == null ? const <Map<String, dynamic>>[] : pfItems(_items(docs['PERFORMANCE']), name);
      out.add(srTitle('PERFORMANCE · $name · ngày $lab'));
      if (its.isEmpty) out.add(srPara('NV không có số liệu trong báo cáo ngày này.'));
      out.addAll(its);
      if (docs['PERF_CAT'] != null) out.addAll(perfCatItems(_items(docs['PERF_CAT']), name, 'tới ngày $lab'));
      if (docs['DISPLAY'] != null) out.addAll(pfDispItems(_items(docs['DISPLAY']), name, lab));
    }
    return out;
  }

  /// Như app: tiêu đề / đoạn chữ / dòng bảng có đủ các chữ đã gõ, trong nội dung mọi báo cáo.
  Map<String, dynamic> docHits(String q, List docs) {
    final words = DocIdx.words(q);
    final out = <Map<String, dynamic>>[];
    final names = <String>[];
    for (final m in docs.cast<Map>()) {
      final d = DocIdx('${m['code']}', '${m['name']}', _items(m['items']));
      final items = <Map<String, dynamic>>[];
      for (final t in d.texts.where((t) => DocIdx.hit(t.$2, words)).take(4)) {
        items.add(srPara('• ${t.$1.length > 220 ? '${t.$1.substring(0, 220)}…' : t.$1}'));
      }
      var nTbl = 0;
      for (final tb in d.tables) {
        if (nTbl >= 3) break;
        final idx = [for (var i = 0; i < tb.$3.length; i++) if (DocIdx.hit(tb.$3[i], words)) i];
        if (idx.isEmpty) continue;
        nTbl++;
        final body = (tb.$2['b'] as List).cast<List>();
        if (tb.$1.isNotEmpty) items.add(srTitle(tb.$1));
        if (body.any((r) => r.any((c) => (((c as Map)['rs'] as int?) ?? 1) > 1))) {
          for (final i in idx.take(10)) {
            items.add(srPara('• ${[for (final c in body[i]) '${(c as Map)['x'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')}'));
          }
        } else {
          items.add({'t': 'tbl', 'h': tb.$2['h'], 'b': [for (final i in idx.take(10)) body[i]]});
        }
        if (idx.length > 10) items.add(srPara('… còn ${idx.length - 10} dòng khớp, gọi báo cáo để xem hết', cap: true));
      }
      if (items.isEmpty) continue;
      names.add(d.name);
      out.add({'t': 'h', 'lv': 3, 'r': [{'x': '📄 ${d.name}', 'c': '#034ea2'}]});
      out.addAll(items);
    }
    return {'items': out, 'names': names};
  }
}

Future<void> main(List<String> a) async {
  final m = jsonDecode(await stdin.transform(utf8.decoder).join()) as Map<String, dynamic>;
  final t = Tim(jsonDecode(File(a[0]).readAsStringSync()) as Map<String, dynamic>);
  final r = switch (m['op']) {
    'nv' => {'items': t.nvPage('${m['name']}', m['docs'] as Map)},
    'pf' => {'items': t.pfPage(m['nvs'] as List, '${m['lab']}', m['docs'] as Map)},
    'docs' => t.docHits('${m['q']}', m['docs'] as List),
    _ => t.ask('${m['q']}', '${m['qd'] ?? m['q']}'),
  };
  stdout.add(utf8.encode(jsonEncode(r)));
  await stdout.flush();
}
