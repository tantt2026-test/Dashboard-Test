import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../logic/turnover_logic.dart';
import 'filter_cache.dart' show ghRepo, ghToken;
import 'app_dirs.dart';
import 'local_engine.dart';

/// JSON do GitHub Action xuất ra branch `reports` của repo Dashboard-Test.
/// Build thử với server local:  --dart-define=DATA_BASE_URL=http://10.0.2.2:8000/
const dataBaseUrl = String.fromEnvironment(
  'DATA_BASE_URL',
  defaultValue: 'https://raw.githubusercontent.com/tantt2026-test/Dashboard-Test/reports/',
);

class MonthInfo {
  final String key, label;
  MonthInfo(this.key, this.label);
}

/// Sale Sup: bộ data của từng team (GitHub xuất vào thư mục con của branch reports).
class SaleSup {
  final String id, name, prefix;
  const SaleSup(this.id, this.name, this.prefix);
}

const saleSups = [
  SaleSup('tan', 'Trương Thanh Tân', ''),
  SaleSup('vy', 'Nguyễn Thị Tường Vy', 't/vy/'),
  SaleSup('all', 'Cả 2 Sup', 't/all/'),
];

SaleSup saleSupOf(String id) =>
    saleSups.firstWhere((s) => s.id == id, orElse: () => saleSups.first);

class Manifest {
  final DateTime? generatedAt;
  final String? sourceCommit;
  final List<MonthInfo> months;
  final List<MonthInfo> kpiMonths; // tháng có báo cáo tab KPI (giai đoạn 2)
  final String team; // Sale Sup của bộ data
  final String?
  dataSc; // commit data repo Vyntt (team vy / all) — gửi kèm khi nhờ tính
  Manifest(
    this.generatedAt,
    this.sourceCommit,
    this.months,
    this.kpiMonths, [
    this.team = 'tan',
    this.dataSc,
  ]);

  factory Manifest.fromJson(Map<String, dynamic> j) => Manifest(
    DateTime.tryParse((j['generated_at'] ?? '') as String),
    j['source_commit'] as String?,
    [
      for (final m in j['months'] as List)
        MonthInfo(
          (m as Map<String, dynamic>)['key'] as String,
          m['label'] as String,
        ),
    ],
    [
      for (final m in (j['kpi_months'] ?? const []) as List)
        MonthInfo(
          (m as Map<String, dynamic>)['key'] as String,
          m['label'] as String,
        ),
    ],
    (j['team'] as String?) ?? 'tan',
    j['data_sc'] as String?,
  );
}

class Loaded<T> {
  final T value;
  final bool fromCache; // true = mất mạng, đang xem bản lưu trên máy
  Loaded(this.value, this.fromCache);
}

class ReportRepository {
  final http.Client _client = http.Client();
  final Map<String, TurnoverMonth> _turnover = {};

  /// Thư mục lưu bản offline — không dùng plugin (path_provider/shared_preferences
  /// cần biên dịch NDK). Android: thư mục cache của app → dùng thư mục cha;
  /// macOS (sandbox): HOME là thư mục container của app.
  Future<File> _cacheFile(String rel) async {
    final base = Platform.isAndroid ? '${appDataDir()}/reports' : appDataDir();
    final f = File('$base/$rel');
    await f.parent.create(recursive: true);
    return f;
  }

  /// Tải từ GitHub; lỗi mạng → dùng bản đã lưu lần trước.
  Future<Loaded<String>> _getPublic(String rel) => _get(rel);

  /// Mã commit hiện tại của branch `reports`: tải file theo đúng mã này (raw theo commit không bị
  /// CDN giữ bản cũ) → manifest, index, báo cáo luôn cùng 1 lần xuất, không nhảy cũ ↔ mới.
  String? _ref;

  Future<void> _refreshRef() async {
    if (!dataBaseUrl.endsWith('/reports/')) return; // server thử nghiệm
    try {
      final res = await _client
          .get(
            Uri.parse(
              'https://api.github.com/repos/$ghRepo/git/ref/heads/reports',
            ),
            headers: {
              'Accept': 'application/vnd.github+json',
              if (ghToken.isNotEmpty) 'Authorization': 'Bearer $ghToken',
            },
          )
          .timeout(const Duration(seconds: 10));
      if (res.statusCode == 200)
        _ref =
            ((jsonDecode(res.body) as Map)['object'] as Map)['sha'] as String;
    } catch (_) {
      // mất mạng / hết lượt API → dùng mã cũ (hoặc tên branch)
    }
  }

