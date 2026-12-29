# Hướng dẫn cho Claude (đọc trước khi làm)

Repo này là **public** → TUYỆT ĐỐI không ghi token, mật khẩu, ID chat/nhóm Zalo, email, số điện thoại vào code, commit, log hay câu trả lời.

## Giao tiếp
- Luôn trả lời **tiếng Việt**, gọi người dùng là **"bro"**, ngắn gọn. Người dùng là SS **Trương Thanh Tân** (team Masan, NPP Minh Phát Thành).
- Làm trọn việc (sửa → test → đẩy lên), chỉ hỏi lại khi yêu cầu thật sự mơ hồ hoặc có nhiều cách hiểu khác nhau về số liệu.

## Bot Zalo "Bot Mr Dí KPI" — `native/zalobot/`
Bot chạy 24/7 trên điện thoại **F-51C** (Termux → Debian, Python 3.13, venv có pandas 3.1, openpyxl, python-calamine, xlsxwriter, pillow, plotly; ảnh chụp bằng chrome-headless-shell của playwright).

### Cách bot nhận code mới (KHÔNG cần cắm dây, không cần Mac)
- Bot tự `git fetch` nhánh **main** của repo này (lúc rảnh ~10 phút/lần, và trước mỗi lượt gửi theo lịch). Thấy file trong `native/zalobot/` hoặc `native/pipeline/` đổi → tự khởi động lại (cron giữ bot sống 2 phút/lần).
- ⇒ **Triển khai = commit + push lên `main`.** Sau ~10–15 phút bot chạy code mới.
- Sửa `native/zalobot/` KHÔNG chạy GitHub Actions (chỉ `data/**`, `App.py`, `native/pipeline/**`… mới chạy build báo cáo).
- Push: `git fetch origin main && git rebase origin/main && git push origin HEAD:main` (nhánh main có commit tự động "Auto sync Onetech" nhiều lần/ngày → luôn rebase trước). Nếu không được push thẳng main thì mở PR và nhắn bro bấm Merge trong app GitHub (merge xong bot tự cập nhật).
- **Không đẩy code lúc 07:20–07:40, 13:35–13:55, 17:50–18:10** (giờ gửi lịch): bot khởi động lại giữa chừng sẽ mất tin đang xử lý.

### Kiểm tra sau khi đẩy (bro tự nhắn bot trong chat RIÊNG)
- `phiên bản bot` → bot báo mã commit code đang chạy + giờ khởi động. Mã trùng commit vừa đẩy = đã cập nhật.
- `nhật ký bot` → 25 dòng log gần nhất + đuôi err.log (đã che token). Dùng để xem lỗi thay cho việc cắm dây.
- Hai lệnh này chỉ chạy trong chat riêng, không chạy trong nhóm.

### Test trước khi đẩy (bắt buộc)
1. `python3 -m py_compile native/zalobot/*.py`
2. Cài thư viện nếu thiếu: `pip install pandas openpyxl python-calamine xlsxwriter` (thêm `playwright` + `playwright install chromium-headless-shell` nếu cần dựng ảnh thật; đặt `KPI_CHROME` = đường dẫn chrome-headless-shell, `KPI_CHROME_ARGS="--no-sandbox --disable-dev-shm-usage"`).
3. Giả lập, **không gửi Zalo thật**: đặt `KPI_BOT_HOME=$(mktemp -d)`, `sys.path.insert(0, 'native/zalobot')`, `import bot`, `d = bot.Data(); d.refresh = lambda force=False: None`, rồi gọi hàm cần test với một lớp Z giả có `text(chat, t)`, `typing(chat)`, `photo(chat, path, caption)`, `file(chat, path, name)` chỉ in ra / lưu ảnh để xem.
4. Sửa bộ gửi theo lịch thì phải chạy **cả bộ** như lịch (vd bộ sáng: TO → ASO → COMBO → HV → CAP qua `bot.send_mau(Z(), d, 'x', bot.BO, 'qua', hv=bot.HV_LICH)`), không test lẻ từng bảng.
5. Có ảnh → mở ra nhìn: chữ tiếng Việt có dấu đúng, không cắt chữ, số khớp với tính tay từ file Excel trong `data/ThangMM/`.
- Bộ tự hỏi-chấm: `native/zalobot/kiem_thu/kiem_thu.py --n 50` (không gửi Zalo).

