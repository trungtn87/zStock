# Backtest "chiến lược vòng đời" (2016–2026) & Đề xuất thiết kế

> **Trạng thái:** **Hoàn thành Phần B (backtest & tài liệu)** trên nhánh `feat/chien-luoc-vong-doi`.
> **CHƯA cài Phần C** (`ChienLuocVongDoi` chạy live trên bộ canh giá 5 phút) — chờ Owner xem số liệu và chốt tham số chưa xác nhận.
>
> **Nguyên tắc:** Chỉ nêu bằng chứng số liệu, **KHÔNG kết luận "nên dùng"**, **KHÔNG khuyến nghị mã cụ thể**, **KHÔNG đặt lệnh**. Mọi thông báo sau này đều kèm: *"Tín hiệu theo quy tắc, không phải khuyến nghị đầu tư."*

![Biểu đồ đường vốn chiến lược vòng đời 2016-2026](chien_luoc_vong_doi_bieu_do.png)

---

## 1. Thiết lập mô phỏng (Phần B)

- **Dữ liệu:** 100/100 mã rổ VN100 hiện tại từ cache dài hạn `2016-01-04 → 2026-12-21` (SSI iBoard, giá đã điều chỉnh cổ tức/chia tách). *Chỉ dùng để nghiên cứu, KHÔNG đưa VN100 vào lịch chạy.*
- **Khớp lệnh & chi phí:** tín hiệu tính ở cuối phiên `t`, lệnh giả khớp ở **giá mở cửa phiên `t+1`**; phí mua `0,15%`, phí bán `0,15%`, thuế bán `0,10%` (tổng ~`0,40%`/vòng). Không nhìn trước tương lai.
- **Hai cách chọn điểm "mua phần 1" (không chọn thời điểm):**
  1. `dau_thang`: ngày giao dịch đầu tiên của mỗi tháng (`n = 11.540` vòng đời trên 100 mã).
  2. `ngau_nhien`: 40 ngày ngẫu nhiên mỗi mã (`seed = 42`, `n = 4.000` vòng đời).
- **Quy đổi vốn so sánh công bằng:** vì chiến lược `K` lần mua thêm cần dự trữ tối đa `(1 + K)` phần vốn bằng nhau, báo cáo ghi rõ **cả hai** thước đo:
  - `ROI trên vốn tối đa` = `Lãi lỗ ròng / ((1 + K) × vốn_1_phần)`
  - `ROI trên tổng chi` = `Lãi lỗ ròng / tổng tiền đã giải ngân thực tế trong vòng`

---

## 2. Kết quả lưới tham số (Full `2016–2026`, điểm vào `dau_thang`, `n = 11.540`)

| Cấu hình | Chốt xong | Có lãi | **Kẹt ở trần K** | Chạm trần K | Vốn max TB | Thời gian TV / P90 / **Max** *(phiên)* | **ROI / vốn max** | ROI / tổng chi | Lỗ chưa chốt TV / P10 / **Tệ nhất** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`chot10_K0` (không mua thêm)** | 88,9% | 89,2% | **10,7%** | 0,0% | 1,00× | 58 / 451 / **2.344** | **+8,62%** | +8,62% | -7,96% / -43,78% / **-94,35%** |
| **`chot8_mua8_K2`** | 93,6% | 94,4% | 3,4% | 32,7% | 1,79× | 35 / 217 / 2.257 | +2,91% | +6,66% | -6,61% / -25,31% / -93,78% |
| **`chot10_mua8_K2`** | 92,5% | 93,6% | 4,0% | 36,0% | 1,85× | 46 / 262 / 2.279 | +3,37% | +7,49% | -7,96% / -28,66% / -93,78% |
| **`chot10_mua10_K1`** | 91,3% | 91,9% | 5,7% | 45,2% | 1,45× | 50 / 309 / 2.344 | +4,60% | +7,72% | -7,96% / -33,92% / -93,96% |
| **`chot10_mua10_K2`** | 92,4% | 93,3% | **3,7%** | 31,1% | 1,76× | 48 / 262 / **2.279** | **+3,23%** | +7,77% | -7,96% / -27,03% / **-93,73%** |
| **`chot10_mua10_K3`** | 92,8% | 93,8% | 2,7% | 23,4% | 1,99× | 47 / 238 / 2.279 | +2,52% | +7,85% | -7,96% / -21,54% / -93,48% |
| **`chot10_mua15_K2`** | 92,1% | 92,7% | 2,8% | 21,4% | 1,57× | 50 / 266 / 2.279 | +3,08% | +8,30% | -7,96% / -23,03% / -93,38% |
| **`chot12_mua10_K2`** | 91,2% | 92,5% | 4,2% | 33,7% | 1,82× | 59 / 298 / 2.279 | +3,70% | +8,60% | -9,33% / -29,35% / -93,73% |
| **`chot12_mua15_K3`** | 91,2% | 92,2% | **2,2%** | 16,6% | 1,79× | 61 / 281 / 2.279 | +2,71% | +9,41% | -9,33% / -20,87% / -92,86% |
| **`chot10_mua10_K2` (hs 0,5%)** | 92,3% | 93,2% | 3,9% | 31,5% | 1,76× | 48 / 265 / 2.279 | +3,34% | +7,87% | -7,96% / -27,50% / -93,73% |
| **`chot10_mua10_K2` (hs 1,0%)** | 92,2% | 93,1% | 4,1% | 31,7% | 1,77× | 48 / 270 / 2.279 | +3,44% | +7,97% | -7,96% / -28,29% / -93,73% |
| **`chot10_mua10_K2` (LIFO tách lot)** | 88,9% | 90,8% | **7,4%** | 35,0% | 1,80× | 58 / **451** / 2.344 | **+6,52%** | +9,13% | -7,96% / -37,48% / -93,79% |

