# Nghiên cứu quy tắc cảnh báo cho Z Stock

> Các nhóm S, B, G bên dưới là phương án nghiên cứu. Xem [quy tắc vòng đời đang dùng](#quy-tắc-vòng-đời-đang-dùng) để đối chiếu với bộ canh giá.
>
> **Nguyên tắc bắt buộc:** Mọi thông báo do Z Stock phát ra đều phải kèm dòng:
> **"tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."**
> Tài liệu này chỉ trình bày lựa chọn kèm bằng chứng số liệu để Owner chốt; **không** khuyên mã cụ thể, **không** xếp hạng "nên mua mã nào", **không** hứa sinh lời.

---

## 0. Dữ liệu hiện có & phần còn thiếu

| Nguồn | Trường đang có trong `SsiProvider` | Cache hiện tại | Ghi chú |
|---|---|---|---|
| **SSI iBoard** (`/stock/{MA}`, `/charts/history`, `/stock/group/VN100`) | Giá hiện tại (`gia`, `thay_doi_pct`, `khoi_luong`), lịch sử OHLCV (~251–272 nến ngày, đã nhân `1000` về VND), danh sách 100 mã VN100 kèm `companyNameVi`/`companyNameEn` | Giá: 60s · Lịch sử & VN100: 1 ngày | Dự phòng VNDirect `dchart-api` cho giá & lịch sử |
| **Vietcap IQ** (`/company/{MA}/statistics-financial`) | `pe`, `pb`, `roe_pct`, `roa_pct`, `von_hoa`, `ky_bao_cao` | 7 ngày · `Crawl-delay` tối thiểu **10 giây**/lần gọi | Quét nguội đủ 100 mã mất ~16,5 phút |

**Dữ liệu chưa có trong Z Stock:**
- Tăng trưởng doanh thu & lợi nhuận (`tang_truong_doanh_thu_pct`, `tang_truong_loi_nhuan_pct`) đang trả `None`.
- Trường **phân ngành chuẩn (ICB/GICS)** chưa có trong phản hồi `/stock/group/VN100`. Trong thử nghiệm nghiên cứu này, nhóm **Ngân hàng** (18/100 mã) và **Chứng khoán** (12/100 mã) được phân biệt bằng từ khoá trong tên công ty (tách `CTS`, `VPX` sang nhóm Chứng khoán thay vì xếp nhầm vào Ngân hàng). Khi viết code thật nếu dùng lọc theo ngành nên có bảng ánh xạ ngành chuẩn.
- Vietcap IQ thực tế có trả thêm một số trường khác (ví dụ `dividendYield`, `debtToEquity`, `currentRatio`, `netInterestMargin`, `npl`…), nhưng `SsiProvider.chi_so_tai_chinh` hiện chưa đưa ra ngoài.
- Dữ liệu lịch sử SSI hiện lấy được khoảng ~1 năm (251–272 phiên), chưa đủ kiểm chứng xuyên chu kỳ 3–5 năm.

---

## 1. Quy tắc "cân nhắc bán" (Owner đã chốt khung)

**Khung bắt buộc của Owner:**
Chỉ phát tín hiệu **"cân nhắc bán"** khi đồng thời thoả:
1. **Đang có lãi:** `gia_hien_tai > gia_von_binh_quan` (tính từ SQLite `zstock.db`; lưu ý giá vốn hiện chưa cộng phí mua và thuế bán ~0,25–0,4% cả vòng — nên cân nhắc đệm tối thiểu `gia_hien_tai > gia_von_binh_quan * 1.005` để tránh báo "có lãi" khi thực tế hoà vốn/lỗ sau phí).
2. **Gặp cản kỹ thuật** (một trong các cách định nghĩa bên dưới).

**Không bao giờ** báo "cân nhắc bán" khi `gia_hien_tai <= gia_von_binh_quan`.

### 1.1. Các cách định nghĩa "cản kỹ thuật" tính được bằng máy

| Mã | Cách định nghĩa | Công thức & tham số gợi ý | Điểm mạnh | Điểm yếu / Tín hiệu giả |
|---|---|---|---|---|
| **S1** | **Đỉnh cũ gần nhất (Swing High / Fractal Pivot)** | Điểm `i` là swing high nếu `high[i] >= high[j]` với `j ∈ [i-L, i-1]` và `high[i] > high[j]` với `j ∈ [i+1, i+R]` (mặc định `L=5, R=5`). Chỉ dùng đỉnh **đã xác nhận** (`i + R <= t`) trong cửa sổ `120` phiên gần nhất, lấy mức `R_lvl` gần giá hiện tại nhất sao cho `R_lvl >= close[t] * 0.97`. | Bám sát vùng cung tâm lý thực tế; không bị look-ahead bias; dễ giải thích trong thông báo ("gần đỉnh cũ ngày X"). | Khi cổ phiếu vượt đỉnh mạnh (breakout), tín hiệu hay báo sớm. Số tín hiệu nhiều nếu cửa sổ ngắn. |
| **S2** | **Dải Bollinger trên (BB Upper)** | `mid = SMA(close, 20)`, `upper = mid + 2 * StdDev(close, 20)`. Có thể ghép thêm bộ lọc `RSI(14) >= 70` (biến thể **S2b**) để chỉ báo khi quá mua mạnh. | Rất dễ tính, tự co giãn theo biến động từng mã; ít tín hiệu hơn S1. | Trong xu hướng tăng mạnh ("bám dải trên"), giá có thể chạy dọc BB Upper nhiều phiên liên tiếp khiến bán non. |
| **S3** | **Đường MA dài (MA200 / MA50)** | Khi giá đang hồi từ dưới lên (`close[t-5] < MA200 * 0.97`) và tiến sát `MA200` (`high[t] >= MA200 * 0.98`, `close[t] <= MA200 * 1.01`). | Mốc tâm lý phổ biến với cả tổ chức lẫn cá nhân; tín hiệu hiếm nhưng rõ. | Hiếm khi trùng với điều kiện **"đang có lãi"** (chỉ xảy ra khi mua bắt đáy dưới MA200 rồi hồi lên). |
| **S4** | **Vùng giá khối lượng dày (Volume Profile / POC)** | Chia khoảng giá `[min(close), max(close)]` trong `60` phiên gần nhất thành `20` ô (bins), cộng dồn `khoi_luong` vào ô chứa giá đóng cửa. Tâm ô có khối lượng lớn nhất là `POC`. Coi là cản khi giá hồi từ dưới lên (`close[t-3] < POC * 0.98`) và chạm vùng `POC * 0.985`. | Phản ánh trực tiếp vùng kẹt hàng thực tế theo thanh khoản. | Nhạy với tham số số ô (`bins`) và cửa sổ `N`; có thể tạo cản yếu nếu cổ phiếu đi ngang dài. |
| *(Tham khảo)* | **Fibonacci Retracement (38,2% / 50% / 61,8%)** | Cần chọn cặp `(đỉnh, đáy)` chính của một nhịp giảm rồi tính `L + r * (H - L)`. | Phổ biến với người giao dịch tay. | **Chưa đưa vào backtest** vì việc chọn "đỉnh/đáy chính" tự động rất nhạy với tham số và dễ sinh ra nhiều mốc chồng chéo. |

### 1.2. Định nghĩa "gặp cản" (3 mức độ nhạy)

Với mức cản `R`:
1. **Chạm (Touch):** `high[t] >= R`. Nhạy nhất, nhưng dính nhiều râu nến giả trong phiên hoặc nhịp breakout thật.
2. **Tiệm cận trong x% (Near zone):** `high[t] >= R * (1 - x)` và `close[t] >= R * (1 - x - 0.01)` (thường `x = 2%`). Không bị lỡ khi giá quay đầu trước cản 1–2%, nhưng phát tín hiệu dày nhất.
3. **Bị từ chối (Rejection candle):** Giá chạm vùng cản (`high[t] >= R * (1 - x)`) **và** đóng cửa dưới cản (`close[t] < R`) **và** nến từ chối: râu trên dài (`high - max(open, close) >= max(1.5 * |close - open|, 0.35 * (high - low))`) hoặc nến đỏ đóng ở 40% dưới biên độ (`close < open` và `(close - low)/(high - low) <= 0.4`). Giảm nhiễu khi giá đang breakout mạnh.

> **Nhận xét từ backtest mục 4:** Với Swing High (`S1`), thêm điều kiện nến từ chối (`S1c`) giảm **xuống còn** `3.349` tín hiệu thô (giảm gần một nửa so với `S1a` `6.454` và gần `2/3` so với `S1b` `9.038`), trước khi áp cooldown. Với BB Upper, kết quả tách biến ở Mục 4.2 cho thấy **chính điều kiện nến từ chối** (`S2c0` vs `S2a`) kéo tỷ lệ sai sau 5 phiên từ `40,8%` xuống `36,7%` và sau 20 phiên từ `33,7%` xuống `28,8%` — trong khi thêm riêng proxy `> MA50` (`S2a*` vs `S2a`) hầu như không làm đổi kết quả.

---

## 2. Quy tắc "cổ phiếu tốt" *(tham khảo — Owner đã chốt BỎ quét VN100 theo lịch)*

> **Cập nhật quyết định của Owner:** **Tắt hẳn quét VN100 định kỳ.** Danh sách mã được theo dõi do Owner tự quản (bảng `theo_doi` và danh mục nắm giữ). Phần dưới giữ lại làm số liệu tham khảo khi tự đối chiếu các mã.

Thử nghiệm trực tiếp trên **100/100 mã VN100** với dữ liệu thật lấy ngày `2026-12-21` (100 mã có đủ chỉ số Vietcap IQ, 100 mã có `>= 251` nến SSI, **0 lỗi**).

### 2.1. Bằng chứng thiên lệch ngành (Ngân hàng vs Chứng khoán vs Còn lại)

> *Đã sửa lỗi phân loại từ khoá ở bản nháp đầu: `CTS` (Chứng khoán Ngân hàng Công Thương) và `VPX` (Chứng khoán VPBank) đã được tách đúng sang nhóm Chứng khoán.*

| Nhóm | Số mã | `PE` trung vị | `PB` trung vị | `ROE` trung vị | `ROA` trung vị |
|---|---:|---:|---:|---:|---:|
| **Ngân hàng** | **18** | **6,88** | **1,12** | **16,86%** | **1,47%** |
| **Chứng khoán** | **12** | **14,52** | **1,36** | **8,66%** | **3,98%** |
| **Còn lại (phi NH/CK)** | **70** | **9,91** | **1,25** | **14,36%** | **5,55%** |

**Kết luận quan trọng:** Nếu áp chung ngưỡng `ROA >= 5%` mà không tách ngành, **toàn bộ 18/18 ngân hàng và 12/12 công ty chứng khoán bị loại** do đặc thù đòn bẩy tài chính (ROA trung vị lần lượt chỉ 1,47% và 3,98%). Ngược lại, nếu chỉ lọc `PE <= 12` và `PB <= 1.5`, nhóm ngân hàng chiếm 13/45 mã (28,9% danh sách dù chỉ chiếm 18% VN100).

### 2.2. Bốn hướng sàng lọc và số mã thoả thực tế trên VN100

> Không nêu tên mã cụ thể và không xếp hạng "nên mua". Bảng dưới chỉ để thấy quy tắc **quá lỏng** hay **quá chặt**.

| Hướng | Tiêu chí thử nghiệm | Tổng mã thoả / 100 | Ngân hàng | Chứng khoán | Khác | Nhận xét độ lỏng/chặt & thiên lệch |
|---|---|---:|---:|---:|---:|---|
| **G1a — Định giá chặt** | `0 < PE <= 12` **và** `0 < PB <= 1.5` | **45** | 13 | 3 | 29 | Khá lỏng ở giai đoạn thị trường giảm; thiên về ngân hàng/BĐS/thép. |
| **G1b — Định giá vừa** | `0 < PE <= 15` **và** `0 < PB <= 2.0` | **61** | — | — | — | Quá lỏng (hơn nửa rổ VN100), khó làm danh sách theo dõi. |
| **G2a — Hiệu quả (không tách ngành)** | `ROE >= 15%` **và** `ROA >= 5%` | **28** | **0** | **0** | 28 | Loại sạch toàn bộ **18/18 NH** và **12/12 CK** do thiên lệch đòn bẩy. |
| **G2b — Hiệu quả (tách ngành NH)** | `ROE >= 15%` **và** (Ngân hàng *hoặc* `ROA >= 5%`) | **41** | 13 | 0 | 28 | Công bằng hơn với NH, nhưng CK vẫn không đạt `ROA >= 5%`. |
| **G3 — Kỹ thuật / Xu hướng** | `Close > MA50 > MA200`, `RSI(14) ∈ [45, 70]`, `GTGD TB 20p >= 10 tỷ` | **5** | — | — | — | Rất chặt trong giai đoạn thị trường giảm (chỉ `12` mã `Close > MA50`, `10` mã `Close > MA200`). |
| **G1+G2 (không tách ngành)** | `0 < PE <= 15`, `0 < PB <= 2.5`, `ROE >= 15%`, `ROA >= 5%` | **21** | **0** | **0** | 21 | Vừa phải để theo dõi, nhưng bỏ sót toàn bộ NH/CK. |
| **G1+G2 (tách ngành NH)** | Như trên nhưng miễn điều kiện `ROA >= 5%` cho Ngân hàng | **34** | 13 | 0 | 21 | Rộng hơn; có thể thu gọn nếu nâng ngưỡng `ROE` hoặc thêm lọc xu hướng. |
| **G4a — Kết hợp vừa** | `G1+G2 (tách ngành NH)` **+** `Close > MA50` *(hoặc `> MA200`)* | **1** | 0 | 0 | 1 | Quá chặt khi thị trường suy yếu. |
| **G4b — Kết hợp chặt** | `G1+G2 (tách ngành NH)` **+** `G3` (`Close > MA50 > MA200`…) | **0** | 0 | 0 | 0 | Không ra mã nào ở thời điểm hiện tại. |

**Cảnh báo chung cho mọi hướng cơ bản:**
- Chưa có dữ liệu **tăng trưởng doanh thu/lợi nhuận**, nên không phân biệt được cổ phiếu "rẻ vì tốt bị bán tháo" với "rẻ vì lợi nhuận đang suy giảm" (value trap).
- Chỉ số `pe`, `pb`, `roe`, `roa` là dữ liệu quá khứ (TTM), không phản ánh rủi ro pháp lý, pha loãng, hoặc chu kỳ ngành sắp đảo chiều.

---

## 3. Quy tắc "cân nhắc mua thêm" (cần Owner chọn hướng)

Khung gợi ý chỉ áp dụng cho **các mã đang nằm trong danh mục của Owner** (đã có `gia_von_binh_quan`).

| Mã | Hướng tiếp cận | Công thức máy tính được | Rủi ro "bắt dao rơi" |
|---|---|---|---|
| **B1** | **Về vùng hỗ trợ kỹ thuật** | `B1a` (thô): `low[t] <= SL * 1.02` và `close[t] >= SL * 0.98` (với `SL` là Swing Low gần nhất đã xác nhận).<br>`B1b` (lọc xu hướng + xác nhận): thêm `close[t] > MA200`, `close[t] >= open[t]`, `close[t] > close[t-1]`.<br>`B1c` (kéo về MA50): `MA50 > MA200`, `low[t] <= MA50 * 1.02`, `close[t] >= MA50 * 0.98`, nến xanh. | `B1a` rất dễ bắt dao rơi khi hỗ trợ bị phá vỡ trong xu hướng giảm. `B1b/B1c` giảm mạnh tần suất nhưng vẫn chịu rủi ro khi xu hướng chung đảo chiều. |
| **B2** | **Giảm X% so với giá vốn (hoặc đỉnh 60 phiên)** | `B2a` (thô): giảm `>= 10%` so với giá vốn / đỉnh 60 phiên.<br>`B2b` (có xác nhận): giảm `>= 10%` **+** cơ bản còn đạt tiêu chí (ví dụ `ROE >= 15%`) **+** chững đà rơi (`close[t] > close[t-1]`, nến xanh, `RSI(14)` tăng lên từ `< 40`). | `B2a` báo liên tục suốt cả nhịp rơi. `B2b` buộc giá phải có ít nhất một phiên phản ứng tăng trước khi báo. |
| **B3** | **Quá bán kỹ thuật (Mean Reversion)** | `B3a` (thô): `close[t] <= BB_Lower(20, 2)` **và** `RSI(14) <= 30`.<br>`B3b` (có xác nhận): `RSI(14)[t-1] < 30` cắt lên `RSI(14)[t] >= 30` **và** `close[t] > close[t-1]`. | `B3a` có thể rơi tiếp nhiều phiên khi cổ phiếu bị giải chấp. `B3b` chờ động lượng quá bán đảo chiều rõ ràng mới báo. |

### Bốn lớp bảo vệ chống "bắt dao rơi" (đề xuất ghép vào B1/B2/B3)
1. **Chờ tín hiệu chững đà rơi / xác nhận:** không báo ở nến đỏ xuyên đáy; yêu cầu tối thiểu `close[t] > close[t-1]` và `close[t] >= open[t]`, hoặc `RSI(14)` cắt lên khỏi vùng quá bán (`< 30 → >= 30`).
2. **Kiểm tra lại cơ bản (chỉ số Vietcap cache 7 ngày):** không báo mua thêm nếu chỉ số cơ bản đã xấu đi dưới ngưỡng Owner chọn (ví dụ `ROE` tụt xuống dưới 10% hoặc `PE <= 0`).
3. **Giới hạn tần suất mua thêm (DCA guard):** giữa hai lần báo mua thêm cùng một mã cách nhau tối thiểu `N` phiên (ví dụ 10–15 phiên) hoặc mức giá thấp hơn ít nhất `X%` so với lần báo trước, kèm giới hạn tối đa số lần cảnh báo mua thêm cho một nhịp giảm.
4. **Cảnh báo trạng thái thị trường:** ghi rõ trong thông báo khi mã đang nằm dưới `MA200` (`"xu hướng dài hạn đang giảm — rủi ro bắt dao rơi cao"`).

---

## 4. Kiểm chứng (Backtest mô tả trên lịch sử ~1 năm VN100)

- **Dữ liệu:** 100 mã VN100 từ SSI iBoard, giai đoạn `2025-11-16 → 2026-12-21` (**272 phiên trung vị**, thấp nhất 251 phiên).
- **Quy ước:**
  - `cooldown = 10` phiên giao dịch cho mỗi mã (riêng `G3` dùng `cooldown = 20` phiên) để tránh đếm trùng một sóng.
  - **Tỷ lệ "sai":**
    - Quy tắc **Bán / Cản (`S*`)**: "sai" nếu sau `N` phiên **giá tăng** (`ret > 0`).
    - Quy tắc **Mua thêm / Xu hướng (`B*`, `G3`)**: "sai" nếu sau `N` phiên **giá giảm** (`ret < 0`).
  - **Chưa có giá vốn thật từng cá nhân**, nên `S1c*` và `S2c` dùng **proxy đang có lãi** (`close > MA50`).

### 4.1. Bối cảnh thị trường & Baseline không điều kiện (RẤT QUAN TRỌNG)

Trong giai đoạn `2025-11-16 → 2026-12-21`, rổ VN100 **giảm mạnh**:
- Lợi suất trung bình tỷ trọng đều (equal-weight) cả kỳ: **-18,14%** (trung vị **-19,57%**, chỉ **16,0%** số mã tăng giá).
- **Baseline không điều kiện** (chọn ngẫu nhiên bất kỳ mã, bất kỳ phiên nào sau phiên 60):

| Kỳ hạn | Số quan sát | Trung bình | Trung vị | P25 – P75 | Tỷ lệ giảm (`ret < 0`) |
|---|---:|---:|---:|---:|---:|
| **5 phiên** | 20.656 | **-0,51%** | -0,66% | -3,10% → +1,83% | 56,2% |
| **10 phiên** | 20.156 | **-1,07%** | -1,11% | -4,67% → +2,24% | 58,4% |
| **20 phiên** | 19.156 | **-1,93%** | -2,17% | -6,87% → +2,89% | 61,8% |

> **Cảnh báo đọc số:** Vì thị trường chung giảm trung bình `-1,93%` mỗi 20 phiên, mọi quy tắc **Bán** đều sẽ trông có vẻ "đúng nhiều", còn mọi quy tắc **Mua theo xu hướng** sẽ trông có vẻ "sai nhiều". Cần luôn so sánh **chênh lệch so với baseline**, không nhìn con số tuyệt đối.

### 4.2. Kết quả backtest — Quy tắc Bán / Cản kỹ thuật (`S*`)

| Quy tắc | Tín hiệu *(TB/mã)* | 5p TB *(trung vị)* | 5p P25–P75 | 5p sai | 10p TB *(trung vị)* | 10p sai | 20p TB *(trung vị)* | 20p P25–P75 | 20p sai |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline** | — | -0,51% *(-0,66%)* | -3,10 → +1,83 | 43,8%* | -1,07% *(-1,11%)* | 41,6%* | -1,93% *(-2,17%)* | -6,87 → +2,89 | 38,2%* |
| **S1a:** Swing High chạm | 1.045 *(10,45)* | -0,16% *(-0,52%)* | -2,81 → +2,17 | 42,9% | -1,14% *(-1,41%)* | 37,7% | -2,42% *(-2,72%)* | -7,32 → +2,40 | 34,9% |
| **S1b:** Swing High tiệm cận 2% | 1.276 *(12,76)* | -0,18% *(-0,42%)* | -2,78 → +1,93 | 43,2% | -1,07% *(-1,18%)* | 39,0% | -2,42% *(-2,58%)* | -7,37 → +2,23 | 34,7% |
| **S1c:** Swing High 2% + nến từ chối | 1.028 *(10,28)* | -0,36% *(-0,64%)* | -2,85 → +1,92 | 40,9% | -1,07% *(-1,48%)* | 38,0% | -2,26% *(-2,47%)* | -7,04 → +2,29 | 35,4% |
| **S1c\*:** S1c + proxy lãi `> MA50` | 552 *(5,52)* | -0,39% *(-0,62%)* | -2,95 → +1,60 | 40,8% | -1,07% *(-1,52%)* | 38,1% | -2,57% *(-2,97%)* | -7,45 → +1,76 | 33,1% |
| **S2a:** BB Upper (20,2) *(không `>MA50`)* | 347 *(3,47)* | -0,39% *(-0,82%)* | -3,65 → +2,20 | 40,8% | -1,24% *(-1,87%)* | 36,4% | -2,97% *(-2,89%)* | -8,52 → +2,65 | 33,7% |
| **S2a\*:** BB Upper + proxy lãi `> MA50` | 314 *(3,14)* | -0,33% *(-0,85%)* | -3,17 → +2,24 | 40,5% | -1,15% *(-1,75%)* | 35,6% | -3,07% *(-3,46%)* | -8,58 → +2,46 | 33,1% |
| **S2b:** BB Upper + `RSI >= 70` | 108 *(1,08)* | -0,53% *(-0,86%)* | -3,53 → +2,65 | 40,7% | -1,34% *(-1,56%)* | 34,6% | **-4,11%** *(-4,00%)* | -8,88 → +2,33 | **29,1%** |
| **S2c0:** BB Upper + từ chối *(không `>MA50`)* | 465 *(4,65)* | **-0,80%** *(-1,00%)* | -3,37 → +1,44 | 36,7% | -1,39% *(-1,75%)* | 37,8% | -3,45% *(-3,79%)* | -8,87 → +1,33 | 28,8% |
| **S2c:** BB Upper + từ chối + `> MA50` | 362 *(3,62)* | -0,74% *(-0,97%)* | -3,54 → +1,49 | **35,8%** | -1,46% *(-1,49%)* | 38,2% | -3,46% *(-3,79%)* | -8,62 → +0,92 | **27,6%** |
| **S3:** Hồi lên MA200 từ dưới | 80 *(0,80)* | **-0,84%** *(-0,98%)* | -2,95 → +0,60 | **35,1%** | -1,35% *(-1,73%)* | 36,8% | -2,81% *(-3,46%)* | -6,17 → -0,12 | **23,0%** |
| **S4:** Volume Profile POC + từ chối | 420 *(4,20)* | -0,16% *(-0,37%)* | -2,75 → +1,99 | 43,1% | -0,97% *(-1,56%)* | 35,5% | -2,32% *(-3,30%)* | -7,91 → +2,22 | 35,2% |

*\*Ở dòng Baseline của bảng Bán, cột "sai" được đổi sang tỷ lệ tăng (`ret > 0`, tức `100% - tỷ lệ giảm`) để so trực tiếp với các quy tắc bán.*

**Nhận xét chính:**
- **Tách biến `S2a` / `S2c`:** So `S2a` với `S2a*` (chỉ thêm `> MA50`), tỷ lệ sai và trung bình hầu như không đổi (5p: 40,8% → 40,5%; 20p: 33,7% → 33,1%). Ngược lại, so `S2a` với `S2c0` (chỉ thêm **nến từ chối**), trung bình 5p giảm từ `-0,39%` xuống `-0,80%` và tỷ lệ sai 20p giảm từ `33,7%` xuống `28,8%`. Tương tự, `S2c` so với `S2c0` hầu như không đổi. Điều này cho thấy **nến từ chối mới là yếu tố chính tạo khác biệt**, không phải bộ lọc `> MA50`.
- **S2b** (`BB Upper + RSI >= 70`) và **S2c/S2c0** cho mức giảm mạnh hơn baseline rõ rệt ở khung 20 phiên (`-4,11%` và `-3,45%` / `-3,46%` so với baseline `-1,93%`), đồng thời tần suất hợp lý (`1,08–4,65` lần/mã/năm). Phân bố ngày tín hiệu tương đối phân tán: `S2b` có 108 tín hiệu / 75 ngày (top 5 ngày chiếm **16,7%**); `S2c` có 362 tín hiệu / 141 ngày (top 5 ngày chiếm **12,4%**).
- **S3** (`Hồi lên MA200 từ dưới`) có tỷ lệ sai 20 phiên thấp nhất (`23,0%`), nhưng rất hiếm (`0,80` lần/mã/năm) và ít khi thoả điều kiện đang có lãi.
- **S1** (`Swing High`) phát tín hiệu khá dày (`5,5–12,8` lần/mã/năm) và chênh lệch so với baseline ở khung 5–10 phiên không lớn, nhưng dễ hiểu nhất với người dùng khi hiển thị kèm mức giá đỉnh cũ cụ thể.

### 4.3. Kết quả backtest — Quy tắc Mua thêm / Xu hướng (`B*`, `G3`)

| Quy tắc | Tín hiệu *(TB/mã)* | 5p TB *(trung vị)* | 5p P25–P75 | 5p sai | 10p TB *(trung vị)* | 10p sai | 20p TB *(trung vị)* | 20p P25–P75 | 20p sai |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline** | — | -0,51% *(-0,66%)* | -3,10 → +1,83 | 56,2% | -1,07% *(-1,11%)* | 58,4% | -1,93% *(-2,17%)* | -6,87 → +2,89 | 61,8% |
| **B1a:** Swing Low tiệm cận 2% (thô) | 1.714 *(17,14)* | -0,39% *(-0,60%)* | -3,01 → +1,70 | 56,3% | -1,01% *(-1,14%)* | 59,0% | -1,88% *(-2,21%)* | -6,63 → +2,53 | 62,4% |
| **B1b:** Swing Low + `>MA200` + nến xanh | 107 *(1,07)* | -1,03% *(-0,83%)* | -3,04 → +0,96 | 61,5% | -1,72% *(-1,58%)* | 62,0% | -2,47% *(-4,07%)* | -6,72 → +2,24 | 69,0% |
| **B1c:** Kéo về MA50 (`MA50>MA200`) | 82 *(0,82)* | -0,98% *(-0,72%)* | -2,86 → +1,08 | 59,0% | -1,39% *(-0,69%)* | 57,9% | -3,00% *(-2,40%)* | -7,31 → +0,88 | 65,6% |
| **B2a:** Giảm `>=10%` đỉnh 60p (thô) | 1.576 *(15,76)* | -0,43% *(-0,58%)* | -3,32 → +2,33 | 54,3% | -0,86% *(-0,89%)* | 55,5% | -1,69% *(-1,71%)* | -6,64 → +3,42 | 59,2% |
| **B2b:** Giảm `>=10%` + RSI quay lên + xanh | 820 *(8,20)* | **+0,27%** *(+0,15%)* | -2,56 → +2,95 | **46,5%** | -0,45% *(-0,70%)* | 54,1% | -0,69% *(-1,19%)* | -5,72 → +4,57 | 55,6% |
| **B3a:** BB Lower + `RSI<=30` (thô) | 260 *(2,60)* | -0,70% *(-0,34%)* | -3,93 → +2,69 | 53,4% | -0,57% *(+0,29%)* | 47,8% | +0,47% *(+0,63%)* | -3,96 → +5,39 | 45,0% |
| **B3b:** `RSI` cắt lên 30 + đóng tăng | 298 *(2,98)* | **+0,68%** *(+0,59%)* | -2,23 → +3,19 | **41,1%** | **+0,46%** *(+0,29%)* | **47,2%** | **+1,75%** *(+1,27%)* | -3,67 → +6,67 | **41,4%** |
| **G3:** Vào xu hướng tăng (cd=20) | 27 *(0,27)* | -0,82% *(-0,56%)* | -2,83 → +1,68 | 51,9% | -1,10% *(-0,15%)* | 50,0% | -3,31% *(-4,06%)* | -6,63 → +0,63 | 69,6% |

**Nhận xét chính:**
- Các quy tắc mua thêm thô (`B1a`, `B2a`) gần như **không khác baseline** và phát tín hiệu quá dày (`15–17` lần/mã/năm).
- **Thêm xác nhận chững đà rơi tạo khác biệt rõ rệt:**
  - `B2b` tốt hơn `B2a` ở cả 5/10/20 phiên (`+0,27%` vs `-0,43%` sau 5 phiên; tỷ lệ sai giảm từ `54,3%` xuống `46,5%`).
  - `B3b` (`RSI` cắt lên 30 + đóng cửa tăng) là quy tắc mua thêm duy nhất trong kỳ cho lợi suất **dương ở cả 3 khung** (`+0,68% / +0,46% / +1,75%`). **Cảnh báo độ tin cậy:** `B3b` **tập trung mạnh vào vài ngày hồi chung của thị trường** — `298` tín hiệu nằm trên `94` ngày khác nhau, nhưng riêng **5 ngày dày nhất chiếm tới 28,9%** tổng số tín hiệu (`2026-07-30`: 21 mã, `2026-03-10`: 19 mã, `2026-03-11`: 19 mã). Do tương quan chéo cao giữa các mã cùng ngày, số mẫu độc lập thực tế nhỏ hơn nhiều so với 298 — **kết quả dương của `B3b` chưa đáng tin** và cần kiểm chứng lại trên dữ liệu dài hạn (`feat/backtest`).
- **Lưu ý riêng về `B2b`:** Trong backtest 1 năm này, `B2b` **chưa kiểm chứng điều kiện cơ bản** (`ROE >= 15%`) vì Vietcap hiện chỉ trả số liệu mới nhất (áp ngược vào lịch sử sẽ bị look-ahead bias); đồng thời đo drawdown từ **đỉnh 60 phiên** thay cho giá vốn cá nhân.
- Trong thị trường giảm, các quy tắc đi theo xu hướng (`B1b`, `B1c`, `G3`) cho kết quả kém hơn baseline vì nhiều nhịp hồi rồi gãy lại. Đây là lý do **chỉ 1 năm thị trường giảm** không đủ để bác bỏ xu hướng — trong năm uptrend kết quả có thể đảo ngược hoàn toàn.

### 4.4. Giới hạn của kiểm chứng
1. **Chỉ ~1 năm dữ liệu (1 giai đoạn thị trường duy nhất — downtrend):** EW VN100 giảm `-18,14%`. Hiệu quả của quy tắc xu hướng (`G3`, `B1b`, `B1c`) bị thiệt và quy tắc đảo chiều quá bán (`B3b`) hay cản (`S2b/S2c`) có lợi thế ngắn hạn.
2. **Chưa tính phí & thuế:** Giao dịch cổ phiếu Việt Nam thường tốn khoảng ~0,15–0,25% phí mua, ~0,15–0,25% phí bán, và **0,1% thuế TNCN khi bán** (~0,4–0,6%/vòng) + trượt giá. Với mức trung bình `+0,46%` đến `+0,68%` ở khung 5–10 phiên của `B3b`, lợi thế sau phí thuế gần như không đáng kể nếu lướt ngắn.
3. **Survivorship bias:** Backtest dùng rổ VN100 hiện tại, không phản ánh các mã đã bị loại ra khỏi rổ trong năm.
4. **Dữ liệu nến ngày (EOD):** Chưa mô phỏng diễn biến chạm rồi rút râu trong phiên 9:00–14:45.
5. **Proxy giá vốn ở `S1c*`/`S2c`:** Dùng `close > MA50` thay cho giá vốn thật trong danh mục.

---

## 5. Chống báo spam & giới hạn 6 thông báo/giờ trên Discord

Web cục bộ hiển thị nhật ký cảnh báo tại `/thong-bao`. Discord gửi tối đa **6 tin trong một giờ**. Khi chưa cấu hình webhook, gặp lỗi hoặc chạm trần, tin được xếp hàng. Tin gửi lại ghi rõ giờ phát sinh. Tin quá 24 giờ hoặc thiếu thời điểm phát sinh được ghi nhật ký là **quá hạn, không gửi** và bỏ khỏi hàng chờ.

**Quyết định đã chốt của Owner (Câu 5):**
1. **Chỉ báo khi tín hiệu *xuất hiện lại*:** mỗi `(mã, loại_tín_hiệu)` chỉ báo khi điều kiện chuyển từ **tắt → bật** (điều kiện đã tắt ở lần kiểm tra trước rồi mới bật lại), **không** dùng số phiên nghỉ cố định (cooldown N phiên). Trạng thái lưu bền trên đĩa/DB.
2. **Riêng lần chạy `11:00` (nến ngày chưa đóng):** tín hiệu gắn nhãn `"tạm thời (nến chưa đóng)"` và **không khoá chống lặp** bằng tín hiệu tạm — nếu đến `15:10` điều kiện không còn thì không coi là tín hiệu đã báo.
3. **Không dùng bản digest VN100** (vì Owner đã chốt bỏ quét VN100 theo lịch).
4. **Bảng xếp ưu tiên khi gần chạm trần 6 tin/giờ trên Discord:**

| Mức | Loại thông báo | Hành xử khi gần chạm trần 6 tin/giờ trên Discord |
|---:|---|---|
| **1 (Cao nhất)** | Mất/phục hồi nguồn dữ liệu, cảnh báo giá thủ công Owner tự đặt | Luôn ưu tiên gửi ngay |
| **2** | "Cân nhắc bán" (đang có lãi + gặp cản kỹ thuật) | Gửi ngay; nếu nhiều mã cùng lượt thì gộp 1 tin |
| **3** | "Cân nhắc mua thêm" (mã trong danh mục) | Tối đa 1–2 tin/giờ, phần còn lại gộp vào bản cuối lượt |

Mọi thông báo đều có hậu tố cố định: `"Tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."`

---

## 6. Lịch chạy đã chốt (tôn trọng giới hạn API)

**Quyết định đã chốt của Owner (Câu 6):**

| Bộ việc | Lịch chạy | Số lần gọi API | Lý do |
|---|---|---|---|
| **Cảnh báo giá thủ công** (hiện có) | Mỗi **5 phút**, T2–T6, 9:00–15:00 | ~1 lần/mã có cảnh báo/lượt (`TTL = 60s`) | Nhẹ, đảm bảo kịp thời cho ngưỡng giá Owner tự đặt. |
| **Kiểm tra quy tắc kỹ thuật** (hai danh sách: nắm giữ & theo dõi) | **3 lần/ngày**: **11:00**, **14:15**, **15:10** (T2–T6) | Lịch sử SSI cached 1 ngày (`TTL = 86.400s`) | Lần `11:00` đánh dấu tạm thời (nến chưa đóng); `14:15` kịp cân nhắc trước ATC; `15:10` sau khi có nến đóng cửa. |
| **Quét VN100 định kỳ** | **ĐÃ TẮT** | 0 | Owner tự quản hai danh sách (theo dõi / nắm giữ). |
| **Chỉ số tài chính Vietcap IQ** | Chỉ lấy theo yêu cầu cho mã trong hai danh sách (giữ `TTL = 7 ngày`, `Crawl-delay 10s`) | Rất ít (~số mã trong danh sách Owner) | Không cần job đêm quét 100 mã VN100 nữa. |

---

### Quy tắc vòng đời đang dùng

Khi bật `chien_luoc_vong_doi` (mặc định tắt), bộ canh giá 5 phút xét các mã đang giữ. Các ngưỡng trong [file mẫu](../chien_luoc.example.json) tính sau phí và thuế.

- **`bb_rsi30` (mặc định)** chốt khi giá ≥ BB trên (20, 2) và lãi ≥ 3%, hoặc khi lãi ≥ 25%. Mua thêm khi lỗ ≥ 5% và RSI(14) ≤ 30. Không cần chờ RSI cắt lên 30 như phương án nghiên cứu B3b.
- **`bb_add15`** chốt như `bb_rsi30`. Mua thêm khi lỗ đạt `muc_mua_them_pct` (mẫu mới 15%).
- **`co_dinh`** chốt và mua thêm theo hai ngưỡng phần trăm trong file. Để giữ cách cũ ±10%, thêm `"che_do_tin_hieu": "co_dinh"` và giữ hai ngưỡng ở 10.

File cũ thiếu `che_do_tin_hieu` sẽ chuyển sang `bb_rsi30`. Số lần mua thêm tối đa (`so_lan_mua_them_toi_da`) giữ theo file cũ, dù mẫu mới đặt 2 lần.

Giá hiện tại lấy từ `gia_hien_tai`. Lịch sử nến dùng để tính BB và RSI. Nếu thiếu chỉ báo, bộ canh vẫn xét các điều kiện chỉ cần giá, bao gồm trần chốt +25% trong hai chế độ BB. Web ghi rõ khi mốc chốt chỉ là mức trần. Xem thêm [cách tính mốc và thứ tự ưu tiên](chien-luoc-vong-doi.md).

### Chia cổ phiếu

Khi bật quy tắc vòng đời và dùng `ssi`, mỗi lượt canh giá tra tối đa 3 mã đang giữ, ưu tiên mã chưa tra rồi đến mã lâu chưa tra nhất. Tra lại sau 6 giờ hoặc khi nhập giao dịch sớm hơn khoảng đã tra. Khoảng tra từ giao dịch đầu tiên đến 100 ngày sau hôm nay. Nút **Kiểm tra ngay** trên web tra toàn bộ mã đang giữ.

- Vietcap IQ dùng sự kiện `ISS` có ngày GDKHQ và tiêu đề cổ tức bằng cổ phiếu hoặc cổ phiếu thưởng. VNDirect dùng `STOCKDIV` và `KINDDIV`. Cùng loại và ngày, chênh tối đa 0,05 điểm phần trăm thì lấy tỷ lệ Vietcap. Chênh nhiều hơn hoặc lệch ngày trong 10 ngày thì phải chọn nguồn. Web ghi rõ nếu chỉ có một nguồn hoặc tra lỗi.
- Chỉ tính khi đã xác nhận trên web. Cộng tỷ lệ cùng mã cùng ngày, nhân số giữ trước ngày GDKHQ rồi lấy phần nguyên. Ví dụ 100 cp giá vốn 100.000 đ nhận thêm 10% thành 110 cp, giá vốn khoảng 90.909 đ/cp. Tổng vốn và lãi đã chốt tại thời điểm chia giữ nguyên. Các phần nhận số dư theo thứ tự phần lẻ lớn nhất. Lệnh mua ngày GDKHQ không được hưởng.
- Mã chưa tra lần nào hoặc có đợt chờ trong vòng nắm giữ hiện tại được tạm hoãn tín hiệu vòng đời. Đợt tương lai không chặn tín hiệu. Nếu cả hai nguồn lỗi và 3 ngày gần nhất chưa tra thành công, tín hiệu kèm lưu ý “chưa kiểm tra được chia cổ phiếu”.
- Ngưỡng cảnh báo giá thủ công giữ nguyên. Không tính cổ tức tiền mặt, quyền mua, ESOP, phát hành riêng lẻ hoặc chia tách mệnh giá.

## 7. Bảng tổng hợp so sánh các lựa chọn chính

| Nhóm | Lựa chọn | Số tín hiệu / Số mã | Điểm mạnh | Điểm yếu |
|---|---|---:|---|---|
| **Bán — Cản** | `S1c`: Swing High 2% + nến từ chối | ~5,5–10,3 lần/mã/năm | Trực quan, dễ đọc trên đồ thị | Nhiễu hơn S2b/S2c trong ngắn hạn |
| **Bán — Cản** | `S2b`: BB Upper + `RSI >= 70` | ~1,08 lần/mã/năm | Rất gọn, ít spam, 20p sai 29,1% | Có thể bỏ lỡ cản tĩnh ngang |
| **Bán — Cản** | `S2c`: BB Upper + nến từ chối | ~3,62 lần/mã/năm | Cân bằng tần suất & lọc nhiễu | Dễ báo non khi cổ phiếu bám band |
| **Bán — Cản** | `S3`: Hồi lên MA200 từ dưới | ~0,80 lần/mã/năm | Tỷ lệ sai 20p thấp nhất (23,0%) | Hiếm trùng điều kiện đang có lãi |
| **Cổ phiếu tốt** | `G1a`: Định giá (`PE<=12, PB<=1.5`) | 45/100 mã | Dễ hiểu | Thiên về ngân hàng, dễ dính value trap |
| **Cổ phiếu tốt** | `G2b`: Hiệu quả tách ngành NH | 41/100 mã (13 NH) | Công bằng giữa NH và phi NH | Không lọc giá đắt/xu hướng giảm |
| **Cổ phiếu tốt** | `G3`: Xu hướng (`>MA50>MA200`, thanh khoản) | 5/100 mã | Đi theo dòng tiền | Rất ít mã khi thị trường giảm |
| **Cổ phiếu tốt** | `G1+G2` (tách ngành) | 34/100 mã (13 NH) | Cân bằng định giá + chất lượng | Vẫn cần thêm bộ lọc điểm vào / giá hỗ trợ |
| **Mua thêm** | `B2b`: Giảm `>=10%` + RSI quay lên + xanh | ~8,20 lần/mã/năm | Hợp tư duy DCA có kiểm soát | Hơi dày nếu không thêm cooldown dài |
| **Mua thêm** | `B3b`: `RSI` cắt lên 30 + đóng tăng | ~2,98 lần/mã/năm | Tránh dao rơi tốt nhất trong backtest 1 năm | Ít khi kích hoạt với mã mạnh không giảm sâu |

---

## 8. Phần chưa kiểm chứng & Câu hỏi cần Owner chốt

### Chưa kiểm chứng
- Chưa kiểm chứng trên dữ liệu **3–5 năm** (qua cả pha tăng, đi ngang và giảm).
- Chưa kiểm chứng bằng **giá trong phiên (intraday)** 9:00–14:45.
- Chưa kiểm chứng với **tăng trưởng doanh thu/lợi nhuận** và **phân ngành chuẩn ICB/GICS**.
- Chưa chạy mô phỏng có **phí giao dịch, thuế bán 0,1%, trượt giá và giới hạn tỷ trọng vốn**.

### Trạng thái các quyết định của Owner
- ~~**Câu 3 (quét VN100 "cổ phiếu tốt"):**~~ **ĐÃ BỎ** — Owner tự quản hai danh sách (`theo_doi` và nắm giữ), tắt hẳn quét VN100 định kỳ.
- **Câu 5 (chống spam):** **ĐÃ CHỐT** — chỉ báo khi tín hiệu *xuất hiện lại* (tắt → bật), không dùng cooldown số phiên; trần 6 tin/giờ trên Discord.
- **Câu 6 (lịch chạy):** **ĐÃ CHỐT** — cảnh báo giá thủ công giữ **5 phút/lần** (9:00–15:00 T2–T6); quy tắc kỹ thuật chạy **3 lần/ngày lúc 11:00, 14:15, 15:10** (lần 11:00 gắn nhãn tạm thời, không khoá chống lặp).

### Câu hỏi còn mở (CHỜ kết quả backtest dài hạn `feat/backtest`)
1. **Quy tắc "cân nhắc bán" (khi đang có lãi):** chọn **S1c** (đỉnh cũ Swing High + nến từ chối), **S2b/S2c** (BB Upper + RSI/nến từ chối), **S3**, hay tổ hợp? Có thêm đệm phí **+0,5%** vào điều kiện "đang có lãi" không?
2. **Định nghĩa "gặp cản":** chọn mức **tiệm cận 2%** (nhạy hơn) hay **bắt buộc có nến từ chối** (ít nhiễu hơn)?
4. **Quy tắc "cân nhắc mua thêm":** chọn **B2b** (giảm `X%` với `X = 8/10/15%` + chững đà rơi) hay **B3b** (`RSI` cắt lên 30 + đóng cửa tăng)? *(Lưu ý: `B3b` có độ tập trung ngày cao trên mẫu 1 năm nên chưa kết luận sớm.)*
