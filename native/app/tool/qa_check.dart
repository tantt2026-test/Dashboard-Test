// Kiểm tự động bộ hỏi đáp ô 🔍 Tìm kiếm (qa_engine.dart) trên dữ liệu thật.
//   1) Xuất dữ liệu: native/app/build/macpy/python/bin/python3.12 native/pipeline/qa_dump.py /tmp/qa.json [YYYY-MM-DD]
//   2) cd native/app && dart run tool/qa_check.dart /tmp/qa.json
// Kiểm: cụm từ trùng nghĩa · tên KH / NV gõ trơn không bị hiểu thành câu hỏi · mọi từ khoá, tên SP / nhãn / ngành,
// tên NV, tháng đều nhận đúng · bộ câu hỏi mẫu ra đúng ý (thêm câu mới vào danh sách bank).
import 'dart:convert';
import 'dart:io';
import '../lib/ui/qa_engine.dart';

void main(List<String> args) {
  runBank(args[0]);
  print("");
  final d = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final kh = (d['kh'] as List).cast<Map<String, dynamic>>();
  final nv = (d['nv'] as List).cast<Map<String, dynamic>>();
  final ml = (d['ml'] as List).cast<String>();
  final e = QaEngine(d, kh, nv, ml);
  final fails = <String>[];
  var n = 0;
  // 1. cụm từ trùng nhau nhưng khác nghĩa
  final byPh = <String, Set<String>>{};
  for (final p in e.phrases) {
    byPh.putIfAbsent(p.key, () => {}).add(p.value.startsWith('v:') ? p.value : p.value.substring(0, 1));
  }
  byPh.forEach((k, v) {
    if (v.length > 1) fails.add('[TRÙNG] "$k" → $v');
  });
  // 2. tên KH / NV gõ trơn → phải là tìm thường (null)
  for (final k in kh) {
    final name = '${k['n'] ?? ''}'.trim();
    if (name.isEmpty) continue;
    n++;
    if (e.answer(name) != null) fails.add('[TÊN KH→HỎI] "$name" (${k['c']}) hiểu: ${e.lastParse}');
  }
  for (final x in nv) {
    n++;
    if (e.answer('${x['n']}') != null) fails.add('[TÊN NV→HỎI] "${x['n']}"');
  }
  // 3. mọi từ khoá câu hỏi phải nhận đúng
  final voc = ((d['qa'] as Map)['vocab'] as Map);
  voc.forEach((key, ws) {
    if (key == 'stop') return;
    for (final w in ws as List) {
      n++;
      final q = '$w omachi t11';
      e.answer(q);
      final ks = (e.lastParse?['keys'] as Set?) ?? {};
      if (!ks.contains(key)) fails.add('[TỪ KHOÁ] "$w" (≠$key) → ${e.lastParse}');
    }
  });
  // 4. mọi tên SP / nhãn / ngành / tên gọi khác → đúng 1 SP
  final qa = d['qa'] as Map;
  final names = <String>{
    for (final g in qa['grp'] as List) '${g[0]}',
    for (final g in qa['grp'] as List) if ('${g[1]}'.isNotEmpty) '${g[1]}',
    for (final g in qa['grp'] as List) if ('${g[2]}'.isNotEmpty) '${g[2]}',
    ...((qa['alias'] as Map).keys.map((x) => '$x')),
  };
  for (final w in names) {
    n++;
    e.answer('ds $w theo nv t11');
    final p = e.lastParse;
    final prods = (p?['prods'] as List?) ?? [];
    final ks = (p?['keys'] as Set?) ?? {};
    if (prods.length != 1 || (p?['nvs'] as Set).isNotEmpty || !ks.contains('by_nv') || (p?['left'] ?? '') != '') {
      fails.add('[SP] "$w" → $p');
    }
  }
  // 5. tên NV: cả tên, 2 chữ cuối, chữ cuối
  final nvNames = <String>{for (final x in nv) '${x['n']}', for (final k in kh) if ('${k['nv'] ?? ''}'.isNotEmpty) '${k['nv']}'};
  for (final name in nvNames) {
    final w = name.split(' ');
    for (final a in {name, if (w.length >= 2) w.sublist(w.length - 2).join(' '), w.last}) {
      n++;
      e.answer('ds của $a t11');
      final p = e.lastParse;
      final nvs = (p?['nvs'] as Set?) ?? {};
      if (!nvs.contains(name) || ((p?['prods'] as List?) ?? []).isNotEmpty) fails.add('[NV] "$a" ($name) → $p');
    }
  }
  // 6. tháng
  for (var m = 1; m <= 12; m++) {
    for (final f in ['t$m', 'tháng $m', 'T$m', 'thang $m']) {
      n++;
      e.answer('ds omachi $f');
      final ms = (e.lastParse?['months'] as List?) ?? [];
      final ok = ml.any((x) => x.startsWith('T$m ') || x == 'T$m');
      if (ok && ms.length != 1) fails.add('[THÁNG] "$f" → ${e.lastParse}');
    }
  }
  print('Đã kiểm $n câu; lỗi ${fails.length}');
  for (final f in fails) print(f);
}



