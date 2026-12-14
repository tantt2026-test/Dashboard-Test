#!/bin/bash
# Cài / cập nhật bot Zalo KPI chạy nền trên Mac (tự bật khi đăng nhập Mac, tự chạy lại khi lỗi).
# LƯU Ý: từ 14/12/2026 bot chạy trên F-51C (kpibot_keep.sh) — KHÔNG bật đồng thời ở Mac, 2 nơi sẽ giành tin nhắn và gửi trùng.
# Cần: ~/.kpi_zalo_bot_token, ~/.kpi_gh_token, Google Chrome.  Gỡ: bash install.sh remove
set -euo pipefail
L=com.tantan.kpi-zalobot; W=~/.kpi_work/zalobot; PL=~/Library/LaunchAgents/$L.plist
SRC=$(cd "$(dirname "$0")" && pwd); URL=https://github.com/tantt2026-test/Dashboard-Test.git
launchctl bootout "gui/$(id -u)/$L" 2>/dev/null || true
if [ "${1:-}" = remove ]; then rm -f "$PL"; echo "Da go bot"; exit 0; fi
mkdir -p "$W"; export GIT_ASKPASS="$SRC/askpass.sh" GIT_TERMINAL_PROMPT=0
[ -d "$W/repo" ] || git -c credential.helper= clone -q --depth 40 --single-branch -b main "$URL" "$W/repo"
git -C "$W/repo" -c credential.helper= fetch -q --depth 40 origin main
git -C "$W/repo" reset -q --hard FETCH_HEAD
[ -d "$W/python" ] || cp -Rc "$SRC/../app/build/macpy/python" "$W/python"
cat > "$PL" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$L</string>
<key>ProgramArguments</key><array><string>$W/python/bin/python3.12</string><string>-u</string><string>$W/repo/native/zalobot/bot.py</string></array>
<key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin</string><key>LANG</key><string>en_US.UTF-8</string><key>PYTHONDONTWRITEBYTECODE</key><string>1</string></dict>
<key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ThrottleInterval</key><integer>20</integer>
<key>StandardOutPath</key><string>$W/bot.log</string><key>StandardErrorPath</key><string>$W/err.log</string>
</dict></plist>
P
launchctl bootstrap "gui/$(id -u)" "$PL"; echo "Da bat bot"