### Kiểm chứng chéo bằng điểm vào `ngau_nhien` (`n = 4.000`, `seed = 42`)

| Cấu hình | Chốt xong | Có lãi | Kẹt ở trần K | Thời gian TV / Max *(phiên)* | ROI / vốn max |
|---|---:|---:|---:|---:|---:|
| **`chot10_K0`** | 85,6% | 86,1% | 13,9% | 62 / 2.355 | +7,39% |
| **`chot10_mua10_K1`** | 88,3% | 88,9% | 8,0% | 53 / 2.347 | +3,90% |
| **`chot10_mua10_K2`** | 89,5% | 90,5% | 5,4% | 50 / 2.265 | +2,74% |
| **`chot10_mua10_K3`** | 90,1% | 91,3% | 3,6% | 50 / 2.265 | +2,25% |
| **`chot10_mua15_K2`** | 89,2% | 90,1% | 3,9% | 54 / 2.265 | +2,68% |

> Hai cách vào (`dau_thang` và `ngau_nhien`) cho **cùng một bức tranh nhất quán**: thêm `K` lần mua thêm tăng nhẹ tỷ lệ vòng đời có lãi (`~89% → ~93–94%`) và giảm tỷ lệ kẹt (`~11–14% → ~3–4%`), nhưng **ROI trên vốn phải dự trữ giảm mạnh** (từ `+8,62%` xuống `+2,52% → +4,60%`).

---

## 3. Mô phỏng danh mục tuần tự 10 năm (`2016–2026`, 1 slot/mã, dự phòng `1 + K` phần)

| Chiến lược | Lợi suất EW 10 năm | **Max Drawdown** | Vốn chiếm dụng TB | **Vốn chiếm dụng Max** | Số vòng / Chốt xong | Mã đang kẹt cuối 2026* |
|---|---:|---:|---:|---:|---:|---:|
| **B&H 1 phần (giữ)** | **+280,82%** | **-54,09%** | 100,0% | 100,0% | 100 / 0 | 12 |
| **`chot10_K0` (không mua thêm)** | +125,16% | -21,68% | 99,4% | 100,0% | 1.350 / 1.250 | 97* |
| **`chot10_mua10_K1`** | +99,80% | -21,79% | 79,3% | **96,2%** | 1.963 / 1.863 | 87 |
| **`chot10_mua10_K2`** | +85,68% | **-19,49%** | 65,7% | **93,2%** | 2.340 / 2.240 | 70 |
| **`chot10_mua10_K3`** | +76,71% | -19,67% | 55,7% | **88,9%** | 2.634 / 2.534 | 61 |

*\*Cuối năm 2026 thị trường giảm mạnh (-18,1% EW), nên các vòng mở lại trong 2026 dồn nhiều mã đang lỗ tại trần `K`. Riêng `K=0` là bất kỳ mã nào đang giữ 1 phần dưới giá vốn đều được đếm là chạm trần `0`.*