  /// Sale Sup đang xem (ghi nhớ trên máy).
  static String team = 'tan';
  static String get _prefix => saleSupOf(team).prefix;

  Future<void> loadTeam() async {
    try {
      final f = await _cacheFile('sale_sup.txt');
      if (await f.exists())
        team = saleSupOf((await f.readAsString()).trim()).id;
    } catch (_) {}
  }

  Future<void> setTeam(String id) async {
    team = saleSupOf(id).id;
    clearMemory();
    _liveDocs.clear();
    try {
      await (await _cacheFile('sale_sup.txt')).writeAsString(team);
    } catch (_) {}
  }

  /// Thông tin bản lưu trên máy: {ref: mã commit branch reports lúc tải, etag: mã nội dung GitHub trả về}.
  Future<Map<String, dynamic>> _meta(File cache) async {
    try {
      final f = File('${cache.path}.meta');
      if (await f.exists()) return (jsonDecode(await f.readAsString()) as Map).cast<String, dynamic>();
    } catch (_) {}
    return {};
  }

  Future<void> _saveMeta(File cache, String? ref, String? etag) async {
    try {
      await File('${cache.path}.meta').writeAsString(jsonEncode({'ref': ref, 'etag': etag}));
    } catch (_) {}
  }

  /// Tải 1 file (11/12/2026 — APK tải chậm vì lần nào cũng tải lại nguyên file):
  ///  • bản trên máy cùng mã commit (file theo commit không bao giờ đổi) → đọc ngay, KHÔNG gọi mạng;
  ///  • khác commit → hỏi kèm If-None-Match (ETag = mã nội dung): file không đổi → GitHub trả 304, dùng bản máy;
  ///  • mất mạng → bản đã lưu lần trước.
  Future<Loaded<String>> _get(String rel0) async {
    final rel = '$_prefix$rel0';
    final cache = await _cacheFile(rel);
    final ref = _ref;
    final has = await cache.exists();
    final meta = has ? await _meta(cache) : const <String, dynamic>{};
    if (has && ref != null && meta['ref'] == ref) {
      return Loaded(await cache.readAsString(), false);
    }
    try {
      // ?v= tránh CDN giữ bản cũ khi chưa lấy được mã commit
      final url = ref != null
          ? '${dataBaseUrl.substring(0, dataBaseUrl.length - 'reports/'.length)}$ref/$rel'
          : '$dataBaseUrl$rel?v=${DateTime.now().millisecondsSinceEpoch ~/ 60000}';
      final etag = meta['etag'] as String?;
      final res = await _client
          .get(Uri.parse(url), headers: {
            if (has && etag != null && etag.isNotEmpty) 'If-None-Match': etag,
          })
          .timeout(const Duration(seconds: 30));
      if (res.statusCode == 304 && has) {
        await _saveMeta(cache, ref, etag);
        return Loaded(await cache.readAsString(), false);
      }
      if (res.statusCode != 200) {
        throw HttpException('HTTP ${res.statusCode}');
      }
      final body = utf8.decode(res.bodyBytes);
      await cache.writeAsString(body);
      await _saveMeta(cache, ref, res.headers['etag']);
      return Loaded(body, false);
    } catch (e) {
      if (await cache.exists()) {
        return Loaded(await cache.readAsString(), true);
      }
      rethrow;
    }
  }

  /// commit dữ liệu của bản JSON GitHub đã xuất (manifest gốc, chưa tính phần Mac tự tính)
  String? remoteSc;

  /// commit repo Vyntt của bản JSON GitHub đã xuất (manifest gốc, chưa tính phần Mac tự tính) —
  /// tách riêng khỏi Manifest.dataSc vì dataSc có thể đã bị ghi đè bằng bản Mac tự tính
  /// (xem bên dưới) → phải so với bản GỐC, không thì checkLiveVy tự so với chính nó rồi tắt sớm.
  String? remoteDsc;

  /// App Mac: GitHub có data mới nhưng chưa xuất xong → dùng bản máy tự tính (LocalEngine.live*).
  static LocalEngine get _live => LocalEngine.instance;
  static bool _isLive(String monthKey) =>
      team == 'tan' && _live.liveSc != null && _live.liveMonth == monthKey;

