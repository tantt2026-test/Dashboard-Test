/// Bản thật của lib/data/py_bridge.dart cho APK tự tính (build_android.sh chép đè lúc build).
import 'package:serious_python_platform_interface/serious_python_platform_interface.dart';

Future<String> pyPrepare() => SeriousPythonPlatform.instance.prepareApp();

Future<String?> pyRun(String file, Map<String, String> env) =>
    SeriousPythonPlatform.instance.run(file, environmentVariables: env);
