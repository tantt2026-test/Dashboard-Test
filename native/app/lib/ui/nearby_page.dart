import 'dart:async';
import 'dart:io' show Platform;
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

import '../data/report_repository.dart';
import 'app_scale.dart';
import 'app_theme_mode.dart';
import 'filter_widgets.dart';
import 'nearby_qa.dart';
import 'qa_engine.dart';
import 'search_panel.dart' show SearchButton;
import 'text_norm.dart';
import 'theme.dart';

/// 📍 CH gần đây (user chốt 28/12/2026): lấy định vị máy (hoặc chọn 1 CH làm tâm) → các CH trong bán kính
/// 300m (đổi được) trên bản đồ OpenStreetMap + danh sách theo khoảng cách. Chọn CH A → gợi ý SP (Nhãn / SKU,
/// 3 tháng gần nhất) mà CH lân cận có nhập còn A chưa (cơ hội), và SP A có nhập còn CH lân cận chưa (thế mạnh).
/// Dữ liệu: App.py nearby_export (tính tại chỗ bằng Python của app).
class NearbyPage extends StatefulWidget {
  final ReportRepository repo;
  final String monthKey;
  final Widget? leading;
  const NearbyPage({super.key, required this.repo, required this.monthKey, this.leading});

  @override
  State<NearbyPage> createState() => _NearbyPageState();
}

/// Nút 📍 cạnh nút 🔍 trên thanh tiêu đề các báo cáo — HomeShell gán [open] (null = máy không tự tính được → ẩn).
class NearbyNav {
  static VoidCallback? open;

  /// Tải dữ liệu CH gần đây của tháng / Sale Sup đang xem (HomeShell gán) — dùng chung cho trang 📍 và ô 🔍.
  static Future<Map<String, dynamic>> Function()? load;
  static Map<String, dynamic>? _raw;
  static NbData? _parsed;
  static Future<NbData> data() async {
    final f = load;
    if (f == null) throw StateError('Máy này chưa có bộ tính tại chỗ (cần app Mac / APK bản đầy đủ)');
    final j = await f();
    if (!identical(j, _raw) || _parsed == null) {
      _parsed = NbData.fromJson(j);
      _raw = j;
    }
    return _parsed!;
  }

  /// Mở trang 📍 với tâm / bán kính / L1 sẵn (từ kết quả hỏi đáp trong ô 🔍).
  static ({LatLng center, String label, double radius, Set<String> l1, NbProdFilter? prod, VoidCallback? back})? pending;
  static void openAt(LatLng c, String label, double radius,
      {Set<String> l1 = const {}, NbProdFilter? prod, VoidCallback? back}) {
    pending = (center: c, label: label, radius: radius, l1: l1, prod: prod, back: back);
    open?.call();
  }
}

/// Lọc SP mang từ ô 🔍 sang bản đồ lớn: chỉ hiện CH có (hoặc chưa — [missing]) nhập các SKU [skus].
class NbProdFilter {
  final Set<int> skus;
  final bool missing;
  final String label;
  const NbProdFilter(this.skus, this.missing, this.label);

  double ds(NbOutlet o) {
    var v = 0.0;
    o.sku.forEach((k, x) {
      if (skus.contains(k)) v += x;
    });
    return v;
  }

  bool hit(NbOutlet o) => missing ? ds(o) <= 0 : ds(o) > 0;
}

class GeoFix {
  final LatLng pos;
  final double acc; // sai số (m)
  final DateTime at;
  GeoFix(this.pos, this.acc, this.at);
}

/// Lấy vị trí NHANH (user 28/12: Mac bấm 'Vị trí của tôi' chờ lâu): Mac không có GPS (chỉ WiFi) nên
/// xin độ chính xác cao nhất chỉ làm macOS chờ 10–20 giây mà không chính xác hơn. Cách lấy:
///  1. vị trí vừa đo < 2 phút → dùng ngay;  2. vị trí máy biết gần nhất < 10 phút → dùng ngay;
///  (1, 2 vẫn đo lại chạy nền → [onBetter] cập nhật);  3. không có → đo mới (Mac: mức vừa ~100m, tối đa 8s;
///  Android: GPS mức cao, tối đa 12s).
class NearbyGeo {
  static GeoFix? last;
  static Future<GeoFix>? _inflight;

  static Future<void> _ensurePerm() async {
    if (!await Geolocator.isLocationServiceEnabled()) {
      throw StateError('Định vị (GPS / Dịch vụ định vị) đang tắt — bật lên rồi thử lại');
    }
    var perm = await Geolocator.checkPermission();
    if (perm == LocationPermission.denied) perm = await Geolocator.requestPermission();
    if (perm == LocationPermission.denied || perm == LocationPermission.deniedForever) {
      throw StateError('App chưa được cấp quyền vị trí — vào Cài đặt cho phép rồi thử lại');
    }
  }

  static Future<GeoFix> locate({void Function(GeoFix)? onBetter}) async {
    await _ensurePerm();
    final now = DateTime.now();
    final l = last;
    if (l != null && now.difference(l.at) < const Duration(minutes: 2)) {
      _refresh(onBetter, l);
      return l;
    }
    try {
      final p = await Geolocator.getLastKnownPosition();
      if (p != null && now.difference(p.timestamp) < const Duration(minutes: 10)) {
        final q = last = GeoFix(LatLng(p.latitude, p.longitude), p.accuracy, p.timestamp);
        _refresh(onBetter, q);
        return q;
      }
    } catch (_) {}
    return _measure();
  }

  static Future<GeoFix> _measure() => _inflight ??= () async {
    try {
      final p = await Geolocator.getCurrentPosition(
        locationSettings: LocationSettings(
          accuracy: Platform.isAndroid ? LocationAccuracy.high : LocationAccuracy.medium,
          timeLimit: Duration(seconds: Platform.isAndroid ? 12 : 8),
        ),
      );
      return last = GeoFix(LatLng(p.latitude, p.longitude), p.accuracy, DateTime.now());
    } finally {
      _inflight = null;
    }
  }();

  static void _refresh(void Function(GeoFix)? cb, GeoFix old) {
    _measure().then((f) {
      if (cb != null && (meters(f.pos, old.pos) > 5 || f.acc < old.acc)) cb(f);
    }).catchError((_) {});
  }
}

class NearbyButton extends StatelessWidget {
  const NearbyButton({super.key});