  /// Như [_isLive] nhưng cũng áp dụng cho team 'all' (Cả 2 Sup cần data mới nhất của CẢ Tân lẫn
  /// Vy, không chỉ Tân) — team 'vy' không cần vì không đụng data/ của Tân, chỉ cần App.py của Tân
  /// (đã có qua GitHub publish bình thường, không cấp bách bằng data bán hàng).
  /// 19/11/2026: áp dụng cả team 'vy' — App.py mới (thêm/sửa báo cáo) phải dùng ngay cho mọi team,
  /// không thì Vy tính bằng App.py cũ (thiếu báo cáo mới) tới khi GitHub xuất xong.
  static bool _isLiveTanData(String monthKey) =>
      _live.liveSc != null &&
      _live.liveMonth == monthKey &&
      (team != 'vy' || _live.liveApp);

  /// team khác Tân: repo Vyntt có bản mới hơn bản GitHub đã xuất (xem [LocalEngine.checkLiveVy]).
  static bool get _isLiveVy => team != 'tan' && _live.liveVyDsc != null;

  Future<Loaded<Manifest>> manifest() async {
    await _refreshRef();
    final r = await _get('manifest.json');
    final j = jsonDecode(r.value) as Map<String, dynamic>;
    // KPI_REMOTE_SC (chỉ để thử trên Mac): giả như GitHub mới xuất tới commit cũ → Mac tự tính
    remoteSc =
        Platform.environment['KPI_REMOTE_SC'] ?? j['source_commit'] as String?;
    if (_live.liveSc != null &&
        _live.liveSc != remoteSc &&
        (team != 'vy' || _live.liveApp)) {
      j['source_commit'] = _live.liveSc;
      if (_live.liveAt != null)
        j['generated_at'] = _live.liveAt!.toIso8601String();
    }
    remoteDsc = j['data_sc'] as String?;
    if (_isLiveVy && _live.liveVyDsc != j['data_sc']) {
      j['data_sc'] = _live.liveVyDsc;
    }
    return Loaded(Manifest.fromJson(j), r.fromCache);
  }

  Future<Loaded<TurnoverMonth>> turnover(
    String monthKey, {
    bool refresh = false,
  }) async {
    final liveTan = _isLiveTanData(monthKey);
    final liveVy = _isLiveVy;
    final key = liveTan
        ? '$monthKey@${_live.liveSc}${liveVy ? '+${_live.liveVyDsc}' : ''}'
        : liveVy
        ? '$monthKey@${_live.liveVyDsc}'
        : monthKey;
    if (!refresh && _turnover.containsKey(key)) {
      return Loaded(_turnover[key]!, false);
    }
    if (liveTan || liveVy) {
      final m = TurnoverMonth.fromJson(
        await _live.turnoverFor({
          'month_key': monthKey,
          'sc': liveTan ? _live.liveSc : remoteSc,
          'team': team,
          'dsc': liveVy ? _live.liveVyDsc : remoteDsc,
        }),
      );
      _turnover[key] = m;
      return Loaded(m, false);
    }
    final r = await _get('turnover/$monthKey.json');
    final m = TurnoverMonth.fromJson(
      jsonDecode(r.value) as Map<String, dynamic>,
    );
    _turnover[monthKey] = m;
    return Loaded(m, r.fromCache);
  }

  final _nearby = <String, Map<String, dynamic>>{};

  /// 📍 CH gần đây — luôn tính tại chỗ (Mac/APK có Python), cùng commit data như Turnover.
  Future<Map<String, dynamic>> nearby(String monthKey, {bool refresh = false}) async {
    if (!_live.available) {
      throw StateError('Máy này chưa có bộ tính tại chỗ (cần app Mac / APK bản đầy đủ)');
    }
    if (remoteSc == null) await manifest();
    final liveTan = _isLiveTanData(monthKey);
    final liveVy = _isLiveVy;
    final sc = liveTan ? _live.liveSc : remoteSc;
    if (sc == null) throw StateError('Chưa tải được thông tin dữ liệu — thử lại khi có mạng');
    final dsc = liveVy ? _live.liveVyDsc : remoteDsc;
    final key = '$monthKey|$team|$sc|$dsc';
    if (!refresh && _nearby.containsKey(key)) return _nearby[key]!;
    final j = await _live.nearbyFor({
      'month_key': monthKey,
      'sc': sc,
      'team': team,
      'dsc': dsc,
    });
    _nearby
      ..clear()
      ..[key] = j;
    return j;
  }

  void clearMemory() => _turnover.clear();
}

// ===================== Giai đoạn 2: báo cáo tab KPI =====================

