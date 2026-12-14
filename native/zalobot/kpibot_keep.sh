#!/data/data/com.termux/files/usr/bin/bash
# F-51C (Termux): giữ bot Zalo KPI luôn chạy trong Debian. Cron gọi 2 phút/lần: */2 * * * * $HOME/kpibot_keep.sh
# Đang chạy rồi (giữ khoá) thì thoát ngay. Debian: /root/kpibot/{repo,venv,allowed.json,schedule.json,bot.log}, mã bot ở /root/.kpi_zalo_bot_token
export PATH=/data/data/com.termux/files/usr/bin:$PATH
exec 9>"$HOME/.kpibot.lock"
flock -n 9 || exit 0
[ -f "$HOME/.kpibot.off" ] && exit 0   # touch ~/.kpibot.off để tạm tắt bot
setsid nohup bash -c '
while [ ! -f "$HOME/.kpibot.off" ]; do
  proot-distro login debian --shared-tmp -- /bin/bash -c "
    cd /root/kpibot || exit 1
    export HOME=/root TZ=Asia/Ho_Chi_Minh LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 KPI_BOT_HOME=/root/kpibot
    export KPI_CHROME=\$(ls /root/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux-arm64/chrome-headless-shell | tail -1)
    export KPI_CHROME_ARGS=\"--no-sandbox --disable-dev-shm-usage\"
    for f in bot.log err.log; do [ -f \$f ] && [ \$(stat -c %s \$f) -gt 3000000 ] && mv \$f \$f.1; done
    exec venv/bin/python -u repo/native/zalobot/bot.py >> bot.log 2>> err.log"
  sleep 20
done' </dev/null >/dev/null 2>&1 &
