#!/bin/sh
# git hỏi tài khoản → đọc token GitHub từ file trong máy (không nằm trong lệnh hay log)
case "$1" in Username*) echo x-access-token;; *) tr -d '[:space:]' < "$HOME/.kpi_gh_token";; esac
