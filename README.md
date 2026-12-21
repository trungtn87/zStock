# Z Stock

MCP chứng khoán chạy trên PC cho Z Desk. Phần B của phiếu "MCP trên PC để Z gọi và báo cho bạn".

**Luật cứng:** không đặt lệnh mua bán, không nối tài khoản công ty chứng khoán, không chuyển tiền. Chỉ đọc giá, ghi lại giao dịch bạn tự nhập, và báo.

## Hai server (stdio)
| Server | Công cụ | Ghi chú |
|---|---|---|
| `z-stock-thi-truong` | `gia_hien_tai`, `lich_su_gia`, `chi_bao`, `chi_so_tai_chinh`, `loc_vn100` | Công khai, chỉ đọc. Gemini dùng được. |
| `z-stock-danh-muc` | `xem_danh_muc`, `lai_lo`, `xem_canh_bao` (đọc); `ghi_giao_dich`, `dat_canh_bao`, `xoa_canh_bao` (ghi) | Riêng tư, khai `private: true` (chỉ Claude). Ba công cụ ghi phải ghi tên vào `allowWriteTools` (đã có trong mẫu); AI gọi được nhưng chờ bạn bấm Cho chạy. |

Khai vào `servers` của `zdesk.config.json`: xem `zdesk.servers.example.json`.

## Nguồn dữ liệu (`ZSTOCK_PROVIDER`)
- **Mặc định vẫn là `fake`** (`ZSTOCK_PROVIDER=fake`) để chạy thử offline an toàn; mọi kết quả đều có trường `nguon` ghi rõ giả hay thật.
- **Nguồn thật đã chọn: `ZSTOCK_PROVIDER=ssi`** (`SsiProvider` trong [src/zstock/data_ssi.py](src/zstock/data_ssi.py)):
  - **Giá hiện tại, lịch sử OHLCV, rổ VN100 (100 mã):** SSI iBoard (`iboard-query.ssi.com.vn`, `iboard-api.ssi.com.vn`). Giá lịch sử (nghìn đồng) được nhân `1000` để chuẩn hóa về **VND**.
  - **Chỉ số tài chính (`pe`, `pb`, `roe_pct`, `roa_pct`, `von_hoa`, `ky_bao_cao`):** Vietcap IQ (`iq.vietcap.com.vn/api/iq-insight-service/v1/company/{MA}/statistics-financial`). `roe`/`roa` được nhân `100` để chuẩn hóa về `%`.
  - **Trường chưa có:** `tang_truong_doanh_thu_pct` và `tang_truong_loi_nhuan_pct` trả `None` kèm `ghi_chu` (`"nguồn chưa có..."`), không bịa số.
  - **Không cần đăng nhập, không cần khoá API, chỉ dùng thư viện chuẩn (`urllib`).**
- **Điều kiện sử dụng & bảo vệ hệ thống nguồn:**
  - Chỉ dùng cho mục đích **cá nhân**, không tái phân phối dữ liệu.
  - `User-Agent` trung thực: `ZStock/0.1 (personal-research; +https://github.com/trungtn87/zStock)` (không giả trình duyệt).
  - Cache trên đĩa trong `%LOCALAPPDATA%\z-stock\cache\` (hoặc `$ZSTOCK_HOME/cache/`): giá hiện tại tối đa **60 giây**, lịch sử OHLCV & VN100 **1 ngày**, chỉ số tài chính **7 ngày**.
  - Giữa hai lần gọi **Vietcap IQ** cách nhau tối thiểu **10 giây**.
  - Timeout 10s, retry tối đa 2 lần. **Nếu API lỗi/chặn/đổi cấu trúc → ném lỗi rõ ràng bằng tiếng Việt, tuyệt đối KHÔNG âm thầm quay về dữ liệu giả.**
- **Rủi ro cần lưu ý:** đây là các **API nội bộ công khai** của giao diện web SSI iBoard và Vietcap IQ, **không có cam kết SLA** và **có thể đổi cấu trúc hoặc chặn bất cứ lúc nào**. Chưa kiểm chứng trong giờ giao dịch thực (9:00–15:00) và với cổ phiếu sàn HNX/UPCOM.
- **`VnstockProvider` (chưa kiểm chứng):** gói `vnstock` hiện bị gỡ khỏi PyPI (HTTP 404, 21/12/2026) và chuyển sang kho riêng `vnstocks.com/api/packages`. Không đặt làm mặc định ngầm; chỉ giữ mã dự phòng có đánh dấu `vnstock (chua kiem chung)`.

### Cách bật dữ liệu thật (`ssi`)
Đặt biến môi trường trong `zdesk.config.json` (mục `z-stock-thi-truong.env`) hoặc trong PowerShell trước khi chạy bộ theo dõi:
```json
"env": {
  "ZSTOCK_PROVIDER": "ssi"
}
```

SQLite nằm ở `%LOCALAPPDATA%\z-stock\zstock.db` (đổi bằng `ZSTOCK_DB`). Giá vốn là bình quân gia quyền, chưa tính phí và thuế.

## Báo giá chạm ngưỡng
`python -m zstock.theo_doi` (không dùng AI) so giá với cảnh báo, chạm thì gọi `zdesk notify --nguon z-stock`. Báo một lần mỗi lần chạm, lên đạn lại khi giá quay về. `scripts/cai_task_scheduler.ps1` cài Task Scheduler (5 phút một lần, 9:00–15:00, thứ Hai–thứ Sáu); bạn chạy tay.
**Phụ thuộc Phần A:** `zdesk notify` thuộc repo ai-petserve, chưa có. Đến lúc đó tin xếp vào `notify_outbox.jsonl` và tự gửi lại ở lần chạy sau khi lệnh có mặt. Giới hạn 6 tin/giờ, gộp tin trùng và giờ yên lặng do Z Desk xử lý.

## Chạy thử
```bash
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]" && .venv/Scripts/python -m pytest
```
Chạy kèm kiểm thử live (gọi thật SSI iBoard + Vietcap IQ):
```powershell
$env:ZSTOCK_LIVE = "1"; .venv\Scripts\python -m pytest
```
