# Báo cáo backtest dài hạn (2016–2026) cho Z Stock

> **Công cụ nghiên cứu — KHÔNG phải khuyến nghị đầu tư, KHÔNG kết luận "quy tắc X nên dùng".**
> Toàn bộ kết quả là mô phỏng trên dữ liệu quá khứ, không đảm bảo tương lai.

![Biểu đồ đường vốn backtest 2016-2026](backtest_duong_von.png)

---

## 1. Dữ liệu dài hạn & đối chiếu chéo 2 nguồn

### 1.1. Độ sâu lịch sử & đối chiếu SSI vs VNDirect (`2015-01-01 → 2026-12-21`)

| Mã HOSE | SSI iBoard | VNDirect `dchart` | Số ngày chung | Sai lệch trung vị | Sai lệch tối đa |
|---|---|---|---|---:|---:|
| **FPT** | 2.985 phiên (`2015-01-05 → 2026-12-21`) | 2.985 phiên (`2015-01-05 → 2026-12-21`) | 2.985 | **0,0077%** | 1,68% |
| **HPG** | 2.985 phiên (`2015-01-05 → 2026-12-21`) | 2.985 phiên (`2015-01-05 → 2026-12-21`) | 2.985 | **0,0192%** | 1,03% |
| **VCB** | 2.983 phiên (`2015-01-05 → 2026-12-21`) | 2.985 phiên (`2015-01-05 → 2026-12-21`) | 2.983 | **0,0065%** | 2,36% |

