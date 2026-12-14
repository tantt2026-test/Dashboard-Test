#!/bin/bash
# Dựng lại bộ tìm kiếm cho bot sau khi sửa tim.dart hoặc lib/ui/{qa_engine,search_items,report_find,text_norm}.dart của app.
set -euo pipefail
cd "$(dirname "$0")"
dart compile exe tim.dart --target-os linux --target-arch arm64 -o tim-linux-arm64   # F-51C (commit file này)
[ "$(uname)" = Darwin ] && dart compile exe tim.dart -o tim-darwin-arm64             # thử trên Mac (không commit)
ls -lh tim-*
