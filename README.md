# Z Stock

Z Stock là ứng dụng cảnh báo chứng khoán chạy trên máy cá nhân. Bạn nhập giao dịch, đặt ngưỡng giá và xem cảnh báo trên web cục bộ. Bộ canh giá ghi nhật ký trên máy và gửi qua Discord nếu đã cấu hình webhook. Ứng dụng không kết nối tài khoản môi giới, đặt lệnh hay chuyển tiền.

Xem [Lọc cổ phiếu trung và dài hạn](docs/loc-co-phieu-dai-han.md) để biết cách chạy mô phỏng và đọc kết quả kiểm định.

## Cài đặt và chạy trên Windows

Cần Python 3.10 trở lên. Trong PowerShell, mở thư mục dự án rồi chạy các lệnh sau.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
$env:ZSTOCK_PROVIDER = "ssi"
zstock-web
```

Mở [http://127.0.0.1:8765](http://127.0.0.1:8765) và vào **Cảnh báo giá** để đặt ngưỡng. Nếu không đặt `ZSTOCK_PROVIDER`, ứng dụng dùng giá giả (`fake`). Trong mỗi cửa sổ PowerShell mới, hãy kích hoạt lại môi trường và đặt biến này trước khi chạy với giá thật.

Web và bộ canh chạy riêng. Để kiểm tra giá một lượt trong giờ giao dịch, mở cửa sổ PowerShell thứ hai tại thư mục dự án.

```powershell
$env:ZSTOCK_PROVIDER = "ssi"
.\.venv\Scripts\python.exe -I -m zstock.theo_doi
```

Để canh tự động, chạy `.\scripts\cai_task_scheduler.ps1` một lần khi muốn cài hai tác vụ [theo lịch bên dưới](#báo-giá-chạm-ngưỡng--cảnh-báo-mất-dữ-liệu). Nếu muốn khởi động web bằng một tác vụ Windows riêng, đặt `ZSTOCK_PROVIDER=ssi` trong môi trường của tác vụ đó và dùng Python của `.venv` chạy `python -I -m zstock.web`. Script chỉ cài hai tác vụ canh giá và quy tắc.

**Khi nâng cấp từ bản tích hợp cũ**, cài lại gói bằng `python -m pip install -e .` trong môi trường đã kích hoạt. Trong `servers` của `zdesk.config.json`, xoá hai mục `z-stock-thi-truong` và `z-stock-danh-muc`. Giữ nguyên các mục khác và dữ liệu Z Stock trên máy.

## Nguồn dữ liệu (`ZSTOCK_PROVIDER`)
- Danh mục luôn do bạn nhập tay. Giá thật chỉ để tham khảo khi xem danh mục và theo dõi tín hiệu. Z Stock không nối tài khoản môi giới hay đặt lệnh.
- **Nguồn thật đã chọn: `ZSTOCK_PROVIDER=ssi`** (`SsiProvider` trong [src/zstock/data_ssi.py](src/zstock/data_ssi.py)):
  - **Nguồn chính — SSI iBoard** (`iboard-query.ssi.com.vn`, `iboard-api.ssi.com.vn`): giá hiện tại, lịch sử OHLCV (nghìn đồng → nhân `1000` về **VND**), rổ VN100 (100 mã).
  - **Nguồn dự phòng giá & lịch sử — VNDirect `dchart-api`** (`dchart-api.vndirect.com.vn/dchart/history`): khi SSI lỗi đủ **3 lần** (1 lần đầu + 2 lần thử lại), tự chuyển sang VNDirect (cũng thử tối đa 3 lần, chuẩn hóa nghìn đồng → VND). Kết quả ghi rõ `"nguon": "vndirect (du phong)"`. Nếu cả hai nguồn đều lỗi → ném `ProviderError` tiếng Việt nêu rõ cả hai nguồn, **không** âm thầm quay về dữ liệu giả.
  - **Chỉ số tài chính** (`pe`, `pb`, `roe_pct`, `roa_pct`, `von_hoa`, `ky_bao_cao`) lấy từ Vietcap IQ (`iq.vietcap.com.vn/api/iq-insight-service/v1/company/{MA}/statistics-financial`). Ưu tiên số liệu 12 tháng gần nhất (`RATIO_TTM`), chỉ dùng số liệu năm khi thiếu dòng TTM. `roe` và `roa` nhân `100` về `%`. Chưa có nguồn dự phòng.
  - **Trường chưa có:** `tang_truong_doanh_thu_pct` và `tang_truong_loi_nhuan_pct` trả `None` kèm `ghi_chu` (`"nguồn chưa có..."`), không bịa số.
  - **Không cần đăng nhập, không cần khoá API, chỉ dùng thư viện chuẩn (`urllib`).**
- **Điều kiện sử dụng & bảo vệ hệ thống nguồn:**
  - Chỉ dùng cho mục đích **cá nhân**, không tái phân phối dữ liệu.
  - `User-Agent` trung thực: `ZStock/0.1 (personal-research; +https://github.com/trungtn87/zStock)` (không giả trình duyệt).
  - Cache trên đĩa trong `%LOCALAPPDATA%\z-stock\cache\` (hoặc `$ZSTOCK_HOME/cache/`). Giá hiện tại lưu tối đa **60 giây**, rổ VN100 **24 giờ**, chỉ số tài chính **7 ngày**.
  - Lịch sử OHLCV ngày tính theo **15:05 giờ Việt Nam (UTC+7)** của ngày kết thúc `den`. Bản ghi trước mốc này dùng tối đa **5 phút**, kể cả khi `den` ở tương lai, và hết hạn ngay khi tới mốc. Bản ghi từ mốc này trở đi dùng tối đa **24 giờ**.
  - Giữa hai lần gọi **Vietcap IQ** cách nhau tối thiểu **10 giây**.
  - Timeout 10s, retry tối đa 2 lần. **Nếu API lỗi/chặn/đổi cấu trúc → ném lỗi rõ ràng bằng tiếng Việt, tuyệt đối KHÔNG âm thầm quay về dữ liệu giả.**
- **Rủi ro cần lưu ý:** đây là các **API nội bộ công khai** của giao diện web SSI iBoard và Vietcap IQ, **không có cam kết SLA** và **có thể đổi cấu trúc hoặc chặn bất cứ lúc nào**. Đã kiểm chứng nhanh ngoài giờ giao dịch với 6 mã HNX/UPCOM (`SHS`, `PVS`, `IDC`, `ACV`, `VGI`, `QNS` — đều lấy được giá & lịch sử, 0 lỗi); chưa kiểm chứng trong giờ giao dịch thực (9:00–15:00).
- **`VnstockProvider` (chưa kiểm chứng):** gói `vnstock` hiện bị gỡ khỏi PyPI (HTTP 404, 21/12/2026) và chuyển sang kho riêng `vnstocks.com/api/packages`. Không đặt làm mặc định ngầm; chỉ giữ mã dự phòng có đánh dấu `vnstock (chua kiem chung)`.

SQLite nằm ở `%LOCALAPPDATA%\z-stock\zstock.db` (đổi bằng `ZSTOCK_DB`). Giá vốn là bình quân gia quyền, chưa tính phí và thuế.

## Báo giá chạm ngưỡng & cảnh báo mất dữ liệu
`python -m zstock.theo_doi` so giá với ngưỡng đã đặt. Mỗi lần chạm chỉ báo một lần. Khi giá quay lại phía bên kia ngưỡng, bộ canh sẵn sàng báo lần tiếp theo.
- Lỗi một mã không làm sập cả lượt; các mã khác vẫn được kiểm tra.
- Khi cả SSI và VNDirect đều lỗi liên tiếp **3 lượt** (~15 phút trong giờ giao dịch 9:00–15:00): gửi **một** thông báo khẩn (`"Z Stock mất nguồn giá"`), không báo lặp mỗi lượt.
- Khi nguồn giá hoạt động trở lại: gửi **một** thông báo phục hồi (`"Z Stock đã lấy lại được giá"`). Trạng thái lưu bền ở `theo_doi_state.json` trong `data_dir()`. Ngoài giờ giao dịch không đếm lỗi, không báo.

`scripts/cai_task_scheduler.ps1` cài **2 tác vụ** (đều đặt `ZSTOCK_PROVIDER=ssi`; bạn tự chạy tay):
1. `Z Stock theo doi gia`: cảnh báo giá thủ công 5 phút một lần, 9:00–15:00, thứ Hai–thứ Sáu.
2. `Z Stock quy tac ky thuat`: khung quy tắc cắm-rút (`src/zstock/quy_tac.py`) chạy 3 lần/ngày lúc **11:00, 14:15, 15:10** (T2–T6) trên **2 danh sách do Owner tự quản** (nắm giữ & `theo_doi`). **Tắt hẳn quét VN100 theo lịch.**
   - Mặc định **không bật quy tắc nào** (`quy_tac.json` rỗng).
   - Chống spam theo quyết định của Owner: mỗi `(mã, loại_tín_hiệu)` chỉ báo khi tín hiệu **xuất hiện lại** (tắt → bật), lưu bền trong SQLite `trang_thai_quy_tac`.
   - Lần chạy khi nến chưa đóng (ví dụ 11:00) gắn nhãn `"tạm thời (nến chưa đóng)"` và không khoá chống lặp.
   - Mọi tin Discord đều kèm dòng `"Tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."`.
   - Nếu chạy bằng `ZSTOCK_PROVIDER=fake`, bộ theo dõi in và trả cảnh báo rõ ràng.

### Chiến lược vòng đời (`ChienLuocVongDoi` — Phần A + C, mặc định TẮT)
Quy tắc cảnh báo vòng đời theo các tham số Owner đã chốt (mẫu tại [chien_luoc.example.json](chien_luoc.example.json)):
- **Cách tính giá vốn:** `binh_quan` (bình quân gia quyền, khớp chính xác `db.replay()`, không tách lot LIFO).
- **Lãi/lỗ ròng:** tính **sau** phí mua `0,15%`, phí bán `0,15%`, thuế bán `0,10%`.
- Trong tin **MUA THÊM**, vốn BQ và % lãi/lỗ phản ánh vị thế hiện tại. Mốc hoà vốn và chốt lời tính theo vốn bình quân mới nếu bạn mua thêm một phần ở đúng giá trong tin.
- **`bb_rsi30` (mặc định)** chốt khi giá chạm hoặc vượt dải Bollinger trên BB(20, 2) và lãi ròng ≥ 3%, hoặc khi lãi ròng ≥ 25%. Mua thêm khi lỗ ròng ≥ 5% và RSI(14) ≤ 30.
- **`bb_add15`** chốt như `bb_rsi30`, mua thêm theo `muc_mua_them_pct` (mẫu mới là 15%), không cần RSI.
- **`co_dinh`** dùng hai ngưỡng `muc_chot_loi_pct` và `muc_mua_them_pct`. Để giữ cách cũ ±10%, thêm `"che_do_tin_hieu": "co_dinh"` vào file cũ và giữ cả hai ngưỡng ở 10.
- **Khi nâng cấp**, file cũ thiếu `che_do_tin_hieu` sẽ chuyển sang `bb_rsi30`. `so_lan_mua_them_toi_da` giữ theo file cũ, ví dụ 3. Mẫu mới cho phép mua thêm 2 lần, mỗi phần 100 cổ phiếu, không giới hạn theo vốn.
- **CHỐT HẾT** được ưu tiên khi giá vượt nhiều mốc. Nếu chưa đủ điều kiện chốt và đang giữ từ hai phần, báo bán phần mới nhất khi hoà vốn ròng. Khi đã đạt giới hạn mà lại đủ điều kiện mua thêm, chỉ báo **HẾT MỨC MUA THÊM**.
- **Suy ra từng phần (lot) từ `giao_dich` (bảng `vong_doi`)** theo thứ tự `(ngay, id)`. Mua khi đang giữ `0` cp → mở vòng đời mới (phần `1`).
  - Các lần mua **cùng mã, cùng ngày** gộp thành **một phần** nếu không có giao dịch bán mã đó xen giữa. Ví dụ, lệnh mua đầu tiên khớp 4 lần × 25 cp vẫn là một phần, giá mua tính theo bình quân gia quyền. **Giới hạn** là hai lần mua thêm riêng biệt trong cùng ngày cũng chỉ tính một phần nếu không bán xen giữa.
  - Mua khác ngày hoặc mua lại sau khi bán một phần → thêm phần mới. Bán hết rồi mua lại → mở vòng đời mới, kể cả trong cùng ngày.
  - Khi bán, trừ số lượng từ **phần mới nhất trước** (LIFO), trừ tiếp vào các phần liền trước nếu cần. Giá vốn còn lại vẫn theo bình quân gia quyền (`replay()`). Khi `so_phan` thay đổi, hệ thống tự hạ cờ chống lặp `vong_doi:*`. Ghi thêm lần khớp vào cùng phần giữ nguyên cờ.
- **Bộ canh giá 5 phút** (`python -m zstock.theo_doi`) lấy giá từ `gia_hien_tai` và dùng nến ngày để tính chỉ báo. Quy tắc vòng đời chạy riêng với lịch kỹ thuật 11:00/14:15/15:10. Chỉ báo lại khi tín hiệu tắt rồi bật. Nhiều mã cùng chạm trong một lượt được gộp thành một tin. Tin vượt trần 6 tin/giờ trên Discord được xếp vào hàng chờ.
- **Riêng tư Discord:** Discord nhận mã, giá hiện tại, vốn bình quân, `%` lãi/lỗ sau phí/thuế, bước hiện tại, mốc kế tiếp và dòng miễn trừ — **không** gửi số lượng cổ phiếu hay tổng vốn.
- **Khi lỗi giá**, bộ canh giữ nguyên trạng thái của mã và dùng cơ chế báo mất nguồn sau 3 lượt liên tiếp. Nếu chỉ lỗi lịch sử, các điều kiện chỉ cần giá vẫn được xét. Khi thiếu BB, web ghi rõ mốc chốt là mức trần.

#### Cách bật quy tắc `ChienLuocVongDoi` (khi Owner sẵn sàng)
1. Sao chép `chien_luoc.example.json` sang `%LOCALAPPDATA%\z-stock\chien_luoc.json` (hoặc `$ZSTOCK_HOME\chien_luoc.json`). File đã điền sẵn tham số Owner chốt (`so_luong_moi_phan = 100`, không giới hạn vốn).
2. Tạo/cập nhật `%LOCALAPPDATA%\z-stock\quy_tac.json`:
   ```json
   {
     "quy_tac_bat": ["chien_luoc_vong_doi"]
   }
   ```
3. Đảm bảo đã có giao dịch thật trong DB (`ghi_giao_dich`) và đang dùng nguồn giá thật (`ZSTOCK_PROVIDER=ssi`). Chạy thử bằng tay trước khi bật Task Scheduler (nên dùng `ZSTOCK_DB` tạm nếu muốn diễn tập).
4. **Tắt lại bất cứ lúc nào:** xoá `"chien_luoc_vong_doi"` khỏi `quy_tac.json` (hoặc xoá `chien_luoc.json`).

### Nhật ký cục bộ và Discord webhook

- Mở **Thông báo & Lịch** (`/thong-bao`) để xem thời gian, nội dung và kết quả từng lần gửi trong `notify_log.jsonl`. Trang chủ nhắc khi có tin chưa gửi trong 24 giờ qua.
- Khi chưa có webhook, nhật ký ghi **chưa gửi (chưa cấu hình Discord)**. Tin này, tin gửi lỗi và tin vượt trần **6 tin/giờ** đều vào `discord_outbox.jsonl` để bộ canh thử lại ở lượt sau. Mở trang web không gửi tin.
- Tin gửi muộn ghi rõ thời điểm phát sinh. Sau **24 giờ**, hoặc nếu tin cũ thiếu thời điểm, bộ canh bỏ tin khỏi hàng chờ và ghi **quá hạn, không gửi**, kể cả khi chưa cấu hình Discord.
- Nhật ký và tin Discord không chứa số lượng cổ phiếu, tổng vốn hay URL webhook. Tin vòng đời vẫn có vốn bình quân và các mốc giá.
- Discord nhận tối đa 2.000 ký tự mỗi tin. Ứng dụng tắt mention, đặt timeout 10 giây và thử lại tối đa hai lần theo `retry_after` khi gặp HTTP 429.

#### Cách tạo webhook Discord và đặt URL
1. Mở Discord server của bạn → **Cài đặt kênh** (Edit Channel) → **Tích hợp** (Integrations) → **Webhook** → **Tạo Webhook mới** (New Webhook) → **Sao chép URL Webhook**.
2. Đặt URL bí mật bằng **một trong hai cách** (không bao giờ commit vào git):
   - **Biến môi trường:** `ZSTOCK_DISCORD_WEBHOOK`
     ```powershell
     $env:ZSTOCK_DISCORD_WEBHOOK = "https://discord.com/api/webhooks/..."
     ```
   - **File ngoài repo** `discord.json` trong `data_dir()` (mặc định `%LOCALAPPDATA%\z-stock\discord.json`):
     ```json
     {
       "webhook_url": "https://discord.com/api/webhooks/..."
     }
     ```
3. **Thử gửi một tin kiểm tra** (chỉ chạy khi bạn chủ động kiểm tra):
   ```powershell
   .venv\Scripts\python -m zstock.notify --thu-discord
   ```

> **Cảnh báo bảo mật:** **Ai có URL webhook này đều gửi được tin vào kênh Discord của bạn.** Không chia sẻ, không dán vào issue/log/chat công khai, không commit `discord.json` hay `discord_outbox.jsonl`.

## Cổ tức bằng cổ phiếu và cổ phiếu thưởng

Với `ZSTOCK_PROVIDER=ssi`, mở **Chia cổ phiếu** (`/chia-co-phieu`) rồi bấm **Kiểm tra ngay** để tra các mã đang giữ trên Vietcap IQ và VNDirect. Khi bật quy tắc vòng đời, bộ canh giá cũng tự tra và nhắc một lần cho mỗi đợt cần xác nhận. Mở trang chỉ đọc dữ liệu đợt chia đã lưu.

- Kiểm tra ngày giao dịch không hưởng quyền (GDKHQ), tỷ lệ, số lượng và giá vốn trước → sau. Nếu hai nguồn **LỆCH**, chọn nguồn muốn dùng rồi bấm **Áp dụng**. Nếu đã nhập số sau chia, chọn **Số tôi nhập đã gồm đợt này**.
- **Hoàn tác** được cả hai lựa chọn, trừ khi làm một giao dịch bán vượt số đang giữ. Z Stock sao lưu trước khi áp dụng hoặc hoàn tác và giữ nguyên các dòng `giao_dich`.
- Không xử lý cổ tức tiền mặt, quyền mua, ESOP, phát hành riêng lẻ hay chia tách mệnh giá. **Cảnh báo giá thủ công không tự đổi ngưỡng**. Xem [cách tính và lịch tra](docs/quy-tac-canh-bao.md#chia-cổ-phiếu).

## Web local (`zstock-web`)
Giao diện web chạy cục bộ trên PC (HTML/CSS thuần, tiếng Việt, chạy offline, không tải CDN).
- **An toàn:** chỉ lắng nghe `127.0.0.1` (mặc định cổng `8765`, đổi bằng `--port` hoặc `ZSTOCK_WEB_PORT`), kiểm tra header `Host` chống DNS rebinding, mọi form ghi đều yêu cầu mã chống CSRF + kiểm `Origin`/`Referer`, không hiển thị URL webhook Discord hay khoá bí mật, không có chức năng đặt lệnh/nối môi giới/chuyển tiền.
- **Các trang:**
  - `/` **Danh mục:** vị thế, số lượng, giá vốn BQ, giá hiện tại, lãi/lỗ (VND & %), tỷ trọng, nguồn giá.
  - `/vong-doi` **Danh mục theo vòng đời** suy ra từng phần và giá vốn từ giao dịch cùng các đợt chia đã áp dụng, tính lại mốc theo cấu hình và BB mới nhất.
  - `/giao-dich` **Giao dịch:** form nhập mua/bán, sửa và xoá có bước xác nhận (`/giao-dich/sua`, `/giao-dich/xoa`). Trước mỗi lần sửa/xoá tự sao lưu file DB vào `data_dir()/backups/`, kiểm tra lại `db.replay()` trong transaction, tính lại bảng `vong_doi` và xoá cờ chống lặp `trang_thai_quy_tac` (không gửi thông báo).
  - `/theo-doi` **Danh sách theo dõi:** xem/thêm/xoá (dùng `them_theo_doi`/`xoa_theo_doi`, xác minh mã qua nguồn giá).
  - `/canh-bao` **Cảnh báo giá:** xem/thêm/xoá (dùng hàm sẵn của `danh_muc.py`/`db.py`).
  - `/chien-luoc` **Cấu hình chiến lược:** bật/tắt `chien_luoc_vong_doi` trong `quy_tac.json` (mặc định Đang TẮT) và chỉnh `chien_luoc.json` (đã cập nhật theo PR #9: dùng `so_luong_moi_phan`, không còn `von_toi_da_moi_ma_vnd`).
  - `/thong-bao` **Thông báo & Lịch chạy:** xem nhật ký cảnh báo, số tin chờ, số tin Discord đã gửi trong giờ qua, trạng thái webhook và hai tác vụ Windows.
  - `/nguon-du-lieu` **Nguồn dữ liệu:** đọc `theo_doi_state.json` (SSI/VNDirect dự phòng, lần lấy giá gần nhất, bộ đếm lỗi liên tiếp, trạng thái báo mất nguồn).

## Kiểm thử

Trong môi trường đã kích hoạt, chạy bộ kiểm thử ngoại tuyến bằng các lệnh sau.

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

Chạy kèm kiểm thử live (gọi thật SSI iBoard + Vietcap IQ):
```powershell
$env:ZSTOCK_LIVE = "1"; .venv\Scripts\python -m pytest
```

## Phiếu đề xuất (bản thử)

`python -m zstock.phieu.chay web` mở trang phiếu tại `http://127.0.0.1:8770/`. Mỗi phiếu gồm lý do nên và không nên mua, tin CafeF, sự kiện sắp tới và các mốc cho thấy đề xuất đã sai. Người dùng chọn mua, bỏ qua hoặc chờ, kèm một dòng lý do.

- `python -m zstock.phieu.chay tao` tạo phiếu từ bản quét mới nhất, thêm `--ma FPT` để tạo cho một mã.
- `python -m zstock.phieu.chay cham` chấm các phiếu sau 20, 60 và 120 phiên so với VNINDEX, gồm cả mã đã bỏ qua. Tỷ lệ chỉ hiện khi một nhóm có ít nhất 30 kết quả.
- Cần cài phần `nghien-cuu`, có tệp quét cuối ngày trong thư mục `scanner` của Z Stock và kho báo cáo tài chính do `zstock.dai_han.tai_du_lieu bctc` tải về.
- Bản thử chỉ đọc tệp quét của Z Stock và lưu sổ riêng trong `data/phieu`. Nó không đặt lệnh và không gửi tin nhắn. Các quy tắc chưa được chứng minh là có lãi.