// [câu hỏi, các cụm PHẢI có trong dòng "Hiểu là", các cụm KHÔNG được có]
const bank = <List<Object>>[
  ['doanh số omachi tháng này', ['Doanh số', 'Omachi', 'T12 MTD', 'theo NV'], ['so']],
  ['ds omachi theo nv so tháng trước', ['Doanh số', 'Omachi', 'T12 MTD so T11', 'theo NV'], []],
  ['Omachi tháng này so với tháng trước thế nào', ['Omachi', 'T12 MTD so T11'], []],
  ['cho tao xem doanh số mì omachi của từng nhân viên', ['Doanh số', 'Omachi', 'theo NV'], ['Mì (']],
  ['nv nào bán wake up 247 ít nhất', ['Wake up 247', 'theo NV', 'thấp → cao'], []],
  ['ai bán nước mắm nhiều nhất tháng 11', ['nước mắm', 'T11', 'theo NV', 'cao → thấp'], []],
  ['bạn nào bán tea 365 tốt nhất', ['Bupnon TEA365', 'theo NV', 'cao → thấp'], []],
  ['top 5 nhân viên doanh số cao nhất', ['Doanh số', 'theo NV', 'top 5'], []],
  ['top 10 khách hàng tháng 10', ['T10', 'theo KH', 'top 10'], []],
  ['10 kh mua nhiều nhất tháng trước', ['T11', 'theo KH'], []],
  ['% đạt chỉ tiêu của từng nv', ['% TH Chỉ tiêu', 'theo NV'], []],
  ['tỷ lệ hoàn thành target tháng này', ['% TH Chỉ tiêu', 'T12 MTD'], []],
  ['team đạt bao nhiêu phần trăm chỉ tiêu', ['% TH Chỉ tiêu'], []],
  ['chỉ tiêu của Thủy', ['Chỉ tiêu DS', 'Nguyễn Hoàng Bích Thủy'], []],
  ['Thủy đạt bao nhiêu % tháng 11', ['% TH Chỉ tiêu', 'Nguyễn Hoàng Bích Thủy', 'T11'], []],
  ['doanh số của Liên theo ngành hàng', ['Doanh số', 'Đoàn Thị Phượng Liên', 'theo ngành hàng'], []],
  ['ds Tấn Tài tháng 10 so tháng 9', ['Trần Tấn Tài', 'T10 so T9'], []],
  ['Tài bán omachi được bao nhiêu', ['Omachi', 'Trần Tấn Tài'], []],
  ['số đơn từng nv tháng này', ['Số đơn', 'theo NV', 'T12 MTD'], []],
  ['bao nhiêu đơn hàng tháng 11', ['Số đơn', 'T11'], []],
  ['số kh mua xúc xích theo nv', ['Số KH mua', 'Xúc xích', 'theo NV'], []],
  ['độ phủ omachi từng nv', ['Số KH mua', 'Omachi', 'theo NV'], []],
  ['bao nhiêu khách mua nam ngư tháng này', ['Số KH mua', 'Nam Ngư', 'T12 MTD'], []],
  ['kh nào chưa mua nước mắm tháng này', ['KH chưa mua', 'nước mắm'], []],
  ['khách nào chưa lấy omachi', ['KH chưa mua', 'Omachi'], []],
  ['danh sách kh của Thủy chưa phát sinh đơn', ['KH chưa mua', 'Nguyễn Hoàng Bích Thủy'], []],
  ['tiệm nào trắng đơn tháng này', ['KH chưa mua'], []],
  ['kh rớt tháng này', ['KH rớt', 'T12 MTD so T11'], []],
  ['khách rớt đơn của Liên', ['KH rớt', 'Đoàn Thị Phượng Liên'], []],
  ['kh nào tháng trước có mua tea mà tháng này chưa mua lại', ['KH rớt', 'Bupnon TEA365'], []],
  ['kh rớt tháng 11 so tháng 10', ['KH rớt', 'T11 so T10'], []],
  ['nhãn nào tăng mạnh nhất so t11', ['theo nhãn hàng', 'T12 MTD so T11', 'cao → thấp'], []],
  ['nhãn hàng nào giảm mạnh nhất', ['theo nhãn hàng', 'so', 'thấp → cao'], []],
  ['ngành nào bán chậm nhất', ['theo ngành hàng', 'thấp → cao'], []],
  ['doanh số theo ngành hàng tháng này', ['theo ngành hàng', 'T12 MTD'], []],
  ['sp nào của omachi bán chạy nhất', ['Omachi', 'theo nhóm SP', 'cao → thấp'], []],
  ['mì ly bán thế nào', ['mì ly'], []],
  ['ds team từng tháng', ['các tháng', 'từng tháng'], []],
  ['xu hướng doanh số omachi qua các tháng', ['Omachi', 'từng tháng'], []],
  ['wake up 247 mấy tháng nay', ['Wake up 247', 'từng tháng'], []],
  ['doanh số hôm qua', ['Doanh số'], []],
  ['so sánh t11 với t10 theo nv', ['T11 so T10', 'theo NV'], []],
  ['tăng trưởng doanh số tháng 11 so với tháng 10', ['T11 so T10'], []],
  ['kh 2007765 mua gì', ['KH 2007765'], []],
  ['2007765 omachi', ['Omachi', 'KH 2007765'], []],
  ['cà phê theo nv', ['Cà phê', 'theo NV'], []],
  ['wake up theo nv', ['Wake up', 'theo NV'], ['247']],
  ['nước tăng lực theo nv tháng trước', ['Nước tăng lực', 'T11', 'theo NV'], []],
  ['tương ớt chinsu tháng này', ['Tương Ớt Chinsu'], []],
  ['hạt nêm theo nv', ['Hạt nêm', 'theo NV'], []],
  ['xúc xích cao bồi so tháng trước', ['Heo cao bồi', 'so T11'], []],
  ['ponnie ai bán nhiều nhất', ['Ponnie', 'theo NV', 'cao → thấp'], []],
  ['chinsu tháng 10', ['Chinsu', 'T10'], []],
  ['kokomi đại 90 thủy', ['Kokomi Đại 90', 'Nguyễn Hoàng Bích Thủy'], []],
  ['doanh so omachi theo nv thang nay', ['Doanh số', 'Omachi', 'theo NV', 'T12 MTD'], []],
  ['nv nao ban nuoc mam it nhat', ['nước mắm', 'theo NV', 'thấp → cao'], []],
  ['kh nao chua mua tea thang nay', ['KH chưa mua', 'Bupnon TEA365'], []],
  ['ds omachi t11 vs t10', ['Omachi', 'T11 so T10'], []],
  ['sup đạt bao nhiêu % rồi', ['% TH Chỉ tiêu'], []],
  ['số khách có đơn theo nv tháng 11', ['Số KH mua', 'theo NV', 'T11'], []],
  ['bao nhiêu kh mua hàng tháng này', ['Số KH mua', 'T12 MTD'], []],
  ['thương hiệu nào bán chạy nhất tháng trước', ['theo nhãn hàng', 'T11', 'cao → thấp'], []],
  ['ngành hàng nào của Thủy thấp nhất', ['theo ngành hàng', 'Nguyễn Hoàng Bích Thủy', 'thấp → cao'], []],
  ['đơn hàng của Minh Nhật tháng này', ['Số đơn', 'Đặng Minh Nhật'], []],
  // --- trưng bày
  ['trưng bày theo nv', ['Trưng bày', 'theo NV'], []],
  ['kh nào chưa chụp ảnh trưng bày', ['Trưng bày', 'chưa chụp', 'danh sách KH'], []],
  ['trưng bày theo chương trình', ['Trưng bày', 'theo chương trình'], []],
  ['kh trưng bày omachi chưa đủ 6 bộ ảnh', ['chưa đủ 6 bộ', 'Omachi', 'danh sách KH'], []],
  ['trưng bày của Liên', ['Trưng bày', 'Đoàn Thị Phượng Liên'], []],
  ['cuộc thi ảnh mì theo nv', ['Ngành hàng Mì', 'theo NV'], []],
  ['trưng bày theo mức', ['theo mức ĐK'], []],
  ['nv nào chụp ảnh trưng bày thấp nhất', ['Trưng bày', 'theo NV', 'thấp → cao'], []],
  ['khách hàng trọng điểm chưa chụp', ['trọng điểm', 'chưa chụp', 'danh sách KH'], []],
  ['bao nhiêu ch đăng ký trưng bày tủ mát', ['Tủ mát'], []],
  ['tb tủ mát của Thủy chưa chụp', ['Tủ mát', 'Nguyễn Hoàng Bích Thủy', 'chưa chụp'], []],
  ['kh nào đủ 6 bộ ảnh', ['đủ ≥ 6 bộ ảnh', 'danh sách KH'], []],
  ['ch đã chụp ảnh theo nv', ['đã chụp', 'theo NV'], []],
  ['display xốt chinsu', ['CHIN-SU'], []],
  ['cuộc thi đại sứ cà phê', ['Cà phê'], []],
  ['trưng bày kệ sắt homey', ['Kệ sắt'], []],
  ['ai chụp trưng bày tốt nhất', ['Trưng bày', 'theo NV', 'cao → thấp'], []],
  ['ch tham gia trưng bày tết', ['Tết'], []],
];

void runBank(String path) {
  final d = jsonDecode(File(path).readAsStringSync()) as Map<String, dynamic>;
  final e = QaEngine(d, (d['kh'] as List).cast<Map<String, dynamic>>(), (d['nv'] as List).cast<Map<String, dynamic>>(),
      (d['ml'] as List).cast<String>());
  var bad = 0;
  final left = <String, int>{};
  for (final b in bank) {
    final q = b[0] as String;
    final a = e.answer(q);
    final title = a == null ? '(null)' : '${((a.items.first['r'] as List).first as Map)['x']}';
    final miss = [for (final x in b[1] as List) if (!title.contains(x as String)) x];
    final extra = [for (final x in b[2] as List) if (title.contains(x as String)) x];
    final l = '${e.lastParse?['left'] ?? ''}';
    for (final w in l.split(' ')) {
      if (w.isNotEmpty) left[w] = (left[w] ?? 0) + 1;
    }
    if (miss.isNotEmpty || extra.isNotEmpty) {
      bad++;
      print('✗ "$q"\n    → $title\n    thiếu $miss thừa $extra  (chữ lạ: "$l")');
    }
  }
  print('\n${bank.length} câu · sai $bad · chữ chưa hiểu: $left');
}