**Điểm đáng chú ý về quản trị vốn:** Mặc dù bình quân chỉ chiếm dụng `55,7–65,7%` vốn dự phòng (`K=2, K=3`), khi thị trường giảm đồng loạt, **mức vốn bị chiếm dụng cùng lúc vọt lên `88,9–93,2%`** — nghĩa là không thể lấy tiền dự trữ của mã này để gánh thêm cho mã khác đúng lúc thị trường xấu nhất.

---

## 4. Train (`2016–2021`) vs Test (`2022–2026`) & Pha thị trường

| Cấu hình | Train chốt xong | Train kẹt | Train ROI/vốn max | **Test chốt xong** | **Test kẹt** | **Test chạm trần K** | **Test ROI/vốn max** |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`chot10_K0`** | 94,4% | 4,4% | +12,01% | 79,2% | **20,1%** | 0,0% | +4,69% |
| **`chot10_mua10_K1`** | 95,9% | 1,6% | +6,63% | 83,3% | **10,8%** | 50,8% | +2,36% |
| **`chot10_mua10_K2`** | 96,6% | **0,8%** | +4,70% | 85,2% | **7,1%** | 35,4% | +1,69% |
| **`chot10_mua10_K3`** | 96,7% | 0,6% | +3,64% | 85,9% | 5,1% | 26,0% | +1,34% |
| **`chot10_mua10_K2_LIFO`** | 94,5% | 2,1% | +8,42% | 79,2% | **13,5%** | 39,7% | +4,02% |

**Phân rã theo pha thị trường tại ngày mở vòng (`chot10_mua10_K2`):**
- **Pha TĂNG** (`n = 4.697`): chốt **97,1%**, kẹt **2,3%**, trung vị **41 phiên**, ROI/vốn max **+3,77%**.
- **Pha ĐI NGANG** (`n = 4.870`): chốt **91,0%**, kẹt **5,5%**, trung vị **65 phiên**, ROI/vốn max **+2,73%**.
- **Pha GIẢM** (`n = 1.738`): chốt **82,3%**, kẹt **3,2%**, trung vị **35 phiên**, ROI/vốn max **+3,02%** *(cao hơn pha đi ngang vì nhịp hồi sau bán tháo thường bật nhanh)*.

---

## 5. Ví dụ số cụ thể cho trường hợp `>= 3` phần (Owner cần xác nhận!)

Giả sử 1 phần = `100` cổ phiếu (bỏ qua phí để minh hoạ rõ):
- **Mua phần 1:** `100` cp @ `100,0` (vốn `10.000`). Mốc chốt: `110,0`. Mốc mua thêm: `90,0`.
- Giá giảm `-10%` về `90,0` → **Mua thêm lần 1 (phần 2):** `100` cp @ `90,0` (tổng `200` cp, vốn `19.000`, **GV BQ = `95,0`**).
- Giá giảm thêm `-10%` so với GV BQ `95,0` về `85,5` → **Mua thêm lần 2 (phần 3):** `100` cp @ `85,5` (tổng `300` cp, vốn `27.550`, **GV BQ = `91,83`**).
- **Giá hồi lên `91,83` (hoà vốn theo GV BQ hiện tại):** bán **phần mới nhất (phần 3 = `100` cp)** @ `91,83` (lãi riêng phần 3 = `+633`).

**Điểm khác biệt Owner CẦN chọn khi còn `200` cp:**

| Cách tính giá vốn sau khi bán phần 3 | GV BQ của `200` cp còn lại | Mốc bán tiếp phần 2 | Mốc chốt lời phần 1 | Đặc điểm thực nghiệm (`10%/10%/K=2`) |
|---|---|---|---|---|
| **Cách 1 — Bình quân gia quyền (`replay()` hiện có của Z Stock)** | **Giữ nguyên `91,83`** *(vì bán đúng giá GV BQ)* | `91,83` | `101,0` *(+10% của 91,83)* | Chốt **92,4%**, kẹt **3,7%**, trung vị **48 phiên**, ROI/vốn max **+3,23%**. |
| **Cách 2 — LIFO tách lot (giữ giá vốn gốc từng phần)** | **Tăng lên `95,0`** *(lãi `+633` của phần 3 chốt riêng)* | `95,0` | `110,0` *(+10% của 100,0)* | Chốt **88,9%**, kẹt **7,4%** (gấp đôi!), trung vị **58 phiên**, P90 **451 phiên**, nhưng ROI/vốn max **+6,52%**. |

---

## 6. Đề xuất thiết kế Phần A & mẫu `chien_luoc.json` (chưa bật mặc định)

