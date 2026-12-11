#!/bin/bash
# Dựng lại python-calamine 0.9.1 (cùng bản app Mac) cho Android arm64 / Python 3.12 → native/androidpy/prebuilt/
# Cần: rustup (target aarch64-linux-android), Android NDK, đã build APK 1 lần (có libpython3.12.so trong pub-cache).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd); V=0.9.1
W=$(mktemp -d); D="$ROOT/native/androidpy/prebuilt"
NDK=$(ls -d ~/Library/Android/sdk/ndk/* | tail -1)/toolchains/llvm/prebuilt/darwin-x86_64/bin
LIB=$(ls -d ~/.pub-cache/hosted/pub.dev/serious_python_android-*/android/src/main/jniLibs/arm64-v8a | tail -1)
curl -sSL "https://files.pythonhosted.org/packages/source/p/python-calamine/python_calamine-$V.tar.gz" | tar xz -C "$W"
cat > "$W/pyo3.cfg" <<C
implementation=CPython
version=3.12
shared=true
abi3=false
lib_name=python3.12
lib_dir=$LIB
pointer_width=64
build_flags=
suppress_build_script_link_lines=false
C
export PATH=~/.cargo/bin:$PATH PYO3_CONFIG_FILE="$W/pyo3.cfg" \
  CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$NDK/aarch64-linux-android24-clang" \
  CC_aarch64_linux_android="$NDK/aarch64-linux-android24-clang" AR_aarch64_linux_android="$NDK/llvm-ar"
(cd "$W/python_calamine-$V" && cargo build --release --target aarch64-linux-android)
S="$W/python_calamine-$V"
mkdir -p "$D/python_calamine"
cp "$S"/python/python_calamine/{__init__.py,_python_calamine.pyi,py.typed} "$D/python_calamine/"
"$NDK/llvm-strip" -o "$D/python_calamine/_python_calamine.cpython-312.so" "$S/target/aarch64-linux-android/release/libpython_calamine.so"
rm -rf "$W"; ls -la "$D/python_calamine"