- **Xử lý cổ tức / chia tách:** Cả hai nguồn đều trả **giá đã điều chỉnh**. Chênh lệch trung vị dưới `0,02%` (sai lệch nhỏ do SSI làm tròn theo bước 10 VND còn VNDirect giữ tới 1 VND; điểm lệch tối đa rơi quanh các đợt điều chỉnh kỹ thuật).
- **Rổ VN100 tải cho backtest (`2016-01-01 → 2026-12-21`):** **100/100 mã** từ `ssi-iboard`, **0 lỗi**, ngày sớm nhất & trung vị đều là `2016-01-04` (một số mã niêm yết sau như `TPB` từ `2018-04-19`, `VTP` từ `2018-11-23`). Dữ liệu cache lưu ngoài repo ở `%LOCALAPPDATA%\z-stock\cache\backtest\`.

---

## 2. Thiết lập mô phỏng

- **Máy backtest:** `src/zstock/backtest/` (thuần Python, không thư viện nặng).
- **Không nhìn trước tương lai:** Tín hiệu tính ở cuối phiên `t`, lệnh giả khớp tại **giá mở cửa phiên `t+1`**.
- **Phí & thuế:** Phí mua `0,15%`, phí bán `0,15%`, thuế bán `0,10%` (tổng ~`0,40%`/vòng).
- **Quy tắc BÁN (`S1c`, `S2b`, `S2c`, `S3`):**
  - Vào lệnh cố định, độc lập: **DCA đầu mỗi tháng** giải ngân `1/12` vốn ban đầu khi còn tiền mặt.
  - Chỉ kích hoạt bán khi **đang có lãi ròng thực sự** sau phí mua, phí bán & thuế bán (`close[t] * (1 - phi_ban - thue_ban) > gia_von_tb_sau_phi`), **không** dùng proxy MA50.
  - Mốc so sánh: **(1) Giữ đến cuối kỳ (B&H DCA)** và **(2) Bán ngẫu nhiên cùng tần suất** (mỗi mã chọn ngẫu nhiên đúng số ngày tín hiệu, `seed=42`).
- **Quy tắc MUA THÊM (`B2b_8/10/15`, `B3b`):**
  - Vào ở `mo[t+1]`, đóng ở `dong[t+1+20]` (giữ 20 phiên), đã trừ đủ phí mua + phí bán + thuế bán.
  - Mốc so sánh: **(1) Baseline không điều kiện** và **(2) Mua ngẫu nhiên cùng tần suất** (`seed=42`).
- **Tách đoạn:** `train` = `2016-01-04 → 2021-12-31` (~6 năm) · `test` (out-of-sample) = `2022-01-01 → 2026-12-21` (~5 năm).

---

## 3. Kết quả backtest — Quy tắc BÁN (DCA đầu tháng, lãi suất ròng & Max Drawdown)

### 3.1. Toàn kỳ (`2016–2026`, tỷ trọng đều 100 mã)

| Quy tắc | Tín hiệu / Giao dịch | Lợi suất EW (%) | Max DD (%) | TB / lệnh (%) | Trung vị / lệnh (%) | Tỷ lệ thắng (%)* | Ngẫu nhiên EW (%) | Ngẫu nhiên MDD (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **B&H DCA (giữ)** | 0 / 0 | **+269,81%** | **-54,78%** | — | — | — | — | — |
| **S1c** (Swing High + từ chối) | 3.955 / 3.955 | +50,24% | **-14,33%** | +5,00% | +2,67% | 94,6% | +99,77% | -22,46% |
| **S2b** (BB Upper + RSI>=70) | 2.310 / 2.310 | +56,64% | -19,27% | +9,56% | +7,78% | 98,6% | +145,57% | -22,00% |
| **S2c** (BB Upper + từ chối) | 3.757 / 3.757 | +47,12% | -14,58% | +5,80% | +3,65% | 96,2% | +99,53% | -23,05% |
| **S3** (Hồi lên MA200 từ dưới) | 828 / 828 | **+214,80%** | -31,39% | +21,09% | +3,54% | 96,3% | +225,67% | -31,30% |

### 3.2. Train (`2016–2021`) vs Test (`2022–2026`)

| Quy tắc | Train EW (%) | Train MDD (%) | Train ngẫu nhiên EW (%) | Test EW (%) | Test MDD (%) | Test ngẫu nhiên EW (%) |
|---|---:|---:|---:|---:|---:|---:|
| **B&H DCA (giữ)** | **+324,49%** | -41,03% | — | +32,22% | -35,54% | — |
| **S1c** | +43,94% | **-14,33%** | +85,16% | +8,81% | -15,38% | +25,12% |
| **S2b** | +47,77% | -16,55% | +89,89% | +8,94% | -25,20% | +18,41% |
| **S2c** | +41,01% | -14,58% | +85,47% | +8,68% | **-15,17%** | +22,39% |
| **S3** | +214,89% | -31,39% | +216,19% | **+34,79%** | -32,09% | +35,74% |

*\*Lưu ý: "tỷ lệ thắng" của bảng Bán ở mức 94–99% là hệ quả tự nhiên của ràng buộc **"chỉ bán khi đang có lãi ròng"** (vài phần trăm lệnh âm là do giá mở cửa `t+1` mở gap giảm dưới giá vốn so với đóng cửa `t`). Không được hiểu là quy tắc đoán đỉnh đúng 95%.*

**Quan sát thực nghiệm:**
- Các quy tắc bán **toàn bộ 100%** khi có lãi gặp cản (`S1c`, `S2b`, `S2c`) **giảm mạnh drawdown** (`-14% → -25%` so với `-35,5% → -54,8%` của giữ đến cuối kỳ), **nhưng** đánh đổi lớn về tổng lợi suất và **đều thấp hơn bán ngẫu nhiên cùng tần suất** ở cả Train lẫn Test.
- `S3` có số giao dịch ít hơn (`828` lần), giữ cổ phiếu lâu hơn nên tổng lợi suất sát `B&H DCA` (trong đoạn Test `2022–2026` thậm chí `+34,79%` vs `+32,22%`), song vẫn hơi thấp hơn bán ngẫu nhiên cùng tần suất (`+35,74%`).
- Kết quả này chỉ ra rằng: nếu dùng `S1c/S2b/S2c` làm cảnh báo **chốt một phần** thay vì bán 100%, hoặc chỉ xem là **cảnh báo rủi ro điều chỉnh ngắn hạn** (chứ không phải lệnh thoát hết), ý nghĩa thực tế sẽ khác với mô phỏng bán 100% ở đây.

---

## 4. Kết quả backtest — Quy tắc MUA THÊM (giữ 20 phiên, ròng sau phí/thuế)

### 4.1. Full (`2016–2026`), Train (`2016–2021`), Test (`2022–2026`)

| Quy tắc | Full số lệnh | Full TB (%) | Full trung vị | Full thắng | Full ngẫu nhiên TB | Train TB (%) | Train ngẫu nhiên | Test TB (%) | Test ngẫu nhiên |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline** | 215.847 | +1,15% | +0,13% | 50,6% | — | **+2,31%** | — | +0,13% | — |
| **B2b_8** (giảm >=8%) | 15.040 | +0,85% | +0,31% | 51,4% | +0,98% | +1,59% | +2,09% | +0,31% | +0,09% |
| **B2b_10** (giảm >=10%) | 13.924 | +0,90% | +0,41% | 51,9% | +1,14% | +1,68% | +2,01% | +0,33% | +0,07% |
| **B2b_15** (giảm >=15%) | 10.161 | +1,36% | +0,97% | 53,8% | +1,23% | +2,23% | +2,43% | +0,77% | +0,02% |
| **B3b** (RSI cắt lên 30) | 2.841 | +1,38% | +0,87% | 53,7% | +1,65% | +1,69% | +2,65% | **+1,13%** | +0,39% |

### 4.2. Phân rã theo giai đoạn thị trường (`Full 2016–2026`, EW 60 phiên)

| Quy tắc | Pha **TĂNG** (> +5%) | Pha **ĐI NGANG** (-5% → +5%) | Pha **GIẢM** (< -5%) |
|---|---:|---:|---:|
| **Baseline** | **+1,93%** (thắng 52,2%) | **-0,04%** (thắng 47,0%) | +2,17% (thắng 56,0%) |
| **B2b_8** | +1,00% (50,1%) | -0,69% (47,3%) | +3,05% (58,7%) |
| **B2b_10** | +0,92% (49,9%) | -0,69% (47,7%) | +3,10% (59,1%) |
| **B2b_15** | +1,31% (51,7%) | -0,68% (48,7%) | +3,55% (60,3%) |
| **B3b** | +1,22% (52,4%) | -0,39% (49,5%) | **+3,79%** (60,0%) |

**Quan sát thực nghiệm:**
- Trong **Train (2016–2021)**, không quy tắc mua thêm nào vượt nổi `Baseline` hay mốc ngẫu nhiên cùng tần suất.
- Trong **Test (2022–2026)**, cả `B3b` (`+1,13%` vs ngẫu nhiên `+0,39%`) lẫn `B2b_15` (`+0,77%` vs `+0,02%`) đều trội hơn mốc ngẫu nhiên.
- Theo pha thị trường, nhóm `B2b`/`B3b` **có lợi thế rõ nhất ở pha GIẢM** (nhịp bật kỹ thuật sau bán tháo), **nhưng kém hơn Baseline ở pha TĂNG và âm rõ rệt ở pha ĐI NGANG**.

---

## 5. Giới hạn & Phần chưa kiểm chứng

1. **Thiên lệch người sống sót (survivorship bias):** Dùng rổ VN100 **hiện tại** kéo ngược 10 năm về 2016 — những mã lớn đã suy yếu hoặc huỷ niêm yết không có mặt trong mẫu, làm lợi suất `B&H DCA` (+269,8%) bị đẩy cao hơn thực tế.
2. **Chưa mô phỏng T+2, trần/sàn và trượt giá thanh khoản:** Giả định khớp đủ ở giá mở cửa phiên `t+1`.
3. **Chưa kiểm chứng bán từng phần:** Mô phỏng bán 100% vị thế khi chạm cản rồi quay lại DCA tháng sau — nếu Owner chỉ dùng tín hiệu để chốt 20–30% thì kết quả lợi suất/drawdown sẽ khác.
4. **Chưa kiểm chứng bộ lọc cơ bản (PE/ROE/tăng trưởng) theo thời gian thực (point-in-time)** vì Vietcap hiện chỉ trả số liệu mới nhất.
5. **Chưa mô phỏng theo danh mục thực tế của Owner** (các mã trong `theo_doi` / nắm giữ) và **quá khứ không đảm bảo tương lai**.

---

## 6. Câu hỏi để Owner chốt quy tắc (Câu 1, 2, 4 của PR #4)

1. **Quy tắc "cân nhắc bán" (Câu 1):** Dựa trên việc bán 100% làm tụt lợi suất nhưng giảm drawdown rất mạnh, Owner muốn:
   - Chọn **S2b** (ít tín hiệu nhất trong nhóm BB, TB +9,56%/lệnh, MDD -19,3%), **S2c/S1c** (MDD ~-14,5% nhưng báo dày), **S3** (giữ lâu nhất, sát B&H), **tổ hợp**, hay dùng tín hiệu chỉ như **nhắc xem xét chốt một phần**?
2. **Định nghĩa "gặp cản" (Câu 2):** Giữ **bắt buộc nến từ chối** (đã chứng minh giảm tỷ lệ sai 4–5 điểm % ở tách biến `S2a/S2c0` PR #4) hay chỉ **tiệm cận 2%**?
3. **Quy tắc "cân nhắc mua thêm" (Câu 4):** Chọn **B3b** (`RSI` cắt lên 30 + đóng tăng — Test `+1,13%`), **B2b_15** (giảm >=15% + chững rơi — Test `+0,77%`), hay **không bật** khi thị trường đang đi ngang (vì cả hai đều âm ở pha đi ngang)?
