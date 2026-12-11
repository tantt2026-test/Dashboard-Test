/// Bản thật của lib/data/py_bridge.dart cho APK tự tính (build_android.sh chép đè lúc build).
/// Làm lại prepareApp()/run() của serious_python_android nhưng KHÔNG dùng path_provider
/// (trên Oppo Find N3, getApplicationSupportDirectory() qua jni treo mãi không trả về).
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:serious_python_platform_interface/serious_python_platform_interface.dart';

const _ch = MethodChannel('android_plugin');

/// = context.getFilesDir()/flet (như plugin) — files dir lấy từ thư mục tạm của app (…/cache → …/files)
String get _base => '${Directory.systemTemp.parent.path}/files/flet';

Future<String> pyPrepare([void Function(String)? step]) async {
  final base = _base;
  final appDir = '$base/app';
  String? ver;
  try {
    ver = await _ch
        .invokeMethod<String>('getAppVersion')
        .timeout(const Duration(seconds: 20));
  } catch (_) {}
  final key = 'app:${ver ?? 'dev'}';
  final marker = File('$base/.key');
  if (!(marker.existsSync() && marker.readAsStringSync() == key)) {
    Directory(base).createSync(recursive: true);
    for (final d in [appDir, '$base/extract']) {
      if (Directory(d).existsSync()) Directory(d).deleteSync(recursive: true);
    }
    step?.call('giải nén Python: stdlib');
    await _ch.invokeMethod('extractAsset', {'asset': 'stdlib.zip', 'dest': '$base/stdlib.zip'});
    step?.call('giải nén Python: thư viện');
    await _ch.invokeMethod('extractAsset', {'asset': 'sitepackages.zip', 'dest': '$base/sitepackages.zip'});
    step?.call('giải nén Python: extract');
    await _ch.invokeMethod('unzipAsset', {'asset': 'extract.zip', 'dest': '$base/extract'});
    step?.call('giải nén Python: app');
    await _ch.invokeMethod('unzipAsset', {'asset': 'app.zip', 'dest': appDir});
    marker.writeAsStringSync(key);
  }
  return appDir;
}

Future<String?> pyRun(String file, Map<String, String> env, {void Function(String)? step}) async {
  final base = _base;
  final paths = <String>[
    File(file).parent.path,
    '$base/extract',
    '$base/sitepackages.zip',
    '$base/stdlib.zip',
  ];
  step?.call('bật Python: nạp jni');
  var jni = false;
  try {
    await _ch.invokeMethod('loadLibrary', {'libname': 'pyjni'}).timeout(const Duration(seconds: 10));
    jni = true;
  } catch (_) {}
  step?.call('bật Python: chạy');
  final rc = runPython(
    bridge: DartBridge.instance,
    appPath: file,
    modulePaths: paths,
    environmentVariables: {
      'PYTHONDONTWRITEBYTECODE': '1',
      'PYTHONNOUSERSITE': '1',
      'PYTHONUNBUFFERED': '1',
      'LC_CTYPE': 'UTF-8',
      'PYTHONHOME': base,
      'PYTHONPATH': paths.join(':'),
      if (jni) 'FLET_JNI_READY': '1',
      ...env,
    },
  );
  step?.call('bật Python: xong ($rc)');
  return rc != 0 ? 'Python exited with code $rc' : null;
}