class KpiReportInfo {
  final String code,
      name,
      group; // group: 'kpi' (tab Báo cáo KPI) | 'tab' (tab khác)
  KpiReportInfo(this.code, this.name, [this.group = 'kpi']);
}

/// `kpi/<Thang>/index.json`
class KpiIndex {
  final String monthKey, monthLabel, defaultDate;
  final int year, month;
  final List<String> dates; // có bản "Tất cả ĐDKD"
  final List<String> nvDates; // có bản lọc từng ĐDKD
  final List<String>
  tabDates; // các tab khác (MCP, Tracking...) chỉ có ngày mặc định
  final List<String> nv;
  final Set<String>
  staleDates; // còn số của lần sync trước (GitHub đang tính lại) → app tự tính
  final Map<String, String> nvSlugs;
  final List<KpiReportInfo> reports;

  KpiIndex.fromJson(Map<String, dynamic> j)
    : monthKey = j['month_key'] as String,
      monthLabel = j['month_label'] as String,
      defaultDate = j['default_date'] as String,
      year = j['year'] as int,
      month = j['month'] as int,
      dates = [for (final d in j['dates'] as List) d as String],
      nvDates = [
        for (final d in (j['nv_dates'] ?? const []) as List) d as String,
      ],
      tabDates = [
        for (final d in (j['tab_dates'] ?? const []) as List) d as String,
      ],
      nv = [for (final n in j['nv'] as List) n as String],
      staleDates = {
        for (final d in (j['stale_dates'] ?? const []) as List) d as String,
      },
      nvSlugs = {
        for (final e in (j['nv_slugs'] as Map).entries)
          e.key as String: e.value as String,
      },
      reports = [
        for (final r in j['reports'] as List)
          KpiReportInfo(
            (r as Map)['code'] as String,
            r['name'] as String,
            (r['group'] as String?) ?? 'kpi',
          ),
      ];
}

/// 1 báo cáo đã xuất: danh sách item (tiêu đề, bảng, thẻ, biểu đồ...).
class ReportDoc {
  final String code, name, date;
  final List<String> filter;
  final List<Map<String, dynamic>> items;
  final Map<String, Map<String, dynamic>>
  main; // ô lọc chung (Thứ VT, Mã KH, Tên KH) + cách áp
  /// true = Mac tự tính từ data mới (chưa có cách áp ô lọc đo sẵn → mọi ô lọc tính lại bằng App.py)
  bool local = false;
  ReportDoc.fromJson(Map<String, dynamic> j)
    : code = j['code'] as String,
      name = j['name'] as String,
      date = j['date'] as String,
      filter = [for (final f in j['filter'] as List) f as String],
      items = [for (final i in j['items'] as List) i as Map<String, dynamic>],
      main = {
        for (final e in ((j['main'] as Map?) ?? const {}).entries)
          e.key as String: (e.value as Map).cast<String, dynamic>(),
      };
}

final Map<String, ReportDoc> _liveDocs = {};
final Map<String, Future<ReportDoc>> _liveInflight = {};

extension KpiRepository on ReportRepository {
  Future<Loaded<KpiIndex>> kpiIndex(String monthKey) async {
    final r = await _getPublic('kpi/$monthKey/index.json');
    final j = jsonDecode(r.value) as Map<String, dynamic>;
    final p = ReportRepository._live.livePlan;
    if (ReportRepository._isLive(monthKey) && p != null) {
      j
        ..['default_date'] = p['default_date']
        ..['dates'] = p['dates']
        ..['nv_dates'] = [p['default_date']]
        ..['tab_dates'] = [p['default_date']]
        ..['nv'] = p['nv']
        ..['stale_dates'] = <String>[]
        ..['reports'] = p['reports'];
    } else if (ReportRepository._isLiveTanData(monthKey) && p != null) {
      // team khác Tân: ngày / NV giữ theo data của team, chỉ lấy danh sách báo cáo của App.py mới
      j['reports'] = p['reports'];
    }
    return Loaded(KpiIndex.fromJson(j), r.fromCache);
  }

  /// Bản App.py tính sẵn cho 1 giá trị ô lọc kiểu "tính lại".
  Future<List<Map<String, dynamic>>> kpiVariant(
    KpiIndex idx,
    String code,
    String file,
  ) async {
    final r = await _getPublic('kpi/${idx.monthKey}/$code/$file');
    return [
      for (final i in (jsonDecode(r.value) as Map)['items'] as List)
        i as Map<String, dynamic>,
    ];
  }

