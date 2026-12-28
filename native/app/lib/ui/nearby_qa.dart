// Hỏi đáp 📍 theo bán kính trong ô 🔍 (user chốt 28/12/2026), vd:
//   "trong bán kính 300m CH nào có bán Vivant?"  ·  "300m quanh đây CH nào chưa nhập Kokomi"
//   "quanh CH 2007765 500m ai bán Omachi tô"      ·  "CH Off Premise gần đây chưa có Wake up 247"
// Tâm = vị trí máy (hoặc Mã KH nhắc trong câu); SP hiểu bằng bộ từ khoá của ô 🔍 (QaEngine.productIn);
// dữ liệu = CH gần đây (App.py nearby_export, 3 tháng). Kết quả: bản đồ nhỏ + danh sách CH như trang 📍.
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import 'nearby_page.dart';
import 'qa_engine.dart';
import 'search_panel.dart' show SearchNav;
import 'theme.dart';

class NbQuery {
  final double radius;
  final bool radiusSaid; // câu có ghi bán kính
  final bool missing; // hỏi CH CHƯA nhập
  final List<String> nums; // các số trong câu (dò Mã KH làm tâm)
  final Set<String> l1; // 'off' / 'on'
  final ({Set<String> brands, Set<String> groups, String label, bool single, String phrase, bool alias})? prod;
  final List<String> extra; // chữ còn lại trong câu (dò thêm tên SKU, vd "cà phê CHẤT")
  NbQuery(this.radius, this.radiusSaid, this.missing, this.nums, this.l1, this.prod, this.extra);

  String get sig => '$radius|$missing|${nums.join(',')}|${l1.join(',')}|${prod?.phrase}|${extra.join(' ')}';
}

const _stopPhrases = [
  'cua hang', 'tap hoa', 'ban kinh', 'xung quanh', 'quanh day', 'gan day', 'gan toi', 'gan nhat', 'lan can',
  'dinh vi', 'off premise', 'on premise', 'kenh off', 'kenh on', 'san pham', 'nhan hang', 'co ban', 'da nhap',
  'vi tri', 'khu vuc', 'danh sach', 'bao nhieu', 'nhung ch', 'cac ch',
];
const _stopWords = {
  'trong', 'ch', 'kh', 'nao', 'co', 'ban', 'nhap', 'mua', 'lay', 'dat', 'chua', 'khong', 'ko', 'k', 'hong',
  'quanh', 'gan', 'day', 'off', 'on', 'ai', 'cac', 'nhung', 'm', 'km', 'met', 'la', 'sp', 'sku', 'nhan', 'cua',
  'hang', 'o', 'tai', 'toi', 'minh', 'cho', 'xem', 'tim', 'list', 'da', 've', 'voi', 'va', 'hay', 'thi', 'nhe',
  'nha', 'bro', 'oi', 'di', 'chiu', 'loai', 'mat', 'nay', 'do', 'kia', 'quan', 'tiem', 'diem', 'nguoi', 'gi',
  'duoc', 'nhieu', 'it', 'nhat', 'thang', 'xa', 'cach', 'vong', 'tren', 'duoi', 'hien',
};

const _near = ['ban kinh', 'xung quanh', 'quanh day', 'quanh', 'gan day', 'gan toi', 'gan nhat', 'lan can', 'dinh vi'];