### Lịch tự gửi (nhóm chính, T2–T7, CN nghỉ)
- **07:30** bộ sáng (số đến hết hôm qua, mode `qua`): Turnover, ASO Focus Trận Xanh & Trận Vàng, ĐH Combo, **Plan HV & Sell Out** (mỗi NV 1 ảnh).
- **13:45**, **15:30** và **18:00** (số trong ngày, mode `nay`): Turnover, ASO, Combo, Plan HV & Sell Out bản có khối **Thực hiện ngày** (DS ngày, DS MTD, Check Đạt/Rớt).
- Từ 29/12/2026 đã NGƯNG gửi theo lịch DS HV chưa đạt & Cap trần (vẫn gọi tay: "ds hội viên", "cap trần").
- Data Onetech tự sync lên repo (cron trên F-51C): 06:30 · 13:30 · 15:15 · 17:40 · 18:30 · 21:45 (CN 13:30, 18:30). Data trễ → vẫn gửi đúng giờ bằng data gần nhất và ghi rõ.
- Nhóm thứ 2: không tự gửi, chỉ trả lời khi được tag.
- Lịch nằm trong `schedule.json` trên máy bot (không có trong repo) — đổi giờ/nội dung lịch thì bro nhắn lệnh lịch cho bot, hoặc sửa code `run_sched`/`mau_req`.

### Quy tắc nội dung đã chốt (giữ nguyên trừ khi bro bảo đổi)
- Bot xưng **"em"**, gọi **"Anh"**. "nay" = chỉ ngày hôm đó.
- Trả lời câu hỏi: 1 dòng + Bottom 3 + ảnh 2K (độ nét mặc định, không HD). Mọi câu hỏi tự do đi qua AI (`ai.py`, `claude -p` trên máy bot), trừ: báo cáo theo lịch, lệnh lịch, `menu`, câu có "cap" (→ mẫu Cap trần), `phiên bản bot` / `nhật ký bot`.
- Xếp hạng: % thấp → cao; riêng bảng hv_nhan xếp NV theo tổng thùng cao → thấp; DS Hội viên theo phần còn thiếu đến 100% cao → thấp.
- **Cap trần HV** (`mau.cap_tran`): Cap = max(CT tháng × % Cap, Mức sàn) theo bảng Cap miền HCM (`CAP_NHOM` trong `mau.py`); số thùng = (Cap − Đã TH) ÷ giá thùng, làm tròn xuống; đã TH gồm đơn chờ giao, bỏ đơn hủy & hàng KM; mỗi NV 1 ảnh, chú thích "Cap trần HV • Tên NV" + từng dòng "• SP: N thùng"; KHÔNG gửi ảnh tổng hợp. Câu hỏi "vượt cap" mới để AI làm bảng vượt hạn mức CV 561.
- **Plan HV & Sell Out** (`mau.plan_hv`, chốt 29/12/2026): kế hoạch cố định từ ngày chốt `PLAN_TU` (T12 = 29/12), TH cộng dồn từ ngày đó. Nhóm DS/CT nền: ≥105% giữ (TB7×N) · 95–105% lên 105% · 70–95%: ≥90% lên 100%, còn lại về 95% · 50–70%: chọn ≥30% KH (gap nhỏ, đủ Cap) về 95% · <50% TB7×N; mọi plan chặn ở Dư địa Cap. TB7 = Tổng tiền 7 ngày bán gần nhất (bỏ CN) ÷ 7. Đạt HV = DS ≥95% CT nền + đạt nhiệm vụ. Chú thích ảnh: "Plan HV - SO - Tên NV / • SO ngày: TH/KH/% / • HV đạt: +N".
- **Dư địa Cap** (`mau._cap_bang`, theo biên bản 29/12/2026): SKU có CT > 0; Cap = max(CT × %Cap, Sàn), 247 = 100% CT; bỏ dòng trùng, đơn hủy, hàng KM, dòng giá 0; TO QR KM gán theo tên vào TO 250gr/500gr; giá thùng = trung vị Đơn giá × Hệ số quy đổi (247 = 192.000), làm tròn đồng; thùng còn = làm tròn xuống (Cap − TH) ÷ giá; dư địa = Σ thùng × giá.
- KPI "trừ Tea" = trừ Trà Phúc Long (Sub Division Tea); Tea 365 vẫn tính.
- Không gửi thử lên Zalo. Không tự gửi vào chat riêng của bro, chỉ nhóm chính theo lịch.

### Cấm
- Không in/commit token, không đọc hay sửa file khoá trên máy (`askpass.sh` chỉ đọc biến môi trường — giữ nguyên).
- Không chạy `install.sh` (cài bot lên Mac → 2 nơi giành tin, gửi trùng).
- Không xoá/sửa `data/` (do Onetech sync đẩy lên) trừ khi bro yêu cầu.

## App.py / app Flutter
- `App.py` (Streamlit) cũng là nguồn số của app — xem `HUONG_DAN_SUA_CODE.md`. Sửa App.py ở đây xong phải chép cùng nội dung sang các repo anh em như hướng dẫn trong file đó; bot Zalo cũng dùng App.py để tính số → sửa App.py phải test lại bot.
- Commit liên tục sẽ huỷ lượt build đang chạy → gom sửa một lần.
- Thư mục `native/app` (Dart) chỉ build lại khi đổi giao diện app; APK/Mac build trên Mac — từ điện thoại thì báo bro để lần sau làm trên Mac.
