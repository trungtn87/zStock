# Z Stock

MCP chứng khoán chạy trên PC cho Z Desk. Phần B của phiếu "MCP trên PC để Z gọi và báo cho bạn".

**Luật cứng:** không đặt lệnh mua bán, không nối tài khoản công ty chứng khoán, không chuyển tiền. Chỉ đọc giá, ghi lại giao dịch bạn tự nhập, và báo.

## Hai server (stdio)
| Server | Công cụ | Ghi chú |
|---|---|---|
| `z-stock-thi-truong` | `gia_hien_tai`, `lich_su_gia`, `chi_bao`, `chi_so_tai_chinh`, `loc_vn100` | Công khai, chỉ đọc. Gemini dùng được. |
| `z-stock-danh-muc` | `xem_danh_muc`, `lai_lo`, `xem_canh_bao` (đọc); `ghi_giao_dich`, `dat_canh_bao`, `xoa_canh_bao` (ghi) | Riêng tư, khai `private: true` (chỉ Claude). Ba công cụ ghi phải ghi tên vào `allowWriteTools` (đã có trong mẫu); AI gọi được nhưng chờ bạn bấm Cho chạy. |

Khai vào `servers` của `zdesk.config.json`: xem `zdesk.servers.example.json`.

## Dữ liệu
Giai đoạn 1 dùng **dữ liệu giả** (`ZSTOCK_PROVIDER=fake`, mặc định), vì `vnstock` đang bị PyPI gỡ/cách ly (kiểm tra ngày 21/12/2026: `https://pypi.org/pypi/vnstock/json` trả 404). Mọi kết quả có trường `nguon` ghi rõ giả hay thật; rổ "VN100" tạm là 30 mã khi chạy `fake`.

`VnstockProvider` trong [src/zstock/data.py](src/zstock/data.py) đã được chuẩn bị sẵn theo API mới của `vnstock` (`Market`, `Fundamental`, `Reference`) và có kiểm thử bằng dữ liệu ghi sẵn ở `tests/test_vnstock_provider.py`.

### Cách chuyển sang `vnstock` khi PyPI mở lại gói
1. Cài thêm gói tùy chọn:
   ```bash
   .venv\Scripts\pip install -e ".[vnstock]"
   ```
2. Đặt biến môi trường trong `zdesk.config.json` (mục `z-stock-thi-truong.env`) hoặc trong PowerShell trước khi chạy bộ theo dõi:
   ```json
   "env": {
     "ZSTOCK_PROVIDER": "vnstock",
     "ZSTOCK_VNSTOCK_SOURCE": "ssi"
   }
   ```
   (Mặc định `ZSTOCK_VNSTOCK_SOURCE` là `ssi`; có thể đổi theo nguồn `vnstock` hỗ trợ.)
3. Chạy lại `.venv\Scripts\python -m pytest` và `zdesk check` để xác nhận kết quả có `"nguon": "vnstock"`. Nếu phiên bản mới trên PyPI đổi tên cột, chỉ cần chỉnh danh sách khóa cột trong `_chuyen_...` / `chi_so_tai_chinh` của `VnstockProvider`.

SQLite nằm ở `%LOCALAPPDATA%\z-stock\zstock.db` (đổi bằng `ZSTOCK_DB`). Giá vốn là bình quân gia quyền, chưa tính phí và thuế.

## Báo giá chạm ngưỡng
`python -m zstock.theo_doi` (không dùng AI) so giá với cảnh báo, chạm thì gọi `zdesk notify --nguon z-stock`. Báo một lần mỗi lần chạm, lên đạn lại khi giá quay về. `scripts/cai_task_scheduler.ps1` cài Task Scheduler (5 phút một lần, 9:00–15:00, thứ Hai–thứ Sáu); bạn chạy tay.
**Phụ thuộc Phần A:** `zdesk notify` thuộc repo ai-petserve, chưa có. Đến lúc đó tin xếp vào `notify_outbox.jsonl` và tự gửi lại ở lần chạy sau khi lệnh có mặt. Giới hạn 6 tin/giờ, gộp tin trùng và giờ yên lặng do Z Desk xử lý.

## Chạy thử
```bash
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]" && .venv/Scripts/python -m pytest
```