/// null = không phải câu hỏi theo bán kính.
NbQuery? parseNearbyQuery(String q, QaEngine qa, {bool force = false}) {
  final t = ' ${qaNorm(q)} ';
  if (t.trim().isEmpty) return null;
  double? r;
  String? rTok;
  final m = RegExp(r' (\d+) ?(km|m|met) ').firstMatch(t);
  if (m != null) {
    final v = double.parse(m.group(1)!);
    r = m.group(2) == 'km' ? v * 1000 : v;
    rTok = m.group(1);
  }
  final hasNear = _near.any((w) => t.contains(' $w '));
  if (r == null && !hasNear && !force) return null;
  if (r != null && (r < 20 || r > 5000)) return null;
  // "chưa / không bán, ko nhập…" = hỏi CH CHƯA nhập; "có bán Vivant không?" / "đã nhập chưa?" (cuối câu) = vẫn hỏi CÓ
  final tt = t.trim();
  final missing = RegExp(r' (chua|khong|ko|k|hong) (ban|nhap|co|mua|lay|dat|di|chiu) ').hasMatch(t) ||
      (t.contains(' chua ') && !tt.endsWith(' chua'));
  final nums = [
    for (final x in RegExp(r' (\d{3,9}) ').allMatches(t).map((e) => e.group(1)!))
      if (x != rTok) x,
  ];
  final l1 = <String>{
    if (t.contains(' off premise ') || t.contains(' kenh off ') || t.contains(' off ')) 'off',
    if (t.contains(' on premise ') || t.contains(' kenh on ')) 'on',
  };
  final prod = qa.productIn(q);
  // chữ còn lại (bỏ cụm SP đã hiểu, cụm từ hỏi / vị trí, số) → dò thêm tên SKU
  var rest = t;
  if (prod != null) rest = rest.replaceFirst(' ${prod.phrase} ', ' ');
  for (final ph in _stopPhrases) {
    rest = rest.replaceAll(' $ph ', ' ');
  }
  final extra = [
    for (final w in rest.split(' '))
      if (w.isNotEmpty && !_stopWords.contains(w) && !RegExp(r'^\d+(m|km|met)?$').hasMatch(w)) w,
  ];
  return NbQuery(r ?? 300, r != null, missing, nums, l1, prod, extra);
}

class NearbyQaView extends StatefulWidget {
  final NbQuery q;
  final String query; // câu gốc — dựng lại khi bấm ← từ bản đồ lớn
  const NearbyQaView({super.key, required this.q, this.query = ''});

  @override
  State<NearbyQaView> createState() => _NearbyQaViewState();
}

