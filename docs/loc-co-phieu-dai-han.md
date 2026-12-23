# Lọc cổ phiếu trung và dài hạn

Nghiên cứu mô phỏng việc chọn cổ phiếu và giao dịch bằng **một quỹ 100 triệu đồng dùng chung cho cả danh mục**.
Mỗi lần mua mới hoặc mua thêm là 100 cổ phiếu. Mỗi mốc bắt đầu dùng lại vốn ban đầu.
Mục tiêu là xem kết quả chọn trên dữ liệu cũ có lặp lại ở giai đoạn sau hay không.

**Lãi giai đoạn thiết kế không lặp lại ở kiểm định.** Với ứng viên chính, lợi suất kép năm (CAGR)
trung vị của bốn mốc thiết kế là 34,05% (`build/dai_han/quet_luoi/OD/luoi.csv`).
Khi kiểm định từ tháng 1/2022, CAGR đạt 6,54%. Dời ngày bắt đầu sang tháng 4 thì CAGR âm 5,34%.

## Dữ liệu và cách tránh nhìn trước

- VNDirect cung cấp giá, thanh khoản và báo cáo tài chính. VNINDEX lấy từ SSI, dự phòng bằng VNDirect.
  Lịch giá bắt đầu từ tháng 7/2014 để có dữ liệu tính chỉ báo trước khi mô phỏng.
- **Thiết kế từ 2015-07-01 đến 2021-12-31** để xếp hạng và chốt cấu hình.
  **Kiểm định từ 2022-01-01 đến 2026-12-22** để đánh giá các cấu hình đã chốt.
- Lập lại rổ vào cuối tháng 2, 5, 8 và 11 theo dữ liệu từng kỳ. Yêu cầu đủ 250 phiên,
  giá từ 10.000 đến 120.000 đồng, có khớp ít nhất 114/120 phiên và trung vị giá trị khớp
  trong 60 phiên đạt ít nhất 10 tỷ đồng. Chỉ dùng tám quý liên tiếp đã kết thúc ít nhất 60 ngày.
- Tín hiệu dùng giá điều chỉnh khi nến đã đóng. Danh sách và tín hiệu chỉ có hiệu lực từ phiên kế tiếp.
  Khớp ở giá mở cửa nếu giao dịch được, ưu tiên bán rồi mua thêm rồi mua mới khi đủ tiền và còn hạn mức.
  Phí mỗi chiều 0,15%, thuế bán 0,1%, trượt giá cơ sở 0,1%.

## Cách lọc và luật giao dịch

Xếp theo phân vị về chất lượng (CL), đà giá (DA), độ ổn định (OD) và định giá (DG).
CL và DG xếp riêng khối tài chính và phi tài chính. CL yêu cầu tổng lãi bốn quý dương.
Các nhóm trong tổ hợp có trọng số bằng nhau. Hậu tố XH yêu cầu giá trên đường trung bình 200 phiên (MA200).
Giữ mã cũ còn trong 20 hạng đầu rồi bổ sung theo điểm đến tối đa 15 mã.

Lưới thử 5 luật vào (V), 7 luật mua thêm (T) và 8 luật bán (R), với tối đa 8 hoặc 12 mã,
trần mỗi mã 12% hoặc 20%. Điểm chọn là trung vị CAGR chia cho độ lớn sụt giảm tối đa (MDD)
qua bốn mốc thiết kế, sau đó làm trơn theo các cấu hình lân cận. Ứng viên chính cần tỷ trọng
cổ phiếu bình quân ít nhất 50%. Các luật đã chốt gồm

- V1 mua khi có tên trong danh sách và đủ điều kiện khớp, V3 chờ vượt đỉnh 55 phiên trước, V4 chờ RSI ≤ 30.
- T4 mua thêm mỗi 10 phiên khi còn trong danh sách, T5 thêm điều kiện trên MA200.
  T3 yêu cầu giá trên MA50 và tăng ít nhất 8% so với lần mua gần nhất.
- R5, R6 và R7 đều bán khi rời danh sách. Điều kiện bán bổ sung lần lượt là giảm ít nhất 20% từ đỉnh,
  giá dưới 97% MA200 hoặc lỗ ròng ít nhất 15%.

## Thứ tự chạy trong PowerShell

