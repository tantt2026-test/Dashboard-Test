import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'charts.dart';
import 'filter_widgets.dart';
import 'report_table.dart';
import 'search_panel.dart';
import 'theme.dart';

/// Vẽ native danh sách item do pipeline/report_doc.py xuất ra từ App.py.
Color? hexColor(Object? v) {
  if (v is! String || !v.startsWith('#') || v.length < 7) return null;
  final n = int.tryParse(v.substring(1, 7), radix: 16);
  return n == null ? null : Color(0xFF000000 | n);
}

TextAlign _align(Object? a) => switch (a) {
      'c' => TextAlign.center,
      'r' => TextAlign.right,
      _ => TextAlign.left,
    };

List<InlineSpan> runSpans(List runs, {Color? color, double? size, BuildContext? ctx}) => [
      for (final r in runs.cast<Map>())
        TextSpan(
          text: r['x'] as String,
          style: TextStyle(
            fontWeight: r['b'] == 1 ? FontWeight.w700 : null,
            fontStyle: r['i'] == 1 ? FontStyle.italic : null,
            color: (ctx != null ? adaptFg(ctx, hexColor(r['c'])) : hexColor(r['c'])) ?? color,
            fontSize: size,
          ),
        )
    ];

class ReportItems extends StatelessWidget {
  final List<Map<String, dynamic>> items;
  final bool wide;
  const ReportItems({super.key, required this.items, required this.wide});