  Future<Loaded<ReportDoc>> kpiDoc(
    KpiIndex idx,
    String code,
    String date,
    String? nv,
  ) async {
    final liveTan = ReportRepository._isLiveTanData(idx.monthKey);
    final liveVy = ReportRepository._isLiveVy;
    if (liveTan || liveVy) {
      final live = ReportRepository._live;
      final team = ReportRepository.team;
      final sc = liveTan ? live.liveSc! : remoteSc;
      final dsc = liveVy ? live.liveVyDsc! : remoteDsc;
      final k = '$team|$sc|$dsc|$code|$date|${nv ?? ''}';
      final hit = _liveDocs[k];
      if (hit != null) return Loaded(hit, false);
      // đang tính (vd. app tính trước trong nền) → chờ chung, không tính 2 lần
      final running = _liveInflight[k];
      if (running != null) return Loaded(await running, false);
      final fut = _computeLive(idx, code, date, nv, sc, dsc, k);
      _liveInflight[k] = fut;
      try {
        return Loaded(await fut, false);
      } finally {
        _liveInflight.remove(k);
      }
    }
    final name = nv == null ? '$date.json' : '${date}__${idx.nvSlugs[nv]}.json';
    final r = await _getPublic('kpi/${idx.monthKey}/$code/$name');
    return Loaded(
      ReportDoc.fromJson(jsonDecode(r.value) as Map<String, dynamic>),
      r.fromCache,
    );
  }

  /// APK tự tính: có data mới (GitHub chưa xuất) → tính trước lần lượt mọi báo cáo ngày mặc định
  /// trong nền (đọc Excel lần đầu chậm trên điện thoại) → bấm vào là có ngay.
  /// [only]: chỉ tính báo cáo [first] (APK, user chốt 28/12/2026: tính trước cả loạt ~1 phút làm báo cáo đang
  /// mở phải xếp hàng chờ → giờ chỉ tính báo cáo đang xem, lượt này cũng nạp sẵn data; báo cáo khác mở tới đâu tính tới đó).
  Future<void> prewarmLive(KpiIndex idx, {String? first, bool only = false}) async {
    if (!(ReportRepository._isLiveTanData(idx.monthKey) || ReportRepository._isLiveVy)) return;
    final codes = only
        ? [first ?? (idx.reports.isEmpty ? null : idx.reports.first.code)].whereType<String>().toList()
        : [
            ?first,
            for (final r in idx.reports)
              if (r.code != first) r.code,
          ];
    for (final c in codes) {
      if (!(ReportRepository._isLiveTanData(idx.monthKey) || ReportRepository._isLiveVy)) return;
      try {
        await kpiDoc(idx, c, idx.defaultDate, null);
      } catch (_) {}
    }
  }

  Future<ReportDoc> _computeLive(
    KpiIndex idx,
    String code,
    String date,
    String? nv,
    String? sc,
    String? dsc,
    String k,
  ) async {
    {
      final live = ReportRepository._live;
      final team = ReportRepository.team;
      final rep = idx.reports.firstWhere((r) => r.code == code);
      final items = await live.compute({
        'month_key': idx.monthKey,
        'date': date,
        'code': code,
        'name': rep.name,
        'nav': rep.group == 'tab' ? rep.name : null,
        'ddkd': nv == null ? <String>[] : [nv],
        'values': <String, dynamic>{},
        'sc': sc,
        'team': team,
        'dsc': dsc,
      });
      final doc = ReportDoc.fromJson({
        'code': code,
        'name': rep.name,
        'date': date,
        'filter': nv == null ? <String>[] : [nv],
        'items': items,
      })..local = true;
      live.log('live doc', {
        'code': code,
        'date': date,
        'nv': nv,
        'team': team,
        'sc': sc,
        'dsc': dsc,
      }, items);
      if (_liveDocs.length > 200) _liveDocs.clear();
      _liveDocs[k] = doc;
      return doc;
    }
  }

  /// Bản đã xuất sẵn trên GitHub (không tự tính lại) — dùng cho ô 🔍 dò nội dung mọi báo cáo.
  Future<List<Map<String, dynamic>>> kpiDocPublished(KpiIndex idx, String code, String date) async {
    final r = await _getPublic('kpi/${idx.monthKey}/$code/$date.json');
    return [
      for (final i in (jsonDecode(r.value) as Map)['items'] as List) i as Map<String, dynamic>,
    ];
  }
}
