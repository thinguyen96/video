# Tệp du_an.json

Đường dẫn tính từ thư mục chứa tệp. Kết quả nằm ở `ra/`, tệp tạm ở `tam/` cạnh đó. Viết sai khóa, lệnh sẽ báo đúng chỗ. Giờ tính bằng giây.

## Chung

| Khóa | Nghĩa | Mặc định |
|---|---|---|
| `ten` | tên tệp ra | tên tệp dự án |
| `huong` | danh sách `ngang` (1920x1080), `doc` (1080x1920), `vuong` | `["ngang"]` |
| `giong` | tên giọng, hoặc `auto:nu` / `auto:nam` | `auto:nu` |
| `giong_mau` | tệp tiếng ngắn để nhân bản giọng; có thì bỏ qua `giong` | |
| `nhac` | `nhe_nhang`, `tuoi_sang`, `tram_lang` hoặc đường dẫn. Tự lặp, tự nhỏ khi có người nói | không nhạc |
| `nhac_to` | độ to nhạc, 1 là vừa | 1 |
| `phu_de` | `cau`, `nhan_tu` (tô màu chữ đang nói), `khong` | `cau` |
| `mau_nhan` | màu nhấn `#rrggbb` | `#ffd60a` |
| `phat_am` | `{"Sony": "Xô ni"}`: chỉ đổi cách đọc | |
| `sua_chu` | `{"da lat": "Đà Lạt"}`: chỉ đổi chữ phụ đề | |
| `tieng` | tiếng nói trong cảnh quay | `vi` |
| `canh` | danh sách cảnh, theo thứ tự | bắt buộc |

## Mỗi cảnh

Đúng một nguồn: `file` (video), `anh`, hoặc `the`.

| Khóa | Nghĩa |
|---|---|
| `tu`, `den` | đoạn lấy trong video gốc. Bỏ `den`: có `loi` thì dài bằng lời, không thì tới hết |
| `dai` | thời lượng của ảnh/thẻ (3.5 nếu không có lời) |
| `loi` | lời lồng tiếng. Cảnh tự dài ra cho đủ lời |
| `tieng_goc` | độ to tiếng gốc 0–1. Mặc định 1; có `loi` thì 0.12 |
| `bo_lang` | `true`: tự cắt khoảng lặng giữa các câu nói. Không dùng cùng `loi` |
| `toc_do` | 2 là nhanh gấp đôi, 0.5 là chậm một nửa |
| `khung` | `cat` (phóng kín, cắt mép) hoặc `mo` (giữ đủ hình, nền mờ). Mặc định: cùng chiều thì `cat`, khác chiều thì `mo` |
| `tam_x`, `tam_y` | chỗ giữ lại khi cắt, 0–1, giữa là 0.5 |
| `mau` | `am`, `lanh`, `tuoi`, `phim`, `den_trang` |
| `hieu_ung` | `zoom_vao`, `zoom_ra` |
| `chong_rung` | `true`: giảm rung nhẹ, không cứu được cảnh rung mạnh |
| `chuyen` | cách vào cảnh: `cat`, `den`, `trang` |
| `phu_de` | `false`: không chạy phụ đề cho lời nói gốc ở cảnh này |
| `chu` | một hoặc nhiều chữ trên hình: `{"kieu", "chu", "tu", "den"}`, giờ tính từ đầu cảnh |
| `the` | `{"tieu_de", "dong": [["Xe", "600.000đ"], ...], "mau", "mau_nhan"}` |
| `ghi_chu` | ghi cho mình nhớ |

Kiểu chữ: `tieu_de` (to, giữa hình), `dia_danh` (trượt vào góc trái), `nhan` (nhãn màu phía trên), `dong_ho` (giờ trong ngày), `thong_so` (danh sách, hiện lần lượt). Phông không có biểu tượng cảm xúc, đừng dùng.

Phụ đề có cho lời lồng tiếng và lời nói gốc khi `tieng_goc` từ 0.5 và `toc_do` là 1. Lời chép nằm ở `tam/loi/*.json`.

Cảnh ngang đưa sang video dọc nhìn nhỏ với `mo`. Nếu chủ thể gọn thì dùng `cat` kèm `tam_x`.