  @override
  Widget build(BuildContext context) {
    // tiêu đề gần nhất phía trên mỗi bảng → tên bảng khi xem toàn màn hình
    String? lastTitle;
    final children = <Widget>[];
    for (final it in items) {
      if (it['t'] == 'h') {
        lastTitle = (it['r'] as List).map((r) => (r as Map)['x']).join().trim();
      }
      children.add(_item(context, it, lastTitle));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
  }

  Widget _item(BuildContext context, Map<String, dynamic> it, String? title) {
    switch (it['t']) {
      case 'h':
        final lv = (it['lv'] as int?) ?? 3;
        return Padding(
          padding: EdgeInsets.only(top: lv <= 3 ? 10 : 14, bottom: 6),
          child: Text.rich(
            TextSpan(children: runSpans(it['r'] as List, color: adaptFg(context, Brand.blue), ctx: context)),
            textAlign: lv <= 3 ? TextAlign.center : _align(it['al']),
            style: TextStyle(
              // 'fs': tiêu đề bảng phóng to (×3 cỡ chữ thường 13), màn hẹp tự nhỏ lại cho vừa
              fontSize: it['fs'] is num
                  ? (it['fs'] as num) / 3 * math.min(39.0, math.max(20.0, MediaQuery.of(context).size.width / 16))
                  : (lv <= 2 ? 18 : (lv == 3 ? 16 : 14)),
              height: it['fs'] is num ? 1.2 : null,
              fontWeight: FontWeight.w800,
              color: adaptFg(context, Brand.blue),
            ),
          ),
        );
      case 'p':
        final cap = it['cap'] == 1;
        final li = it['li'] == 1;
        final text = Text.rich(
          TextSpan(children: runSpans(it['r'] as List, ctx: context)),
          textAlign: cap ? TextAlign.center : _align(it['al']),
          style: TextStyle(
            fontSize: cap ? 12 : 13,
            height: 1.45,
            color: cap ? mutedText(context) : (isDark(context) ? Brand.darkText : const Color(0xFF1A202C)),
          ),
        );
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: li
              ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  const Padding(padding: EdgeInsets.only(right: 6, top: 1), child: Text('•')),
                  Expanded(child: text),
                ])
              : text,
        );
      case 'box':
        final bd = hexColor(it['bd']) ?? Brand.blue;
        final boxBg = adaptBg(context, hexColor(it['bg']), dark: Brand.darkPanelBg) ??
            (isDark(context) ? Brand.darkPanelBg : const Color(0xFFF0F7FF));
        final boxItems = (it['ch'] as List).cast<Map<String, dynamic>>();
        // Khung nhận xét / đề xuất: chọn được chữ + nút copy góc phải trên
        return Container(
          margin: const EdgeInsets.symmetric(vertical: 8),
          decoration: BoxDecoration(
            color: boxBg,
            borderRadius: BorderRadius.circular(8),
            border: Border(left: BorderSide(color: bd, width: 4)),
          ),
          child: Stack(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 40, 12),
              child: keepLight(
                context,
                boxBg,
                DefaultTextStyle.merge(
                  style: TextStyle(color: isDark(context) ? Brand.darkText : const Color(0xFF1A202C)),
                  child: SelectionArea(child: ReportItems(items: boxItems, wide: wide)),
                ),
              ),
            ),
            Positioned(top: 4, right: 4, child: _CopyButton(text: boxPlainText(boxItems), color: bd)),
          ]),
        );
      case 'exp':
        // Mục thu gọn (st.expander của App.py, vd Kết quả ngày theo từng NV): mặc định chỉ hiện tiêu đề
        final expDark = isDark(context);
        return Container(
          margin: const EdgeInsets.symmetric(vertical: 4),
          decoration: BoxDecoration(
            color: expDark ? Brand.darkPanelBg : Colors.white,
            borderRadius: BorderRadius.circular(8),
            border: Border.all(color: expDark ? Brand.darkTileBorder : const Color(0xFFCBD5E0)),
          ),
          child: Theme(
            data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              // nhớ mục đang mở theo tên (bỏ phần " · 15 KH" đổi theo bộ lọc) → lọc xong vẽ lại vẫn mở
              key: ValueKey('exp:${_expKey(it['title'])}'),
              initiallyExpanded: _expOpen[_expKey(it['title'])] ?? it['open'] == true,
              onExpansionChanged: (v) => _expOpen[_expKey(it['title'])] = v,
              tilePadding: const EdgeInsets.symmetric(horizontal: 12),
              childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
              iconColor: expDark ? Brand.darkText : null,
              collapsedIconColor: expDark ? Brand.darkText : null,
              title: Text(it['title'] as String? ?? '',
                  style: TextStyle(
                      fontSize: 14, fontWeight: FontWeight.w700, color: expDark ? Brand.darkText : const Color(0xFF1A365D))),
              children: [ReportItems(items: (it['ch'] as List).cast<Map<String, dynamic>>(), wide: wide)],
            ),
          ),
        );
      case 'cards':
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: _Cards(cards: (it['it'] as List).cast<Map<String, dynamic>>(), wide: wide),
        );
      case 'msg':
        final (bg, fg, icon) = switch (it['lv']) {
          'error' => (const Color(0xFFFED7D7), const Color(0xFF742A2A), Icons.error_outline),
          'warning' => (const Color(0xFFFEFCBF), const Color(0xFF744210), Icons.warning_amber),
          'success' => (const Color(0xFFC6F6D5), const Color(0xFF22543D), Icons.check_circle_outline),
          _ => (const Color(0xFFEBF8FF), const Color(0xFF2A4365), Icons.info_outline),
        };
        return Container(
          margin: const EdgeInsets.symmetric(vertical: 6),
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(6)),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(icon, size: 18, color: fg),
            const SizedBox(width: 8),
            Expanded(child: Text(it['x'] as String, style: TextStyle(color: fg, fontSize: 13))),
          ]),
        );
      case 'tbl':
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: ReportTable(data: it, title: title),
        );
      case 'filters':
        return StreamlitFilterGroup(item: it);
      case 'search':
        return SearchPanel(
            key: ValueKey(identityHashCode(it['d'])), data: (it['d'] as Map).cast<String, dynamic>(), wide: wide);
      case 'bar':
        return Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: BarChartView(data: it));
      case 'pie':
        return Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: PieChartView(data: it));
      default:
        return const SizedBox.shrink();
    }
  }
}

String _runsText(Object? runs) =>
    runs is List ? runs.map((r) => (r as Map)['x'] ?? '').join().trim() : '';