class _NearbyQaViewState extends State<NearbyQaView> {
  NbData? _d;
  GeoFix? _fix;
  NbOutlet? _kh; // CH làm tâm (Mã KH trong câu)
  String? _err;
  bool _locating = false;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    try {
      final d = await NearbyNav.data();
      if (!mounted) return;
      NbOutlet? kh;
      for (final n in widget.q.nums) {
        for (final o in d.outlets) {
          if (o.code == n) kh = o;
        }
        if (kh != null) break;
      }
      setState(() {
        _d = d;
        _kh = kh;
        _locating = kh == null;
      });
      if (kh != null) return;
      final f = await NearbyGeo.locate(onBetter: (b) {
        if (mounted) setState(() => _fix = b);
      });
      if (mounted) {
        setState(() {
          _fix = f;
          _locating = false;
        });
      }
    } on StateError catch (e) {
      if (mounted) {
        setState(() {
          _err = e.message;
          _locating = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _err = NearbyGeo.last == null ? 'Chưa lấy được vị trí — thử lại, hoặc ghi Mã KH làm tâm (vd "300m quanh 2007765")' : null;
          _fix = NearbyGeo.last;
          _locating = false;
        });
      }
    }
  }

  (Set<int>, String, List<String>)? _skus(NbData d) => nbSkus(widget.q, d);

  @override
  Widget build(BuildContext context) {
    final q = widget.q;
    final muted = mutedText(context);
    final d = _d;
    Widget card(List<Widget> ch) => Card(
          margin: const EdgeInsets.only(bottom: 10),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: ch),
          ),
        );
    final sk = d == null ? null : _skus(d);
    final prodLab = sk?.$2 ?? q.prod?.label;
    final l1Lab = q.l1.isEmpty ? '' : ' (L1: ${q.l1.map((x) => x == 'off' ? 'Off Premise' : 'On Premise').join(', ')})';
    final what = prodLab == null ? '' : ' ${q.missing ? 'CHƯA nhập' : 'có nhập'} $prodLab';
    if (d == null || (_kh == null && _fix == null)) {
      return card([
        Text('📍 Hiểu là: CH$l1Lab trong ${fmtDist(q.radius)} quanh vị trí của bạn$what',
            style: const TextStyle(fontWeight: FontWeight.w800)),
        const SizedBox(height: 6),
        Text(
          _err ?? (d == null ? '⏳ Đang tính dữ liệu CH + SP 3 tháng…' : (_locating ? '⏳ Đang lấy vị trí…' : '')),
          style: TextStyle(color: _err != null ? const Color(0xFFC53030) : muted),
        ),
      ]);
    }
    final center = _kh?.pos ?? _fix!.pos;
    final cLab = _kh != null ? 'CH ${_kh!.name} (${_kh!.code})' : 'vị trí của bạn';
    final skus = sk?.$1;
    final skuNames = sk?.$3 ?? const <String>[];
    final l1Full = {
      for (final o in d.outlets)
        if (o.l1.isNotEmpty && q.l1.any((x) => o.l1.toLowerCase().contains('$x premise'))) o.l1,
    };
    final inR = <(NbOutlet, double)>[];
    final c = center;
    for (final o in d.outlets) {
      if ((o.pos.latitude - c.latitude).abs() * 111000 > q.radius) continue;
      final m = meters(c, o.pos);
      if (m > q.radius) continue;
      if (l1Full.isNotEmpty && !l1Full.contains(o.l1)) continue;
      inR.add((o, m));
    }
    inR.sort((a, b) => a.$2.compareTo(b.$2));
    double dsOf(NbOutlet o) {
      if (skus == null) return o.total;
      var v = 0.0;
      o.sku.forEach((k, x) {
        if (skus.contains(k)) v += x;
      });
      return v;
    }

    final rows = [
      for (final (o, m) in inR)
        if (skus == null || (q.missing ? dsOf(o) <= 0 : dsOf(o) > 0)) (o, m, dsOf(o)),
    ];
    final noItem = skus != null && skus.isEmpty;
    final head = <Widget>[
      Text(
        '📍 Hiểu là: CH$l1Lab trong ${fmtDist(q.radius)} quanh $cLab$what'
        '${prodLab != null ? ' · 3 tháng ${d.period}' : ''}',
        style: const TextStyle(fontWeight: FontWeight.w800),
      ),
      const SizedBox(height: 4),
      Text(
        noItem
            ? 'Không thấy "$prodLab" trong dữ liệu SP 3 tháng.'
            : prodLab == null
                ? '${inR.length} CH trong bán kính.'
                : '${rows.length}/${inR.length} CH trong bán kính ${q.missing ? 'chưa' : 'có'} nhập $prodLab'
                    '${skus != null && skuNames.length <= 6 ? ' · SKU: ${skuNames.join('; ')}' : ''}.',
        style: TextStyle(color: muted, fontWeight: FontWeight.w600),
      ),
      if (_kh == null && _fix != null)
        Text('Vị trí sai số ~${_fix!.acc.round()}m${_locating ? ' · đang làm chính xác thêm…' : ''}',
            style: TextStyle(fontSize: 11.5, color: muted)),
      const SizedBox(height: 8),
      SizedBox(height: 240, child: _map(center, q.radius, inR, {for (final r in rows) r.$1.code})),
      const SizedBox(height: 6),
      Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton.icon(
          onPressed: () => NearbyNav.openAt(
            center,
            _kh != null ? '${_kh!.name} (${_kh!.code})' : 'Vị trí của bạn',
            q.radius <= 300 ? 300 : (q.radius <= 500 ? 500 : 1000),
            l1: l1Full,
            prod: skus == null || noItem ? null : NbProdFilter(skus, q.missing, prodLab ?? ''),
            back: () {
              SearchNav.restore = widget.query;
              SearchNav.open?.call();
            },
          ),
          icon: const Icon(Icons.map_outlined, size: 18),
          label: const Text('Mở trên bản đồ lớn'),
        ),
      ),
    ];
    final show = rows.take(40).toList();
    return card([
      ...head,
      const Divider(),
      if (rows.isEmpty && !noItem)
        Padding(
          padding: const EdgeInsets.all(6),
          child: Text('Không có CH nào${what.isEmpty ? '' : what} trong ${fmtDist(q.radius)} — thử 500m / 1km.'),
        ),
      for (final (o, m, v) in show)
        ListTile(
          dense: true,
          contentPadding: const EdgeInsets.symmetric(horizontal: 4),
          leading: CircleAvatar(
            radius: 19,
            backgroundColor: q.missing ? const Color(0xFFC53030) : Brand.blue,
            child: Text(fmtDist(m), style: const TextStyle(fontSize: 10, color: Colors.white, fontWeight: FontWeight.w700)),
          ),
          title: Text('${o.name} (${o.code})', style: const TextStyle(fontWeight: FontWeight.w700)),
          subtitle: Text(
            '${o.nv}${o.thu.isNotEmpty ? ' · Thứ ${o.thu}' : ''}${o.l1.isNotEmpty ? ' · ${o.l1Short}' : ''}\n'
            '${prodLab != null && !q.missing ? 'DS $prodLab 3T: ${fmtMoney(v)}' : 'DS 3 tháng: ${fmtMoney(o.total)}'}'
            '${o.addr.isNotEmpty ? ' · ${o.addr}' : ''}',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
          isThreeLine: true,
          trailing: IconButton(
            tooltip: 'Chỉ đường (Google Maps)',
            icon: const Icon(Icons.directions, color: Brand.blue),
            onPressed: () => openDirections(context, o.pos),
          ),
          onTap: () {
            final others = [
              for (final n in inR)
                if (n.$1.code != o.code) (n.$1, meters(o.pos, n.$1.pos)),
            ]..sort((a, b) => a.$2.compareTo(b.$2));
            Navigator.of(context).push(MaterialPageRoute(
              builder: (_) => NearbyDetailPage(
                data: d,
                outlet: o,
                fromCenter: m,
                neighbors: others,
                radius: q.radius,
                centerLabel: cLab,
                l1: q.l1.map((x) => x == 'off' ? 'Off Premise' : 'On Premise').join(', '),
              ),
            ));
          },
        ),
      if (rows.length > show.length)
        Padding(
          padding: const EdgeInsets.all(6),
          child: Text('… còn ${rows.length - show.length} CH — bấm "Mở trên bản đồ lớn" để xem hết',
              style: TextStyle(color: muted, fontStyle: FontStyle.italic)),
        ),
    ]);
  }

  Widget _map(LatLng c, double r, List<(NbOutlet, double)> all, Set<String> hit) {
    final zoom = r <= 300 ? 16.6 : (r <= 500 ? 15.9 : (r <= 1000 ? 14.9 : 14.9 - math.log(r / 1000) / math.ln2));
    final me = _fix?.pos;
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: FlutterMap(
        key: ValueKey('${c.latitude},${c.longitude},$r'),
        options: MapOptions(
          initialCenter: c,
          initialZoom: zoom,
          interactionOptions: const InteractionOptions(flags: InteractiveFlag.all & ~InteractiveFlag.rotate),
        ),
        children: [
          TileLayer(
            urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
            userAgentPackageName: 'com.tantan.kpi_native',
            maxZoom: 19,
          ),
          CircleLayer(circles: [
            CircleMarker(
              point: c,
              radius: r,
              useRadiusInMeter: true,
              color: Brand.blue.withValues(alpha: 0.10),
              borderColor: Brand.blue,
              borderStrokeWidth: 1.5,
            ),
          ]),
          MarkerLayer(markers: [
            for (final (o, _) in all)
              if (!hit.contains(o.code))
                Marker(
                  point: o.pos,
                  width: 10,
                  height: 10,
                  child: Container(
                    decoration: const BoxDecoration(color: Color(0xFFA0AEC0), shape: BoxShape.circle),
                  ),
                ),
            for (final (o, _) in all)
              if (hit.contains(o.code))
                Marker(
                  point: o.pos,
                  width: 28,
                  height: 28,
                  alignment: Alignment.topCenter,
                  child: Tooltip(
                    message: '${o.name} (${o.code})',
                    child: Icon(Icons.location_on,
                        size: 28, color: widget.q.missing ? const Color(0xFFC53030) : Brand.blue),
                  ),
                ),
            if (me != null && _kh == null)
              Marker(
                point: me,
                width: 20,
                height: 20,
                child: Container(
                  decoration: BoxDecoration(
                    color: const Color(0xFF38A169),
                    shape: BoxShape.circle,
                    border: Border.all(color: Colors.white, width: 3),
                  ),
                ),
              ),
          ]),
        ],
      ),
    );
  }
}

