/// Python nhúng trong APK (chỉ bản build bằng native/androidpy/build_android.sh).
/// Bản thường (Mac/Win/APK thường) dùng file này: không có Python nhúng — build_android.sh tạm thay
/// bằng native/androidpy/py_bridge_android.dart (+ thêm plugin serious_python_android) lúc build rồi
/// trả lại, để plugin (kéo theo jni, path_provider) không vào bản Mac/Windows.
Future<String> pyPrepare([void Function(String)? step]) async =>
    throw UnsupportedError('Bản này không có Python nhúng');

Future<String?> pyRun(String file, Map<String, String> env, {void Function(String)? step}) async =>
    'Bản này không có Python nhúng';