/// Chữ thuần của 1 khung nhận xét để copy (bỏ dòng tiêu đề viết hoa đầu khung, vd "📝 NHẬN XÉT …").
String boxPlainText(List<Map<String, dynamic>> items) {
  final lines = <String>[];
  void walk(List<Map<String, dynamic>> xs) {
    for (final x in xs) {
      switch (x['t']) {
        case 'p' || 'h':
          final s = _runsText(x['r']);
          if (s.isNotEmpty) lines.add(x['li'] == 1 ? '• $s' : s);
        case 'box' || 'exp':
          walk(((x['ch'] as List?) ?? const []).cast<Map<String, dynamic>>());
        case 'tbl':
          for (final r in ((x['b'] as List?) ?? const [])) {
            lines.add((r as List).map((c) => '${(c as Map)['x'] ?? ''}'.replaceAll('\n', ' ')).join('\t'));
          }
      }
    }
  }

  walk(items);
  if (lines.length > 1) {
    final first = lines.first;
    final letters = first.replaceAll(RegExp(r'[^A-Za-zÀ-ỹ]'), '');
    if (letters.isNotEmpty && letters == letters.toUpperCase()) lines.removeAt(0);
  }
  return lines.join('\n');
}

class _CopyButton extends StatefulWidget {
  final String text;
  final Color color;
  const _CopyButton({required this.text, required this.color});

  @override
  State<_CopyButton> createState() => _CopyButtonState();
}

class _CopyButtonState extends State<_CopyButton> {
  bool _done = false;

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.text));
    if (!mounted) return;
    setState(() => _done = true);
    ScaffoldMessenger.maybeOf(context)
      ?..hideCurrentSnackBar()
      ..showSnackBar(const SnackBar(content: Text('Đã copy nội dung'), duration: Duration(seconds: 2)));
    await Future<void>.delayed(const Duration(seconds: 2));
    if (mounted) setState(() => _done = false);
  }

  @override
  Widget build(BuildContext context) => IconButton(
        tooltip: 'Copy nội dung',
        visualDensity: VisualDensity.compact,
        iconSize: 18,
        onPressed: widget.text.isEmpty ? null : _copy,
        icon: Icon(_done ? Icons.check : Icons.copy_rounded, color: widget.color),
      );
}

class _Cards extends StatelessWidget {
  final List<Map<String, dynamic>> cards;
  final bool wide;
  const _Cards({required this.cards, required this.wide});

  /// Số thẻ / hàng: chia đều các hàng (16 thẻ → 2 hàng × 8, 18 → 3 × 6, 2 → 2 thẻ rộng nửa màn hình),
  /// mỗi thẻ rộng tối thiểu ~170px; điện thoại 2 thẻ / hàng.
  static int perRowFor(int n, double width, bool wide) {
    if (n <= 1) return 1;
    final maxCols = wide ? (width / 170).floor().clamp(2, 8) : 2;
    final rows = (n / maxCols).ceil();
    return (n / rows).ceil();
  }