Từ thư mục dự án, dùng môi trường ảo đã tạo theo README. Chạy đến hết bước thiết kế trước.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[nghien-cuu]"
python -m zstock.dai_han.tai_du_lieu gia
python -m zstock.dai_han.tai_du_lieu chi-so
python -m zstock.dai_han.tai_du_lieu bctc
python -m zstock.dai_han.tai_du_lieu gop
python -m zstock.dai_han.sang_loc --giai-doan thiet-ke
python -m zstock.dai_han.quet_luoi --giai-doan thiet-ke
```

Giữ nguyên `build/dai_han/chot_truoc_kiem_dinh.json` nếu đã có. Khi tái lập từ đầu, tạo tệp này
trước khi mở kiểm định với các trường cần thiết của bốn ứng viên đã chốt như sau.

```json
{"ung_vien":[
  {"ten":"chinh","cach_loc":"OD","vao":"V1","them":"T4","ra":"R7","so_ma":8,"tran":0.2},
  {"ten":"chat_luong","cach_loc":"CL_OD","vao":"V3","them":"T5","ra":"R5","so_ma":12,"tran":0.12},
  {"ten":"can_bang","cach_loc":"CL_DA_OD_XH","vao":"V4","them":"T3","ra":"R5","so_ma":12,"tran":0.2},
  {"ten":"diem_tho","cach_loc":"CL_DG","vao":"V4","them":"T5","ra":"R6","so_ma":8,"tran":0.2}
]}
```

Chỉ chạy các lệnh sau khi cần mở kiểm định. Với từng tác vụ `kiem_dinh`, có thể thay
`--mo-kiem-dinh` bằng `--thu` để thử trong giai đoạn thiết kế.

```powershell
python -m zstock.dai_han.kiem_dinh ung-vien --mo-kiem-dinh
python -m zstock.dai_han.kiem_dinh luoi --mo-kiem-dinh
python -m zstock.dai_han.kiem_dinh tung-ma --mo-kiem-dinh
python -m zstock.dai_han.kiem_dinh hien-tai --mo-kiem-dinh
python -m zstock.dai_han.sang_loc --giai-doan kiem-dinh --mo-kiem-dinh
```

## Đọc kết quả trong `build/dai_han/`

**Sàng lọc trước chi phí.** Theo `sang_loc_thiet_ke.md` và `sang_loc_kiem_dinh.md`, xét 10 mã đầu
trong 12 tháng, CL_DA_OD_DG dẫn đầu thiết kế với lợi suất vượt rổ bình quân đều 17,369 điểm %.
Khi kiểm định, mức vượt rổ còn 4,519 điểm % và CL_DG dẫn đầu với 8,163 điểm %.
Phép so sánh này chưa tính phân bổ vốn. Bảng dưới dùng kết quả mô phỏng quỹ trong `kiem_dinh/ung_vien.md`.

| Phương án | CAGR từ 01/2022 | MDD từ 01/2022 | CAGR từ 04/2022 | CAGR từ 07/2022 | CAGR từ 10/2022 |
|---|---:|---:|---:|---:|---:|
| Chính | 6,54% | -14,45% | -5,34% | -2,96% | 0,27% |
| Chất lượng | 3,22% | -17,76% | 3,03% | 4,74% | 7,14% |
| Cân bằng | 5,45% | -24,97% | 2,74% | 5,24% | 6,19% |
| Điểm thô | -1,17% | -11,24% | -0,92% | -0,34% | -0,48% |
| VNINDEX | 1,21% | -40,34% | 1,40% | 6,95% | 9,92% |

**Kết quả phụ thuộc ngày bắt đầu.** Từ tháng 1, chênh lệch lợi suất tháng bình quân của ứng viên chính
so với VNINDEX quy năm là 3,81 điểm %. Khoảng tin cậy 95% theo bootstrap khối từ -12,64 đến 21,68 điểm %
chứa 0, nên **chênh lệch không có ý nghĩa thống kê**. Đây là trung bình chênh lệch tháng nhân 12,
khác với hiệu hai CAGR. Bỏ đóng góp của FPT thì CAGR ứng viên chính còn 0,77%.

- `kiem_dinh/luoi.md` ghi nhận tương quan Spearman giữa điểm thiết kế và CAGR kiểm định là 0,411
  trên 12.320 cấu hình. Nhóm 10% điểm cao nhất có CAGR trung vị 1,57%, toàn lưới là -0,35%.
- **Luật riêng từng mã không bền.** Theo `kiem_dinh/tung_ma.md`, trên 33 mã, chênh lệch CAGR
  trung bình so với luật chung V1/T4/R1 là -0,19%/năm, chỉ thắng ở khoảng 39% số mã.
  Tương quan Spearman trung bình giữa điểm chọn và CAGR kiểm định là 0,007.
- `kiem_dinh/hien_tai.md` mô tả danh sách ngày 2026-12-22. Mô phỏng hồi cứu trên danh sách
  này đã biết trước mã nào còn ở cuối kỳ nên chỉ dùng để mô tả.

## Giới hạn

- Trần mỗi mã tính theo giá vốn so với giá trị tài sản ròng của quỹ. Tỷ trọng theo thị giá có thể vượt trần.
  Mô phỏng coi cổ tức tiền là tái đầu tư không thuế và có thể giữ số cổ lẻ sau điều chỉnh.
  VNINDEX là chỉ số giá không gồm cổ tức, nên hai bên khác nhau về cách tính lợi suất.
- Độ trễ báo cáo không loại hết rủi ro dữ liệu hồi tố. Vốn hóa dựa trên số cổ phiếu ước tính.
  Các kỳ nắm giữ chồng lấn làm giảm số quan sát độc lập.
- Mọi nhận định hình thành sau khi xem kiểm định đều không phải bằng chứng độc lập.
