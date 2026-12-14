"""Tạo mã ghép 1 lần (hạn 24 giờ) để thêm 1 người được dùng bot: python pair.py → người đó nhắn mã cho bot."""
import os
import secrets
import time

import bot

if __name__ == '__main__':
    code = f'{secrets.randbelow(10**8):08d}'
    bot._save(bot.PAIR, {'code': code, 'exp': time.time() + 86400, 'tries': 0})
    print(code)
