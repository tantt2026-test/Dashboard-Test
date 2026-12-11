#!/bin/bash
# Build APK tự tính (chỉ arm64 — máy Oppo Find N3): Python 3.12 + pandas/numpy (bản Android dựng sẵn ở
# pypi.flet.dev, cùng phiên bản app Mac) + pipeline/*.py nhúng vào APK qua plugin serious_python_android.
# App chạy android_main.py ở luồng nền (cổng 127.0.0.1) → LocalEngine gọi như app Mac.
# Dùng: bash native/androidpy/build_android.sh   (cần GH token ở ~/.kpi_gh_token như build APK thường)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
B="$ROOT/native/app/build/androidpy"
export SERIOUS_PYTHON_VERSION=3.12
export SERIOUS_PYTHON_APP="$B/app"
export SERIOUS_PYTHON_SITE_PACKAGES="$B/site-packages"
rm -rf "$B/src" "$B/app"; mkdir -p "$B/src"
cp "$ROOT"/native/pipeline/{android_main,local_engine,headless,fast_excel,report_doc,export_kpi,filters_probe,run_request,app_logic,export_reports,team_data,team_merge}.py "$B/src/"
REQ=(numpy==2.5.4 pandas==3.1.1 openpyxl==3.1.5 et_xmlfile plotly==7.1.0 narwhals beautifulsoup4 soupsieve
     xlsxwriter python-dateutil tzdata packaging typing_extensions six)
RARGS=(); for r in "${REQ[@]}"; do RARGS+=(-r "$r"); done
if [ ! -f "$B/site-packages/.ok" ] || [ "${FORCE_PIP:-0}" = 1 ]; then
  rm -rf "$B/site-packages"
  (cd "$ROOT/native/androidpy/cli" && flutter pub get >/dev/null &&
   dart run serious_python:main package "$B/src" -p Android --arch arm64-v8a "${RARGS[@]}")
  touch "$B/site-packages/.ok"
else
  (cd "$ROOT/native/androidpy/cli" && dart run serious_python:main package "$B/src" -p Android --arch arm64-v8a --skip-site-packages)
fi
# python-calamine (Rust) dựng sẵn cho Android arm64 (native/androidpy/build_calamine.sh) → đọc Excel nhanh như Mac
cp -R "$ROOT"/native/androidpy/prebuilt/* "$B/site-packages/arm64-v8a/"
cd "$ROOT/native/app"
# Tạm gắn plugin Python + cầu nối thật (chỉ cho lần build này), xong trả lại như cũ
cp pubspec.yaml "$B/pubspec.yaml.bak"; cp pubspec.lock "$B/pubspec.lock.bak"; cp lib/data/py_bridge.dart "$B/py_bridge.dart.bak"
restore() {
  cp "$B/pubspec.yaml.bak" pubspec.yaml; cp "$B/pubspec.lock.bak" pubspec.lock; cp "$B/py_bridge.dart.bak" lib/data/py_bridge.dart
  flutter pub get >/dev/null 2>&1 || true
  git -C "$ROOT" checkout -q -- native/app/windows/flutter/generated_plugins.cmake native/app/linux/flutter/generated_plugins.cmake 2>/dev/null || true
}
trap restore EXIT
cp "$ROOT/native/androidpy/py_bridge_android.dart" lib/data/py_bridge.dart
flutter pub add serious_python_android:^6.1.4 serious_python_platform_interface:^6.1.4 >/dev/null
flutter build apk --release --target-platform android-arm64 \
  --dart-define=GH_TOKEN="$(tr -d '[:space:]' < ~/.kpi_gh_token)" --dart-define=KPI_PY=true
cp build/app/outputs/flutter-apk/app-release.apk "$ROOT/native/dist/KPIDashboard-android-arm64.apk"
ls -la "$ROOT/native/dist/KPIDashboard-android-arm64.apk"