/// SKU của mặt hàng được hỏi + nhãn hiển thị. 1 nhóm STD → SKU có đủ chữ của tên nhóm; còn lại → SKU thuộc
/// nhãn / ngành. Câu còn chữ khớp tên SKU (vd "cà phê CHẤT", "Omachi ly bò") → chỉ giữ SKU có đủ các chữ đó.
(Set<int>, String, List<String>)? nbSkus(NbQuery q, NbData d) {
    final p = q.prod;
    final extra = q.extra;
    List<String> toks(int i) => qaNorm(d.skuName[i]).split(' ');
    Set<int> cand;
    var lab = p?.label ?? '';
    if (p == null) {
      if (extra.isEmpty) return null;
      cand = {for (var i = 0; i < d.skuName.length; i++) i};
    } else {
      cand = {};
      if (p.single) {
        final w = qaNorm(p.groups.first).split(' ').where((x) => x.isNotEmpty).toList();
        cand = {
          for (var i = 0; i < d.skuName.length; i++)
            if (w.every((x) => toks(i).contains(x))) i,
        };
      }
      if (cand.isEmpty && p.alias) {
        // tên gọi khác nhiều nhóm SP: SKU khớp chữ của 1 trong các nhóm (bỏ chữ đầu 'mì', 'nước'…)
        final gw = [
          for (final g in p.groups) qaNorm(g).split(' ').where((x) => x.isNotEmpty).skip(1).toList(),
        ];
        cand = {
          for (var i = 0; i < d.skuName.length; i++)
            if (gw.any((w) => w.isNotEmpty && w.every((x) => toks(i).contains(x)))) i,
        };
      }
      if (cand.isEmpty) {
        final bs = {for (final b in p.brands) qaNorm(b)};
        final bi = {for (var i = 0; i < d.brands.length; i++) if (bs.contains(qaNorm(d.brands[i]))) i};
        cand = {for (var i = 0; i < d.skuName.length; i++) if (bi.contains(d.skuBrand[i])) i};
      }
    }
    // chữ thêm có trong tên SKU ứng viên → lọc SKU có ĐỦ các chữ đó
    final known = <String>{for (final i in cand) ...toks(i)};
    final ex = [for (final w in extra) if (known.contains(w)) w];
    if (ex.isNotEmpty) {
      final f = {for (final i in cand) if (ex.every((w) => toks(i).contains(w))) i};
      if (f.isNotEmpty) {
        cand = f;
        final orig = [
          for (final w in ex)
            d.skuName[f.first].split(' ').firstWhere((x) => qaNorm(x) == w, orElse: () => w),
        ].join(' ');
        lab = p == null ? (f.length == 1 ? d.skuName[f.first] : orig) : '${p.label} $orig';
      }
    } else if (p == null) {
      return null;
    }
    final names = [for (final i in cand) d.skuName[i]]..sort();
    return (cand, lab, names);
}
