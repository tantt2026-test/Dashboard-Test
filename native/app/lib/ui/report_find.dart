// Dò nội dung mọi báo cáo cho ô 🔍 (chữ thuần, không Flutter → kiểm được bằng dart run).
import 'text_norm.dart';

/// Chỉ mục chữ của 1 báo cáo (bỏ dấu, chữ thường) để dò nhanh mỗi lần gõ.
class DocIdx {
  final String code, name;
  final List<(String, String)> texts = []; // (chữ gốc, chữ dò) tiêu đề / đoạn
  final List<(String, Map<String, dynamic>, List<String>)> tables = []; // (tiêu đề bảng, bảng, chữ dò từng dòng)
  var _title = '';
  DocIdx(this.code, this.name, List<Map<String, dynamic>> items) {
    _walk(items);
  }

  void _walk(List items) {
    for (final it0 in items) {
      if (it0 is! Map) continue;
      final it = it0.cast<String, dynamic>();
      final t = it['t'];
      if (t == 'box' || t == 'exp') {
        final et = '${it['title'] ?? ''}'.trim();
        if (et.isNotEmpty) {
          _title = et;
          texts.add((et, ' ${_f(et)}'));
        }
        _walk((it['ch'] as List?) ?? const []);
      } else if (t == 'cards') {
        for (final c in (it['it'] as List? ?? const [])) {
          final x = '${(c as Map)['l'] ?? ''}: ${c['v'] ?? ''}'.replaceAll('\n', ' ');
          texts.add((x, ' ${_f(x)}'));
        }
      } else if (t == 'h' || t == 'p' || t == 'msg') {
        final x = (t == 'msg' ? '${it['x'] ?? ''}' : _runs(it['r'])).trim();
        if (x.isEmpty) continue;
        if (t == 'h') _title = x;
        texts.add((x, ' ${_f(x)}'));
      } else if (t == 'tbl') {
        final title = _title;
        final body = (it['b'] as List? ?? const []);
        tables.add((
          title,
          it,
          [for (final r in body) ' ${_f([for (final c in r as List) '${(c as Map)['x'] ?? ''}'].join(' '))}']
        ));
      }
    }
  }
  /// bỏ dấu + chữ thường; dấu câu thành khoảng trắng để khớp theo đầu từ (" thuy", " 2007765")
  static String _f(String x) => fold(x).replaceAll(RegExp(r'[^a-z0-9%]+'), ' ');

  /// Mọi chữ đã gõ đều xuất hiện ở đầu 1 từ trong [hay] (đã qua [_f], có khoảng trắng đầu).
  static bool hit(String hay, List<String> words) => words.every((w) => hay.contains(' $w'));
  static List<String> words(String q) => _f(q).split(' ').where((w) => w.isNotEmpty).toList();

  static String _runs(Object? r) => r is List ? r.map((e) => e is Map ? '${e['x'] ?? ''}' : '').join() : '';
}