  @override
  Widget build(BuildContext context) {
    final f = NearbyNav.open;
    if (f == null) return const SizedBox.shrink();
    return IconButton(
      tooltip: 'CH gần đây (định vị) · gợi ý SP',
      icon: const Icon(Icons.share_location),
      onPressed: f,
    );
  }
}

class NbOutlet {
  final String code, name, nv, addr, thu, vip, l1;
  final LatLng pos;
  final Map<int, double> sku; // sku idx → DS 3 tháng
  final double total;
  final double? mtd, rr3; // DS MTD tháng đang xem | DS RR 3M (TB 3 tháng trước) — null: App.py cũ chưa gửi
  NbOutlet(this.code, this.name, this.nv, this.addr, this.pos, this.thu, this.vip, this.sku, this.l1,
      [this.mtd, this.rr3])
      : total = sku.values.fold(0.0, (a, b) => a + b);

  /// 'Kênh Off Premise' → 'Off Premise'
  String get l1Short => l1.replaceFirst(RegExp(r'^Kênh\s+', caseSensitive: false), '');
}

class NbData {
  final String period;
  String rrLabel = ''; // các tháng tính RR 3M (vd "T9, T10, T11")
  final List<String> brands;
  final List<String> skuName;
  final List<int> skuBrand;
  final List<NbOutlet> outlets;
  QaEngine? qa; // bộ từ khoá SP (App.py nearby_export 'qa') cho ô tìm trong trang 📍
  NbData(this.period, this.brands, this.skuName, this.skuBrand, this.outlets);

  factory NbData.fromJson(Map<String, dynamic> j) {
    final skus = (j['skus'] as List).cast<List>();
    String s(Object? v) => v?.toString() ?? '';
    QaEngine? qa;
    if (j['qa'] is Map) {
      try {
        qa = QaEngine({'qa': j['qa']}, const [], const [], const ['T12']);
        if (!qa.ok) qa = null;
      } catch (_) {
        qa = null;
      }
    }
    return NbData(
      s(j['period']),
      [for (final b in j['brands'] as List) s(b)],
      [for (final k in skus) s(k[0])],
      [for (final k in skus) (k[1] as num).toInt()],
      [
        for (final o in (j['outlets'] as List).cast<List>())
          NbOutlet(
            s(o[0]), s(o[1]), s(o[2]), s(o[3]),
            LatLng((o[4] as num).toDouble(), (o[5] as num).toDouble()),
            s(o[6]), s(o[7]),
            {for (final r in (o[8] as List).cast<List>()) (r[0] as num).toInt(): (r[1] as num).toDouble()},
            o.length > 9 ? s(o[9]) : '',
            o.length > 10 ? (o[10] as num).toDouble() : null,
            o.length > 11 ? (o[11] as num).toDouble() : null,
          ),
      ],
    )
      ..qa = qa
      ..rrLabel = s(j['rr_label']);
  }

  /// Mặt hàng theo cấp: SKU → chính nó; Nhãn → gộp DS các SKU cùng nhãn.
  Map<int, double> items(NbOutlet o, bool brand) {
    if (!brand) return o.sku;
    final m = <int, double>{};
    o.sku.forEach((k, v) => m[skuBrand[k]] = (m[skuBrand[k]] ?? 0) + v);
    return m;
  }

  String itemName(int i, bool brand) => brand ? brands[i] : skuName[i];
  String? itemBrand(int i, bool brand) => brand ? null : brands[skuBrand[i]];
}

const _dist = Distance();

double meters(LatLng a, LatLng b) => _dist.as(LengthUnit.Meter, a, b);

String fmtMoney(double v) {
  if (v >= 1e9) return '${(v / 1e9).toStringAsFixed(2).replaceAll('.', ',')} tỷ';
  if (v >= 1e6) return '${(v / 1e6).toStringAsFixed(1).replaceAll('.', ',')}tr';
  if (v >= 1e3) return '${(v / 1e3).round()}k';
  return v.round().toString();
}

String fmtDist(double m) => m < 1000 ? '${m.round()}m' : '${(m / 1000).toStringAsFixed(1).replaceAll('.', ',')}km';

Future<void> openDirections(BuildContext context, LatLng p) async {
  final uri = Uri.parse(
    'https://www.google.com/maps/dir/?api=1&destination=${p.latitude},${p.longitude}',
  );
  try {
    if (await launchUrl(uri, mode: LaunchMode.externalApplication)) return;
  } catch (_) {}
  if (context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Không mở được Google Maps')));
  }
}

class _NearbyPageState extends State<NearbyPage> {
  NbData? _data;
  String? _error;
  bool _loading = true;
  bool _locating = false;
  LatLng? _center;
  LatLng? _me; // vị trí máy (nếu đã lấy)
  double? _meAcc; // sai số (m)
  String _centerLabel = '';
  double _radius = 300;
  String? _focus; // CH đang chọn trên bản đồ
  final Set<String> _l1 = {}; // lọc L1 (rỗng = tất cả)
  NbProdFilter? _prod; // lọc SP mang từ ô 🔍
  VoidCallback? _back; // ← quay lại ô 🔍
  final _map = MapController();
  // ô tìm / hỏi trong trang 📍
  final _qCtl = TextEditingController();
  Timer? _qDeb;
  String? _txt; // lọc theo chữ (tên / mã CH, NV, địa chỉ) — đã bỏ dấu
  List<String> _nvTok = const []; // lọc NV (vd "của Thủy")
  String? _qHint; // "Hiểu là: …"
  // bộ lọc thêm (user 28/12/2026): Tên NVBH, Mã KH, Tên KH, VIP MCH, Thứ VT, DS MTD = 0, DS RR 3M = 0
  final Map<String, Object?> _fv = {};

  List<String> _fl(String k) => [for (final x in (_fv[k] as List?) ?? const []) '$x'];
  List<String> _ft(String k) => [
        for (final x in '${_fv[k] ?? ''}'.split(RegExp(r'[,;\n]+')))
          if (x.trim().isNotEmpty) x.trim(),
      ];
  int get _fCount =>
      [_fl('nv'), _fl('vip'), _fl('thu'), _ft('code'), _ft('name')].where((x) => x.isNotEmpty).length +
      (_fv['mtd0'] == true ? 1 : 0) +
      (_fv['rr0'] == true ? 1 : 0);

  /// Có bộ lọc NV / KH / VIP / Thứ / DS (trừ L1) → lọc toàn team, KHÔNG theo bán kính (user chốt 28/12/2026).
  bool get _global => _fCount > 0;

