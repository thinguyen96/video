---
name: lam-video
description: Lên ý tưởng, viết kịch bản, cắt ghép, thêm bớt hiệu ứng, lồng tiếng Việt và chạy phụ đề cho video du lịch, review công nghệ/đập hộp và vlog hằng ngày, từ cảnh tự quay hoặc tự dựng bằng ảnh và thẻ chữ. Dùng khi người dùng muốn làm hay sửa loại video này, ví dụ "làm vlog từ thư mục này", "viết kịch bản đập hộp", "cắt đoạn lặng", "lồng tiếng", "thêm phụ đề". Không dùng cho phim anime, người que, kịch tính: các loại đó có máy dựng riêng trong kho.
---

# Làm video: du lịch, review công nghệ, vlog

Mọi việc dựng đi qua một tệp `du_an.json` và một lệnh: `python scripts/video.py` (đường dẫn tính từ thư mục skill này). Sửa video nghĩa là sửa `du_an.json` rồi dựng lại; đoạn không đổi được lấy lại từ `tam/`, không phải làm lại.

## Luật

1. **Duyệt kịch bản trước khi dựng.** Đưa bảng cảnh cho người dùng xem và chờ đồng ý. Bỏ qua bước này nếu họ bảo cứ làm luôn.
2. **Không bịa.** Giá, thông số, địa chỉ, giờ mở cửa và cảm nhận phải do người dùng cung cấp hoặc tra từ nguồn nêu được. Thiếu thì hỏi, hoặc để `[CẦN ĐIỀN: ...]` trong kịch bản; không dựng khi còn chỗ này. Không viết lời khen chê một món mà người dùng chưa nói là họ thấy thế. Nếu là hàng được tặng hay tài trợ, nhắc họ nói rõ trong video.
3. **Không đưa cảnh quay lên kho.** Kho này công khai. Làm trong `du_an/<tên>/` (đã nằm trong `.gitignore`) hoặc ngoài kho. Không commit, không đẩy lên Releases hay dịch vụ nào khác khi người dùng chưa yêu cầu đích danh.
4. **Không sửa tệp quay gốc.**
5. `giong_mau` (nhân bản giọng) chỉ dùng giọng của chính người dùng, hoặc của người đã đồng ý.
6. Nhạc: dùng ba bài tự soạn có sẵn, hoặc tệp người dùng đưa và có quyền dùng.

## Cài đặt (một lần)

Cần `ffmpeg` và `ffprobe`. Thư viện Python, cài trong môi trường riêng, từ gốc kho:

```bash
python3 -m venv ~/lam-video-venv
~/lam-video-venv/bin/pip install pillow numpy scipy faster-whisper
~/lam-video-venv/bin/pip install vieneu==3.8.7 tokenizers==0.22.2 huggingface-hub==1.33.0 --extra-index-url https://download.pytorch.org/whl/cpu
```

Nếu có thư mục `venv/` cạnh tệp này (bản zip cho Windows, tạo bằng `CAI_DAT.bat`) thì dùng `venv/Scripts/python.exe`, khỏi cài lại. Trên Windows thay `bin/` bằng `Scripts/`. Lần đầu chạy sẽ tải mô hình giọng đọc và nghe chữ từ Hugging Face.

## Quy trình

### Có cảnh tự quay

1. Hỏi gọn trong một lượt những gì còn thiếu: thể loại, đăng ở đâu (ngang hay dọc), dài bao nhiêu, giữ giọng thật hay lồng tiếng. Đoán được thì nêu giả định và làm tiếp.
2. `video.py soi <thư mục> -o du_an/<tên>/soi`. Đọc `tom_tat.md`, rồi **mở xem ảnh tổng của từng cảnh**: lời thoại không cho biết cảnh nào đẹp, rung hay mờ.
3. Đọc [kich-ban.md](kich-ban.md), chọn mạch chuyện, viết bảng cảnh, chờ duyệt.
4. Viết `du_an.json` theo [du-an.md](du-an.md). Có thể bắt đầu từ tệp trong `mau/`.
5. `video.py dung du_an.json --nhap`, soát, sửa, rồi chạy lại không có `--nhap`.

### Tự dựng, không có cảnh quay

Như trên nhưng bỏ bước 2. Dùng `anh` (ảnh người dùng đưa) và `the` (thẻ chữ, bảng thông số, bảng chi phí). Video làm từ công cụ khác đưa vào như một cảnh `file`. Đừng dùng ảnh minh họa giả làm ảnh thật của sản phẩm hay địa điểm.

### Soát trước khi giao

- Mở ảnh `*_xem.jpg`: chữ có che mặt hay sản phẩm, có tràn khung, hình có bị cắt mất chủ thể không.
- Đọc tệp `.srt`: Whisper hay nghe sai tên riêng, địa danh, tên máy. Sửa bằng `sua_chu`.
- Xử lý hết mục "Cần xem lại" lệnh in ra, hoặc nói rõ vì sao để nguyên.
- Nói với người dùng rằng bạn soát qua ảnh và số đo, không nghe được bằng tai. Nhờ họ nghe lại giọng đọc và nhạc.

## Người dùng bảo sửa

| Họ nói | Sửa |
|---|---|
| "nhanh hơn", "bớt dài dòng" | rút `tu`/`den`, bỏ cảnh yếu, `bo_lang` |
| "bớt hiệu ứng" | bỏ `hieu_ung`, `chuyen`, `chu` ở các cảnh không cần |
| "nhạc to quá" | `nhac_to` 0.5 |
| "đọc sai chữ X" | `phat_am` (cách đọc) |
| "phụ đề sai chữ X" | `sua_chu` (cách viết) |
| "bị cắt mất mặt" | `tam_x`/`tam_y`, hoặc `khung: "mo"` |
| "đổi giọng" | `video.py giong` để xem danh sách, sửa `giong` |