### 6.1. Theo dõi từng phần (lot) — ít phiền nhất cho Owner
- **Tự suy ra từ bảng `giao_dich` sẵn có** theo thứ tự `(ngay, id)`, xét riêng từng mã.
  - Mua khi đang không giữ cp (`so_luong == 0`) → mở vòng đời mới (`phan = 1`).
  - Mua cùng ngày với phần mới nhất và không có lần bán mã đó xen giữa → gộp vào phần này. Cộng số lượng và vốn gốc, tính giá mua bình quân gia quyền (`von_goc / so_luong`), giữ ngày và ID của lần khớp đầu tiên. Số phần và số lần mua thêm giữ nguyên.
  - Mua khác ngày hoặc mua lại sau khi bán một phần → thêm phần mới (`phan = len(lots) + 1`).
  - Bán → trừ số lượng từ phần mới nhất trước (LIFO), giữ giá vốn bình quân theo `db.replay()`. Bán hết → đóng vòng đời hiện tại, mua lại cùng ngày vẫn mở vòng mới.
- **Giới hạn** của cách gộp theo ngày là hai lần mua thêm riêng biệt cùng mã trong một ngày cũng chỉ tính một phần nếu không bán mã đó xen giữa.
- Bổ sung bảng SQLite `vong_doi` (chỉ thêm khi làm Phần A+C, kèm `migrate()` an toàn): `(ma PRIMARY KEY, buoc, so_phan, gv_bq, von_da_dung, moc_chot, moc_mua_them, moc_hoa_von, cap_nhat_luc)`.

### 6.2. Mẫu `chien_luoc.json` (mọi giá trị ghi rõ **"chờ Owner xác nhận"**)

```json
{
  "_ghi_chu": "CHỜ OWNER XÁC NHẬN — quy tắc ChienLuocVongDoi KHÔNG chạy khi file này chưa có hoặc chua_xac_nhan=true",
  "chua_xac_nhan": true,
  "muc_chot_loi_pct": 10.0,
  "dung_sai_chot_loi_pct": 1.0,
  "muc_mua_them_pct": 10.0,
  "dung_sai_hoa_von_pct": 0.5,
  "so_lan_mua_them_toi_da": 2,
  "ty_le_von_moi_phan": 1.0,
  "von_toi_da_moi_ma_vnd": null,
  "kieu_gia_von_sau_ban": "binh_quan"
}
```

---

## 7. Giới hạn & Phần chưa kiểm chứng

1. **Thiên lệch người sống sót (survivorship bias):** rổ VN100 hiện tại không gồm các mã từng lớn nhưng suy yếu/huỷ niêm yết trong giai đoạn 2016–2026 → thực tế tỷ lệ kẹt và mức lỗ tối đa còn có thể nặng hơn `-93,7%`.
2. **Chưa mô phỏng T+2, trần/sàn, trượt giá thanh khoản và lệnh khớp trong phiên:** backtest giả định khớp đủ ở giá mở cửa `t+1`.
3. **Chưa kiểm chứng trên danh mục thật của Owner** (các mã trong `theo_doi` và nắm giữ).
4. **Chưa cài Phần C (`ChienLuocVongDoi` live):** chờ Owner xác nhận tham số rồi mới viết code, nối vào bộ canh giá 5 phút, kèm cờ ẩn số lượng cổ phiếu & tổng vốn khi gửi sang Discord.

---

## 8. Tham số Owner cần xác nhận trước khi làm Phần C

1. **Cách tính giá vốn khi `>= 3` phần (Mục 5):** chọn **Cách 1 (`binh_quan` theo `replay()`)** hay **Cách 2 (`LIFO` tách lot)**?
2. **`muc_chot_loi_pct`** (8 / 10 / 12%?) và dung sai quanh mức đó (vd `±1%`?).
3. **`muc_mua_them_pct`** (8 / 10 / 15%?).
4. **`dung_sai_hoa_von_pct`** (0 / 0,5 / 1,0% trên GV BQ sau phí/thuế?).
5. **`so_lan_mua_them_toi_da`** (1 / 2 / 3 lần?).
6. **`ty_le_von_moi_phan`** (bằng phần 1 = `1.0`?) và **`von_toi_da_moi_ma_vnd`** (hạn mức tiền tối đa cho mỗi mã?).
7. **Kịch bản nhảy gap từ lỗ sang chốt lời:** khi đang giữ `>= 2` phần mà giá nhảy vọt thẳng qua `+muc_chot_loi_pct`, báo **chốt hết luôn** (như mô phỏng) hay chỉ báo **bán phần mới nhất**?