  bool _passTxt(NbOutlet o) {
    if (_txt != null && !fold('${o.code} ${o.name} ${o.nv} ${o.addr}').contains(_txt!)) return false;
    if (_nvTok.isNotEmpty) {
      final nv = ' ${qaNorm(o.nv)} ';
      if (!_nvTok.every((w) => nv.contains(' $w '))) return false;
    }
    return true;
  }

  /// Lọc xong → bản đồ hiện vừa khít nhóm CH vừa lọc.
  void _fitResults() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_mapReady) return;
      final pts = [
        for (final r in _inRadius)
          if (_l1.isEmpty || _l1.contains(r.$1.l1)) r.$1.pos,
      ];
      if (pts.isEmpty) return;
      if (pts.length == 1) {
        _map.move(pts.first, 17);
        return;
      }
      _map.fitCamera(CameraFit.coordinates(coordinates: pts, padding: const EdgeInsets.all(36), maxZoom: 17.5));
    });
  }

  bool _passF(NbOutlet o) {
    final nv = _fl('nv'), vip = _fl('vip'), thu = _fl('thu');
    if (nv.isNotEmpty && !nv.contains(o.nv)) return false;
    if (vip.isNotEmpty && !vip.contains(o.vip)) return false;
    if (thu.isNotEmpty && !thu.contains(o.thu)) return false; // như ô Thứ VT của MCP: khớp đúng giá trị
    final codes = [for (final c in _ft('code')) ...c.split(RegExp(r'\s+'))];
    if (codes.isNotEmpty && !codes.contains(o.code)) return false;
    final names = [for (final n in _ft('name')) fold(n)];
    if (names.isNotEmpty && !names.any((n) => fold(o.name).contains(n))) return false;
    if (_fv['mtd0'] == true && o.mtd != null && o.mtd != 0) return false;
    if (_fv['rr0'] == true && o.rr3 != null && o.rr3 != 0) return false;
    return true;
  }
  bool _mapReady = false;

  @override
  void initState() {
    super.initState();
    final pd = NearbyNav.pending;
    NearbyNav.pending = null;
    if (pd != null) {
      _center = pd.center;
      _centerLabel = pd.label;
      _radius = pd.radius;
      _l1.addAll(pd.l1);
      _prod = pd.prod;
      _back = pd.back;
      final g = NearbyGeo.last;
      if (pd.label == 'Vị trí của bạn' && g != null) {
        _me = g.pos;
        _meAcc = g.acc;
      }
    }
    _load();
  }

  Future<void> _load({bool refresh = false}) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final d = refresh
          ? NbData.fromJson(await widget.repo.nearby(widget.monthKey, refresh: true))
          : await NearbyNav.data();
      if (!mounted) return;
      setState(() {
        _data = d;
        _loading = false;
      });
      if (_center == null) _locate(silent: true);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = '$e'.replaceFirst('Bad state: ', '');
        _loading = false;
      });
    }
  }

  Future<void> _locate({bool silent = false}) async {
    setState(() => _locating = true);
    String? err;
    void apply(GeoFix f, {bool move = true}) {
      if (!mounted) return;
      setState(() {
        _me = f.pos;
        _meAcc = f.acc;
        if (move || _centerLabel == 'Vị trí của bạn') _setCenter(f.pos, 'Vị trí của bạn');
      });
    }

    try {
      final f = await NearbyGeo.locate(onBetter: (b) {
        // đo nền ra điểm mới: chỉ dời tâm nếu tâm vẫn đang là vị trí máy
        if (mounted && _centerLabel == 'Vị trí của bạn') apply(b, move: false);
      });
      apply(f);
    } on StateError catch (e) {
      err = e.message;
    } catch (e) {
      err = NearbyGeo.last != null ? null : 'Chưa lấy được vị trí — thử lại hoặc chọn 1 CH làm tâm';
      if (err == null) apply(NearbyGeo.last!);
    }
    if (!mounted) return;
    setState(() => _locating = false);
    if (err != null && (!silent || _center == null) && !(silent && err.startsWith('App chưa'))) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
    }
  }

  void _setCenter(LatLng p, String label) {
    _center = p;
    _centerLabel = label;
    _focus = null;
    if (_mapReady) _map.move(p, _zoomFor(_radius));
  }

  double _zoomFor(double r) => r <= 300 ? 17 : (r <= 500 ? 16.2 : 15.2);

  /// Mọi CH trong bán kính quanh tâm (chưa lọc L1), gần trước.
  List<(NbOutlet, double)> get _inRadius {
    final d = _data, c = _center;
    if (d == null) return const [];
    if (_global) {
      final out = <(NbOutlet, double)>[
        for (final o in d.outlets)
          if (_passF(o) && (_prod == null || _prod!.hit(o)) && _passTxt(o)) (o, c == null ? -1.0 : meters(c, o.pos)),
      ];
      if (c != null) {
        out.sort((a, b) => a.$2.compareTo(b.$2));
      } else {
        out.sort((a, b) => a.$1.nv != b.$1.nv ? a.$1.nv.compareTo(b.$1.nv) : a.$1.name.compareTo(b.$1.name));
      }
      return out;
    }
    if (c == null) return const [];
    final out = <(NbOutlet, double)>[];
    for (final o in d.outlets) {
      // lọc thô theo độ (≈111km/độ) trước khi tính khoảng cách thật
      if ((o.pos.latitude - c.latitude).abs() * 111000 > _radius) continue;
      if ((o.pos.longitude - c.longitude).abs() * 111000 * math.cos(c.latitude * math.pi / 180) > _radius) {
        continue;
      }
      if (_prod != null && !_prod!.hit(o)) continue;
      if (!_passF(o)) continue;
      if (!_passTxt(o)) continue;
      final m = meters(c, o.pos);
      if (m <= _radius) out.add((o, m));
    }
    out.sort((a, b) => a.$2.compareTo(b.$2));
    return out;
  }

  /// Bộ lọc (luôn hiện, xếp lưới cân đối) — dùng đúng ô lọc của các báo cáo khác.
  /// L1 lọc trong bán kính; các ô còn lại lọc toàn team (không theo bán kính).
  Widget _filters({bool narrow = false}) {
    final d = _data!;
    final nvs = <String>{for (final o in d.outlets) if (o.nv.isNotEmpty) o.nv}.toList()..sort();
    final vips = <String>{for (final o in d.outlets) if (o.vip.isNotEmpty) o.vip}.toList()..sort();
    final l1s = <String>{for (final o in d.outlets) if (o.l1.isNotEmpty) o.l1}.toList()..sort();
    // như ô Thứ VT (MCP) của App.py: 2…7 + tuyến 2 lần/tuần 25 / 36 / 47; thêm giá trị lạ nếu data có
    const base = ['2', '3', '4', '5', '6', '7', '25', '36', '47'];
    final thus = [...base, ...({for (final o in d.outlets) if (o.thu.isNotEmpty && !base.contains(o.thu)) o.thu}.toList()..sort())];
    final hasMtd = d.outlets.any((o) => o.mtd != null);
    final n = _fCount + (_l1.isNotEmpty ? 1 : 0);
    String short(String v) => v.replaceFirst(RegExp(r'^Kênh\s+', caseSensitive: false), '');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Icon(Icons.filter_list, size: 18, color: n > 0 ? const Color(0xFFC53030) : mutedText(context)),
        const SizedBox(width: 6),
        Text('Bộ lọc${n > 0 ? ' ($n đang bật)' : ''}',
            style: TextStyle(fontWeight: FontWeight.w800, color: n > 0 ? const Color(0xFFC53030) : null)),
        const Spacer(),
        if (n > 0)
          TextButton.icon(
            onPressed: () => setState(() {
              _fv.clear();
              _l1.clear();
              if (_center != null && _mapReady) _map.move(_center!, _zoomFor(_radius));
            }),
            icon: const Icon(Icons.clear, size: 16),
            label: const Text('Bỏ lọc'),
          ),
      ]),
      const SizedBox(height: 4),
      FilterScope(
        values: {..._fv, 'l1': _l1.toList()},
        onChanged: (k, v) => setState(() {
          if (k == 'l1') {
            _l1
              ..clear()
              ..addAll([for (final x in (v as List?) ?? const []) '$x']);
          } else {
            _fv[k] = v;
          }
          if (_global) _fitResults();
        }),
        child: LayoutBuilder(builder: (ctx, c) {
          // lưới đều: máy tính 4 / 3 ô mỗi hàng, điện thoại 2 ô mỗi hàng
          final per = c.maxWidth >= 1100 ? 4 : (c.maxWidth >= 700 ? 3 : 2);
          final w = (c.maxWidth - 8 * (per - 1)) / per;
          final ws = <Map<String, dynamic>>[
            {'key': 'nv', 'kind': 'multiselect', 'label': 'Tên NVBH', 'options': nvs, 'placeholder': 'Tất cả NVBH'},
            {'key': 'thu', 'kind': 'multiselect', 'label': 'Thứ VT', 'options': thus, 'placeholder': 'Tất cả các thứ'},
            {
              'key': 'code', 'kind': 'text_input', 'label': 'Mã KH',
              'placeholder': narrow ? 'Mã KH, cách nhau dấu phẩy' : 'Nhập mã KH rồi Enter (nhiều mã cách nhau bởi dấu phẩy)',
            },
            {
              'key': 'name', 'kind': 'text_input', 'label': 'Tên KH',
              'placeholder': narrow ? 'Tên KH, cách nhau dấu phẩy' : 'Nhập tên KH rồi Enter (nhiều tên cách nhau bởi dấu phẩy)',
            },
            {'key': 'vip', 'kind': 'multiselect', 'label': 'VIP MCH', 'options': vips, 'placeholder': 'Tất cả'},
            {
              'key': 'l1', 'kind': 'multiselect', 'label': 'L1', 'options': l1s,
              'labels': [for (final v in l1s) short(v)], 'placeholder': 'Tất cả',
            },
          ];
          Widget chip(String k, String lab) => FilterChip(
                visualDensity: VisualDensity.compact,
                label: Text(lab, style: const TextStyle(fontSize: 12.5)),
                selected: _fv[k] == true,
                onSelected: (on) => setState(() {
                  _fv[k] = on;
                  if (_global) _fitResults();
                }),
              );
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 8, runSpacing: 6, children: [
              for (final wd in ws) SizedBox(width: w, child: StreamlitWidget(w: wd)),
            ]),
            if (hasMtd) ...[
              const SizedBox(height: 6),
              Wrap(spacing: 8, runSpacing: 4, children: [
                chip('mtd0', 'Doanh số MTD = 0'),
                chip('rr0', 'Doanh số RR 3M = 0${d.rrLabel.isNotEmpty ? ' (TB ${d.rrLabel})' : ''}'),
              ]),
            ],
          ]);
        }),
      ),
    ]);
  }

  /// Ô tìm trong trang 📍: hiểu SP (Nhãn / SKU / ngành / tên gọi khác như ô 🔍), có / chưa nhập, L1, bán kính,
  /// Mã KH làm tâm, tên NV; còn lại → lọc theo chữ (tên / mã CH, NV, địa chỉ).
  void _applyQuery(String v) {
    final d = _data;
    if (d == null || !mounted) return;
    final t = v.trim();
    if (t.isEmpty) {
      setState(() {
        _prod = null;
        _txt = null;
        _nvTok = const [];
        _qHint = null;
      });
      return;
    }
    final qa = d.qa;
    final q = qa == null ? null : parseNearbyQuery(t, qa, force: true);
    NbProdFilter? pf;
    String? txt;
    var nvTok = const <String>[];
    final hint = <String>[];
    var used = false;
    if (q != null) {
      // không nhắc SP mà chữ trùng tên NV (vd "Thủy") → lọc NV, không dò tên SKU ("chai thủy tinh")
      bool nvHas(List<String> ws) => ws.isNotEmpty && d.outlets.any((o) {
            final nv = ' ${qaNorm(o.nv)} ';
            return ws.every((w) => nv.contains(' $w '));
          });
      final sk = q.prod == null && nvHas(q.extra) ? null : nbSkus(q, d);
      if (sk != null && sk.$1.isNotEmpty) {
        pf = NbProdFilter(sk.$1, q.missing, sk.$2);
        hint.add('CH ${q.missing ? 'CHƯA nhập' : 'có nhập'} ${sk.$2}'
            '${sk.$3.length <= 6 ? ' (SKU: ${sk.$3.join('; ')})' : ' (${sk.$3.length} SKU)'}');
        used = true;
      }
      // chữ còn lại trùng tên NV → lọc NV
      final skuTok = <String>{
        if (sk != null) for (final i in sk.$1) ...qaNorm(d.skuName[i]).split(' '),
      };
      final left = [for (final w in q.extra) if (!skuTok.contains(w)) w];
      if (left.isNotEmpty) {
        if (nvHas(left)) {
          nvTok = left;
          hint.add('NV có tên "${left.join(' ')}"');
          used = true;
        }
      }
      if (q.radiusSaid) {
        _radius = q.radius <= 300 ? 300 : (q.radius <= 500 ? 500 : 1000);
        hint.add('trong ${fmtDist(_radius)}');
        used = true;
      }
      if (q.l1.isNotEmpty) {
        _l1
          ..clear()
          ..addAll({
            for (final o in d.outlets)
              if (o.l1.isNotEmpty && q.l1.any((x) => o.l1.toLowerCase().contains('$x premise'))) o.l1,
          });
        hint.add('L1 ${q.l1.map((x) => x == 'off' ? 'Off Premise' : 'On Premise').join(', ')}');
        used = true;
      }
      for (final n in q.nums) {
        final o = d.outlets.where((x) => x.code == n).firstOrNull;
        if (o != null) {
          _setCenter(o.pos, '${o.name} (${o.code})');
          hint.add('tâm = CH ${o.name} (${o.code})');
          used = true;
          break;
        }
      }
    }
    if (!used) {
      txt = fold(t);
      hint.add('CH có chữ "$t" (tên / mã CH, NV, địa chỉ)');
    }
    setState(() {
      _prod = pf;
      _txt = txt;
      _nvTok = nvTok;
      _qHint = hint.join(' · ');
      if (_center != null && _mapReady) _map.move(_center!, _zoomFor(_radius));
    });
  }

  @override
  void dispose() {
    _qDeb?.cancel();
    _qCtl.dispose();
    super.dispose();
  }

  Future<void> _pickOutlet() async {
    final d = _data;
    if (d == null) return;
    final o = await showDialog<NbOutlet>(context: context, builder: (_) => _OutletPicker(outlets: d.outlets));
    if (o != null && mounted) setState(() => _setCenter(o.pos, '${o.name} (${o.code})'));
  }

  void _openDetail(NbOutlet o, List<(NbOutlet, double)> near) {
    final d = _data!;
    final c = _center ?? o.pos;
    // lọc toàn team: so CH A với các CH trong bán kính quanh chính A (cùng L1 đang lọc)
    final src = _global
        ? [
            for (final x in d.outlets)
              if (x.code != o.code && (_l1.isEmpty || _l1.contains(x.l1)) && meters(o.pos, x.pos) <= _radius) (x, 0.0),
          ]
        : near;
    final others = [
      for (final n in src)
        if (n.$1.code != o.code) (n.$1, meters(o.pos, n.$1.pos)),
    ]..sort((a, b) => a.$2.compareTo(b.$2));
    Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => NearbyDetailPage(
        data: d,
        outlet: o,
        fromCenter: meters(c, o.pos),
        neighbors: others,
        radius: _radius,
        centerLabel: _global ? 'CH này' : _centerLabel,
        l1: _l1.isEmpty ? '' : _l1.map((v) => v.replaceFirst(RegExp(r'^Kênh\s+', caseSensitive: false), '')).join(', '),
      ),
    ));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: _back != null
            ? IconButton(
                tooltip: 'Quay lại Tìm kiếm',
                icon: const Icon(Icons.arrow_back),
                onPressed: _back,
              )
            : widget.leading,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('📍 CH GẦN ĐÂY', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18)),
            if (_data != null)
              Text('SP đã nhập: ${_data!.period}', style: const TextStyle(fontSize: 12, color: Colors.white70)),
          ],
        ),
        actions: [
          const SearchButton(),
          const ThemeModeButton(),
          const ScaleButton(),
          IconButton(
            tooltip: 'Tải lại dữ liệu',
            onPressed: _loading ? null : () => _load(refresh: true),
            icon: const Icon(Icons.refresh),
          ),
        ],
        bottom: _loading || _locating
            ? const PreferredSize(
                preferredSize: Size.fromHeight(3),
                child: LinearProgressIndicator(minHeight: 3, color: Brand.accent),
              )
            : null,
      ),
      body: _body(),
    );
  }

  Widget _body() {
    if (_data == null) {
      if (_loading) {
        return const Center(child: Text('Đang tính dữ liệu CH + SP 3 tháng…'));
      }
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text(_error ?? 'Chưa có dữ liệu', textAlign: TextAlign.center),
            const SizedBox(height: 12),
            FilledButton(onPressed: () => _load(refresh: true), child: const Text('Thử lại')),
          ]),
        ),
      );
    }
    final all = _inRadius;
    final near = [
      for (final r in all)
        if (_l1.isEmpty || _l1.contains(r.$1.l1)) r,
    ];
    return LayoutBuilder(builder: (context, box) {
      final wide = box.maxWidth >= 900;
      final map = _mapView(near);
      final list = _listView(near);
      final controls = _controls(near.length, all, narrow: box.maxWidth < 600);
      if (wide) {
        return Column(children: [
          controls,
          Expanded(
            child: Row(children: [
              Expanded(flex: 6, child: map),
              const VerticalDivider(width: 1),
              Expanded(flex: 5, child: list),
            ]),
          ),
        ]);
      }
      // điện thoại / cửa sổ hẹp: cả trang cuộn (ô tìm + bộ lọc → bản đồ → danh sách CH), user chốt 28/12/2026
      final msg = _emptyMsg(near);
      final rows = msg == null ? _rows(near) : const <(NbOutlet, double)>[];
      return CustomScrollView(slivers: [
        SliverToBoxAdapter(child: controls),
        SliverToBoxAdapter(
          child: SizedBox(height: (box.maxHeight * 0.48).clamp(240.0, 440.0), child: map),
        ),
        const SliverToBoxAdapter(child: Divider(height: 1)),
        if (msg != null && msg.isNotEmpty)
          SliverToBoxAdapter(child: Padding(padding: const EdgeInsets.all(24), child: Center(child: Text(msg)))),
        SliverList.separated(
          itemCount: rows.length,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (context, i) => _tile(rows[i].$1, rows[i].$2, near),
        ),
        const SliverToBoxAdapter(child: SizedBox(height: 32)),
      ]);
    });
  }

  Widget _controls(int n, List<(NbOutlet, double)> all, {bool narrow = false}) {
    final dense = narrow ? VisualDensity.compact : VisualDensity.standard;
    return Material(
      color: panelBg(context),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(10, 8, 10, 6),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(
            controller: _qCtl,
            onChanged: (v) {
              _qDeb?.cancel();
              _qDeb = Timer(const Duration(milliseconds: 250), () => _applyQuery(v));
            },
            textInputAction: TextInputAction.search,
            decoration: InputDecoration(
              isDense: true,
              prefixIcon: const Icon(Icons.search),
              hintText: narrow
                  ? 'Tìm / hỏi: "có bán Cà phê Chất", "chưa nhập Kokomi"…'
                  : 'Tìm / hỏi CH quanh đây: "có bán Cà phê Chất", "chưa nhập Kokomi", "Off Premise", "của Thủy", tên / mã CH…',
              filled: true,
              fillColor: isDark(context) ? Brand.darkTileBg : Colors.white,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
              suffixIcon: _qCtl.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: 'Xoá',
                      icon: const Icon(Icons.clear),
                      onPressed: () {
                        _qCtl.clear();
                        _applyQuery('');
                      },
                    ),
            ),
          ),
          if (_qHint != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 4, 4, 0),
              child: Text('📍 Hiểu là: $_qHint',
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: isDark(context) ? Brand.darkText : Brand.navy)),
            ),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            FilledButton.icon(
              style: FilledButton.styleFrom(visualDensity: dense, padding: narrow ? const EdgeInsets.symmetric(horizontal: 12) : null),
              onPressed: _locating ? null : () => _locate(),
              icon: const Icon(Icons.my_location, size: 18),
              label: const Text('Vị trí của tôi'),
            ),
            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(visualDensity: dense, padding: narrow ? const EdgeInsets.symmetric(horizontal: 12) : null),
              onPressed: _pickOutlet,
              icon: const Icon(Icons.storefront, size: 18),
              label: Text(narrow ? 'Chọn CH' : 'Chọn CH làm tâm'),
            ),
            SegmentedButton<double>(
              style: SegmentedButton.styleFrom(visualDensity: dense),
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 300, label: Text('300m')),
                ButtonSegment(value: 500, label: Text('500m')),
                ButtonSegment(value: 1000, label: Text('1km')),
              ],
              selected: {_radius},
              onSelectionChanged: (s) => setState(() {
                _radius = s.first;
                if (_center != null && _mapReady) _map.move(_center!, _zoomFor(_radius));
              }),
            ),
          ]),
          const SizedBox(height: 4),
          _filters(narrow: narrow),
          if (_prod != null) ...[
            const SizedBox(height: 6),
            Align(
              alignment: Alignment.centerLeft,
              child: InputChip(
                avatar: Icon(Icons.filter_alt, size: 18, color: _prod!.missing ? const Color(0xFFC53030) : Brand.blue),
                label: Text('${_prod!.missing ? 'CHƯA nhập' : 'Có nhập'} ${_prod!.label}'),
                onDeleted: () => setState(() {
                  _prod = null;
                  _qHint = null;
                }),
                deleteButtonTooltipMessage: 'Bỏ lọc SP',
              ),
            ),
          ],
          const SizedBox(height: 6),
          Text(
            _global
                ? '🔎 Lọc toàn team (không theo bán kính): $n CH'
                    '${_l1.isEmpty ? '' : ' (L1: ${_l1.map((v) => v.replaceFirst(RegExp(r'^Kênh\s+', caseSensitive: false), '')).join(', ')})'}'
                    '${_center != null ? ' · khoảng cách tính từ: $_centerLabel' : ''}'
                : _center == null
                ? 'Bấm “Vị trí của tôi” hoặc chọn 1 CH làm tâm để tìm CH xung quanh.'
                : 'Tâm: $_centerLabel'
                      '${_centerLabel == 'Vị trí của bạn' && _meAcc != null ? ' (sai số ~${_meAcc!.round()}m)' : ''}'
                      ' · $n CH trong ${fmtDist(_radius)}'
                      '${_l1.isEmpty ? '' : ' (L1: ${_l1.map((v) => v.replaceFirst(RegExp(r'^Kênh\s+', caseSensitive: false), '')).join(', ')})'}',
            style: TextStyle(fontSize: 12.5, color: mutedText(context), fontWeight: FontWeight.w600),
          ),
        ]),
      ),
    );
  }

  Widget _mapView(List<(NbOutlet, double)> near) {
    final c = _center ?? const LatLng(10.8635, 106.7981);
    final focus = _focus;
    return FlutterMap(
      mapController: _map,
      options: MapOptions(
        initialCenter: c,
        initialZoom: _center == null ? 13 : _zoomFor(_radius),
        onMapReady: () => _mapReady = true,
        onLongPress: (_, p) => setState(() => _setCenter(p, 'Điểm chọn trên bản đồ')),
        interactionOptions: const InteractionOptions(flags: InteractiveFlag.all & ~InteractiveFlag.rotate),
      ),
      children: [
        TileLayer(
          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
          userAgentPackageName: 'com.tantan.kpi_native',
          maxZoom: 19,
        ),
        if (_center != null && !_global)
          CircleLayer(circles: [
            CircleMarker(
              point: _center!,
              radius: _radius,
              useRadiusInMeter: true,
              color: Brand.blue.withValues(alpha: 0.10),
              borderColor: Brand.blue,
              borderStrokeWidth: 1.5,
            ),
          ]),
        MarkerLayer(markers: [
          for (final (o, _) in near)
            Marker(
              point: o.pos,
              width: o.code == focus ? 40 : 30,
              height: o.code == focus ? 40 : 30,
              alignment: Alignment.topCenter,
              child: GestureDetector(
                onTap: () => setState(() => _focus = o.code),
                child: Tooltip(
                  message: '${o.name} (${o.code})',
                  child: Icon(
                    Icons.location_on,
                    size: o.code == focus ? 40 : 30,
                    color: o.code == focus
                        ? const Color(0xFFE53E3E)
                        : (o.total > 0 ? Brand.blue : const Color(0xFF718096)),
                  ),
                ),
              ),
            ),
          if (_me != null)
            Marker(
              point: _me!,
              width: 22,
              height: 22,
              child: Container(
                decoration: BoxDecoration(
                  color: const Color(0xFF38A169),
                  shape: BoxShape.circle,
                  border: Border.all(color: Colors.white, width: 3),
                  boxShadow: const [BoxShadow(blurRadius: 4, color: Colors.black26)],
                ),
              ),
            ),
        ]),
        const SimpleAttributionWidget(source: Text('OpenStreetMap')),
      ],
    );
  }

  /// null = có CH để liệt kê; khác null = dòng thông báo thay cho danh sách.
  String? _emptyMsg(List<(NbOutlet, double)> near) {
    if (_center == null && !_global) return '';
    if (near.isEmpty) {
      return _global ? 'Không có CH nào khớp bộ lọc' : 'Không có CH nào trong ${fmtDist(_radius)} — thử 500m / 1km';
    }
    return null;
  }

  /// CH đang chọn trên bản đồ lên đầu danh sách.
  List<(NbOutlet, double)> _rows(List<(NbOutlet, double)> near) {
    final rows = [...near];
    final fi = rows.indexWhere((r) => r.$1.code == _focus);
    if (fi > 0) rows.insert(0, rows.removeAt(fi));
    return rows;
  }

  Widget _tile(NbOutlet o, double m, List<(NbOutlet, double)> near) {
    final sel = o.code == _focus;
    return ListTile(
      dense: true,
      selected: sel,
      selectedTileColor: Brand.accent.withValues(alpha: 0.15),
      contentPadding: const EdgeInsets.symmetric(horizontal: 10),
      leading: CircleAvatar(
        radius: 20,
        backgroundColor: sel ? const Color(0xFFE53E3E) : Brand.blue,
        child: Text(m < 0 ? '—' : fmtDist(m),
            style: const TextStyle(fontSize: 10.5, color: Colors.white, fontWeight: FontWeight.w700)),
      ),
      title: Text('${o.name} (${o.code})', style: const TextStyle(fontWeight: FontWeight.w700)),
      subtitle: Text(
        '${o.nv}${o.thu.isNotEmpty ? ' · Thứ ${o.thu}' : ''}${o.vip.isNotEmpty ? ' · ${o.vip}' : ''}'
        '${o.l1.isNotEmpty ? ' · ${o.l1Short}' : ''}\n'
        '${_prod != null && !_prod!.missing ? 'DS ${_prod!.label} 3T: ${fmtMoney(_prod!.ds(o))}' : 'DS 3 tháng: ${fmtMoney(o.total)} · ${o.sku.length} SKU'}'
        '${o.mtd != null ? ' · MTD ${fmtMoney(o.mtd!)} · RR3M ${fmtMoney(o.rr3 ?? 0)}' : ''}'
        '${o.addr.isNotEmpty ? ' · ${o.addr}' : ''}',
        maxLines: 3,
        overflow: TextOverflow.ellipsis,
      ),
      isThreeLine: true,
      trailing: IconButton(
        tooltip: 'Chỉ đường (Google Maps)',
        icon: const Icon(Icons.directions, color: Brand.blue),
        onPressed: () => openDirections(context, o.pos),
      ),
      onTap: () {
        setState(() => _focus = o.code);
        _openDetail(o, near);
      },
    );
  }

  Widget _listView(List<(NbOutlet, double)> near) {
    final msg = _emptyMsg(near);
    if (msg != null) return msg.isEmpty ? const SizedBox.shrink() : Center(child: Text(msg));
    final rows = _rows(near);
    return ListView.separated(
      padding: const EdgeInsets.only(bottom: 24),
      itemCount: rows.length,
      separatorBuilder: (_, _) => const Divider(height: 1),
      itemBuilder: (context, i) => _tile(rows[i].$1, rows[i].$2, near),
    );
  }
}