  @override
  Widget build(BuildContext context) {
    // thẻ 'full' (vd SELL OUT BY CAT): rộng cả hàng, nằm dưới cùng
    final cards = [for (final c in this.cards) if (c['full'] == null) c];
    final full = [for (final c in this.cards) if (c['full'] != null) c];
    return LayoutBuilder(builder: (ctx, c) {
      final perRow = perRowFor(cards.length, c.maxWidth, wide);
      final w = (c.maxWidth - 8 * (perRow - 1)) / perRow;
      return Column(children: [
        for (var i = 0; i < cards.length; i += perRow)
          Padding(
            padding: EdgeInsets.only(top: i == 0 ? 0 : 8),
            // cùng hàng cao bằng nhau; hàng thiếu thẻ: giữ độ rộng, căn giữa
            child: IntrinsicHeight(
              child: Row(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                for (var j = i; j < math.min(i + perRow, cards.length); j++) ...[
                  if (j > i) const SizedBox(width: 8),
                  SizedBox(width: w, child: _card(context, cards[j], j)),
                ],
              ]),
            ),
          ),
        for (final (k, f) in full.indexed)
          Padding(
            padding: EdgeInsets.only(top: cards.isEmpty && k == 0 ? 0 : 8),
            child: SizedBox(width: c.maxWidth, child: _card(context, f, cards.length + k, fill: false)),
          ),
      ]);
    });
  }

  Widget _card(BuildContext context, Map<String, dynamic> card, int index, {bool fill = true}) {
    // Mọi thẻ dùng chung format thẻ Hiệu Suất: vạch màu nhấn mép trên + tiêu đề màu nhấn,
    // số to màu trung tính, dòng phụ xám; nền thẻ theo giao diện (bỏ nền màu riêng của từng báo cáo).
    final dark = isDark(context);
    final accent = metricAccent(ac: hexColor(card['ac']), c: hexColor(card['c']), i: index);
    final titleColor = metricTitle(context, accent);
    // 1 dòng, tự co chữ cho vừa thẻ (tiêu đề / dòng phụ ngắn)
    Widget fit(Widget t) => FittedBox(fit: BoxFit.scaleDown, child: t);
    final sv = {for (final i in (card['sv'] as List? ?? const [])) (i as num).toInt()};
    // số ngắn: to, tự co cho vừa thẻ; nội dung dài (vd "OFF: 458/1188 CH ... ON: ..."):
    // cỡ vừa, xuống dòng — tránh chữ bị co quá nhỏ
    Widget value(String v) {
      final long = v.length > 22 || v.contains('\n');
      final text = Text(v,
          textAlign: TextAlign.center,
          style: TextStyle(
              color: metricValue(context),
              fontWeight: FontWeight.w800,
              fontSize: long ? 14 : 20,
              height: long ? 1.35 : null,
              fontFeatures: const [FontFeature.tabularFigures()]));
      return long ? text : fit(text);
    }

    return MetricShell(
      accent: accent,
      fill: fill,
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        if (card['grid'] is List) ...[
          // thẻ nhiều cột: tiêu đề + các cột "nhãn — số" (tự co vừa ô) + chú thích
          fit(Text(card['l'] as String,
              maxLines: 1,
              style: TextStyle(
                  color: titleColor,
                  fontWeight: FontWeight.w800,
                  fontSize: 12.5))),
          const SizedBox(height: 6),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final (ci, col) in (card['grid'] as List).indexed) ...[
              if (ci > 0) const SizedBox(width: 20),
              Expanded(
                child: Column(children: [
                  for (final r in (col as List))
                    Container(
                      padding: const EdgeInsets.symmetric(vertical: 3),
                      decoration:
                          BoxDecoration(border: Border(bottom: BorderSide(color: dark ? Brand.darkTileBorder : Brand.cardBorder))),
                      child: Row(children: [
                        Expanded(
                            child: Align(
                                alignment: Alignment.centerLeft,
                                child: fit(Text('${(r as List)[0]}',
                                    style: TextStyle(
                                        fontWeight: FontWeight.w700, color: mutedText(context), fontSize: 13))))),
                        const SizedBox(width: 8),
                        Flexible(
                            child: fit(Text('${r[1]}',
                                style: TextStyle(
                                    fontWeight: FontWeight.w800,
                                    fontSize: 16,
                                    color: dark ? Brand.darkText : const Color(0xFF1A202C), // số TH/CT/%
                                    fontFeatures: const [FontFeature.tabularFigures()])))),
                      ]),
                    ),
                ]),
              ),
            ],
          ]),
          for (final s in (card['s'] as List? ?? const []))
            Padding(
                padding: const EdgeInsets.only(top: 4),
                child: fit(Text('$s', style: TextStyle(fontSize: 11.5, color: mutedText(context))))),
        ] else ...[
        // tiêu đề: mỗi dòng (xuống dòng bằng <br> bên App.py) tự co vừa 1 dòng
        for (final line in (card['l'] as String).split('\n'))
          fit(Text(line,
              textAlign: TextAlign.center,
              maxLines: 1,
              style: TextStyle(
                  color: titleColor,
                  fontWeight: FontWeight.w800,
                  fontSize: 12.5))),
        const SizedBox(height: 4),
        value(card['v'] as String),
        for (final (i, s) in (card['s'] as List? ?? const []).indexed)
          if (sv.contains(i))
            // dòng số phụ (vd DS Combo/DS Ngày/%): cùng cỡ/màu dòng số chính, tự co vừa thẻ
            Padding(padding: const EdgeInsets.only(top: 6), child: value(s as String))
          else
            Padding(
              padding: const EdgeInsets.only(top: 2),
              child: () {
                final t = Text(s as String,
                    textAlign: TextAlign.center, style: TextStyle(fontSize: 11.5, color: mutedText(context)));
                return (s.length <= 40 && !s.contains('\n')) ? fit(t) : t;
              }(),
            ),
        ],
      ]),
    );
  }
}

/// Trạng thái mở / đóng của các mục thu gọn (st.expander) — giữ qua các lần lọc / tải lại trong phiên.
final Map<String, bool> _expOpen = {};
String _expKey(Object? title) => '$title'.split(' · ').first.trim();