/// Chọn 1 CH (gõ mã / tên / NV) làm tâm tìm kiếm.
class _OutletPicker extends StatefulWidget {
  final List<NbOutlet> outlets;
  const _OutletPicker({required this.outlets});
  @override
  State<_OutletPicker> createState() => _OutletPickerState();
}

class _OutletPickerState extends State<_OutletPicker> {
  String _q = '';

  static String _norm(String s) {
    const a = 'àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ';
    const b = 'aaaaaaaaaaaaaaaaaeeeeeeeeeeeiiiiiooooooooooooooooouuuuuuuuuuuyyyyyd';
    final low = s.toLowerCase();
    final sb = StringBuffer();
    for (final ch in low.split('')) {
      final i = a.indexOf(ch);
      sb.write(i >= 0 ? b[i] : ch);
    }
    return sb.toString();
  }

  @override
  Widget build(BuildContext context) {
    final q = _norm(_q.trim());
    final hits = q.isEmpty
        ? widget.outlets.take(60).toList()
        : widget.outlets
              .where((o) => _norm('${o.code} ${o.name} ${o.nv} ${o.addr}').contains(q))
              .take(60)
              .toList();
    return AlertDialog(
      title: const Text('Chọn CH làm tâm'),
      content: SizedBox(
        width: 480,
        height: 460,
        child: Column(children: [
          TextField(
            autofocus: true,
            decoration: const InputDecoration(
              prefixIcon: Icon(Icons.search),
              hintText: 'Mã KH, tên CH, tên NV, địa chỉ…',
            ),
            onChanged: (v) => setState(() => _q = v),
          ),
          const SizedBox(height: 8),
          Expanded(
            child: ListView.builder(
              itemCount: hits.length,
              itemBuilder: (_, i) {
                final o = hits[i];
                return ListTile(
                  dense: true,
                  title: Text('${o.name} (${o.code})'),
                  subtitle: Text('${o.nv} · ${o.addr}', maxLines: 1, overflow: TextOverflow.ellipsis),
                  onTap: () => Navigator.pop(context, o),
                );
              },
            ),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Đóng'))],
    );
  }
}

/// Chi tiết CH A: gợi ý SP so với các CH lân cận.
class NearbyDetailPage extends StatefulWidget {
  final NbData data;
  final NbOutlet outlet;
  final double fromCenter;
  final List<(NbOutlet, double)> neighbors; // (CH, khoảng cách tới A)
  final double radius;
  final String centerLabel;
  final String l1; // L1 đang lọc ('' = tất cả)
  const NearbyDetailPage({
    super.key,
    required this.data,
    required this.outlet,
    required this.fromCenter,
    required this.neighbors,
    required this.radius,
    required this.centerLabel,
    this.l1 = '',
  });

  @override
  State<NearbyDetailPage> createState() => _NearbyDetailPageState();
}

class _Gap {
  final int item;
  final List<(NbOutlet, double, double)> who; // (CH, khoảng cách, DS)
  final double ds; // DS của A (thế mạnh) / tổng DS CH lân cận (cơ hội)
  _Gap(this.item, this.who, this.ds);
}

class _NearbyDetailPageState extends State<NearbyDetailPage> {
  bool _brand = true;

  @override
  Widget build(BuildContext context) {
    final d = widget.data, a = widget.outlet;
    final n = widget.neighbors.length;
    final mine = d.items(a, _brand);
    final nItems = [for (final (o, m) in widget.neighbors) (o, m, d.items(o, _brand))];
    final buyers = n == 0 ? 0 : nItems.where((x) => x.$1.total > 0).length;

    // Cơ hội: CH lân cận có nhập, A chưa
    final opp = <int, List<(NbOutlet, double, double)>>{};
    for (final (o, m, it) in nItems) {
      it.forEach((k, v) {
        if (!mine.containsKey(k)) (opp[k] ??= []).add((o, m, v));
      });
    }
    final oppRows = [
      for (final e in opp.entries) _Gap(e.key, e.value..sort((x, y) => x.$2.compareTo(y.$2)), e.value.fold(0.0, (s, x) => s + x.$3)),
    ]..sort((x, y) => y.who.length != x.who.length ? y.who.length.compareTo(x.who.length) : y.ds.compareTo(x.ds));

    // Thế mạnh: A có nhập, CH lân cận (đang có mua hàng) chưa
    final strRows = <_Gap>[];
    mine.forEach((k, v) {
      final miss = [
        for (final (o, m, it) in nItems)
          if (!it.containsKey(k)) (o, m, 0.0),
      ];
      if (miss.isNotEmpty) strRows.add(_Gap(k, miss, v));
    });
    strRows.sort((x, y) => y.who.length != x.who.length ? y.who.length.compareTo(x.who.length) : y.ds.compareTo(x.ds));

    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(a.name, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17)),
          Text('Mã ${a.code} · ${a.nv}', style: const TextStyle(fontSize: 12, color: Colors.white70)),
        ]),
        actions: [
          IconButton(
            tooltip: 'Chỉ đường (Google Maps)',
            icon: const Icon(Icons.directions),
            onPressed: () => openDirections(context, a.pos),
          ),
          const ScaleButton(),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 30),
        children: [
          _info(context, a, n, buyers, mine.length),
          const SizedBox(height: 10),
          Center(
            child: SegmentedButton<bool>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: true, label: Text('Theo Nhãn')),
                ButtonSegment(value: false, label: Text('Theo SKU')),
              ],
              selected: {_brand},
              onSelectionChanged: (s) => setState(() => _brand = s.first),
            ),
          ),
          const SizedBox(height: 12),
          _section(
            context,
            '🎯 CƠ HỘI — CH xung quanh có nhập, CH này CHƯA nhập',
            'Xếp theo số CH lân cận đang nhập (nhiều → ít). Bấm 1 dòng để xem CH nào đang nhập.',
            const Color(0xFFC53030),
            oppRows,
            n,
            (g) => '${g.who.length}/$n CH (${(g.who.length * 100 / math.max(n, 1)).round()}%) · '
                'DS TB ${fmtMoney(g.ds / g.who.length)}/CH',
            (o, m, v) => '${fmtDist(m)} · DS ${fmtMoney(v)}',
          ),
          const SizedBox(height: 16),
          _section(
            context,
            '💪 THẾ MẠNH — CH này có nhập, CH xung quanh CHƯA nhập',
            'Xếp theo số CH lân cận chưa nhập (nhiều → ít) = danh sách CH nên chào thêm. Bấm 1 dòng để xem CH.',
            const Color(0xFF2F855A),
            strRows,
            n,
            (g) => 'CH này: ${fmtMoney(g.ds)} · ${g.who.length}/$n CH chưa nhập',
            (o, m, v) => '${fmtDist(m)} · ${o.nv}',
          ),
        ],
      ),
    );
  }

  Widget _info(BuildContext context, NbOutlet a, int n, int buyers, int items) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (a.addr.isNotEmpty) Text('📍 ${a.addr}', style: const TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text(
            '${a.thu.isNotEmpty ? 'Thứ ${a.thu} · ' : ''}${a.vip.isNotEmpty ? '${a.vip} · ' : ''}'
            '${a.l1.isNotEmpty ? '${a.l1Short} · ' : ''}'
            'Cách tâm ${fmtDist(widget.fromCenter)} (${widget.centerLabel})',
            style: TextStyle(color: mutedText(context)),
          ),
          const SizedBox(height: 6),
          Text(
            'DS 3 tháng (${widget.data.period}): ${fmtMoney(a.total)} · $items ${_brand ? 'nhãn' : 'SKU'}',
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          Text(
            'So với $n CH lân cận${widget.l1.isNotEmpty ? ' L1 ${widget.l1}' : ''} trong ${fmtDist(widget.radius)} quanh tâm ($buyers CH có nhập hàng 3 tháng)',
            style: TextStyle(color: mutedText(context)),
          ),
        ]),
      ),
    );
  }

  Widget _section(
    BuildContext context,
    String title,
    String hint,
    Color color,
    List<_Gap> rows,
    int n,
    String Function(_Gap) sub,
    String Function(NbOutlet, double, double) whoLine,
  ) {
    final d = widget.data;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(6)),
        child: Text('$title (${rows.length})',
            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800)),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(4, 4, 4, 4),
        child: Text(hint, style: TextStyle(fontSize: 11.5, color: mutedText(context), fontStyle: FontStyle.italic)),
      ),
      if (n == 0)
        const Padding(padding: EdgeInsets.all(8), child: Text('Không có CH lân cận để so sánh'))
      else if (rows.isEmpty)
        const Padding(padding: EdgeInsets.all(8), child: Text('Không có mặt hàng nào'))
      else
        for (final g in rows)
          Card(
            margin: const EdgeInsets.only(bottom: 6),
            child: Theme(
              data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
              child: ExpansionTile(
                dense: true,
                tilePadding: const EdgeInsets.symmetric(horizontal: 10),
                title: Text(d.itemName(g.item, _brand), style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text(
                  '${d.itemBrand(g.item, _brand) != null ? '${d.itemBrand(g.item, _brand)} · ' : ''}${sub(g)}',
                  style: TextStyle(fontSize: 12, color: color, fontWeight: FontWeight.w600),
                ),
                children: [
                  for (final (o, m, v) in g.who)
                    ListTile(
                      dense: true,
                      visualDensity: VisualDensity.compact,
                      title: Text('${o.name} (${o.code})'),
                      subtitle: Text(whoLine(o, m, v)),
                      trailing: IconButton(
                        icon: const Icon(Icons.directions, size: 20, color: Brand.blue),
                        tooltip: 'Chỉ đường',
                        onPressed: () => openDirections(context, o.pos),
                      ),
                    ),
                ],
              ),
            ),
          ),
    ]);
  }
}
