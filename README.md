# YouTube & YouTube Music Auto Builder (Reseam & RVX)

Repository tự động build **YouTube** và **YouTube Music** bằng 2 workflow tách biệt theo từng nguồn patch:

1. **Reseam** (`.github/workflows/build-youtube-reseam.yml`, tag `reseam-build-*`) — sử dụng [Reseam CLI](https://github.com/Reseam/reseam) và [Reseam Patches](https://github.com/Reseam/patches) (`.reseam`).
2. **RVX / lavinhoque33** (`.github/workflows/build-youtube-rvx.yml`, tag `rvx-build-*`) — sử dụng [Morphe Desktop CLI](https://github.com/MorpheApp/morphe-desktop) (Java 21) và [lavinhoque33/revanced-patches](https://github.com/lavinhoque33/revanced-patches) (`.mpp`).

## Tối ưu tốc độ tải APK

- **Tải bằng `aria2c` đa luồng** (`-x 8 -s 8`, fallback sang `wget` nếu lỗi) trong `scripts/download_apk.py`.
- **Loại bỏ 2 vòng chờ `sleep(15)` thừa** và **bỏ qua `BUNDLE` sớm** (qua badge `BUNDLE` trên trang biến thể và header `Content-Disposition`).
- **Tải song song** YouTube và YouTube Music trong cùng workflow.
- **Cache APK gốc** theo phiên bản bằng `actions/cache@v4` (dùng chung cache giữa 2 workflow nếu trùng phiên bản).

## Cấu trúc thư mục

- `.github/workflows/build-youtube-reseam.yml`: Workflow riêng cho Reseam (cron `0 21 * * *` — 04:00 AM giờ Việt Nam).
- `.github/workflows/build-youtube-rvx.yml`: Workflow riêng cho RVX / lavinhoque33 (cron `0 21 * * *` — 04:00 AM giờ Việt Nam).
- `scripts/check_updates.py`: Kiểm tra bản mới tách riêng theo `SOURCE=reseam|rvx` và `TAG_PREFIX`.
- `scripts/resolve_versions.py`: Dò phiên bản YouTube / YouTube Music cho Reseam (`youtube.txt`, `youtube_music.txt`).
- `scripts/resolve_rvx_versions.py`: Dò phiên bản YouTube / YouTube Music cho RVX (`youtube_rvx.txt`, `youtube_music_rvx.txt`).
- `scripts/download_apk.py`: Tải APK gốc từ APKMirror bằng `aria2c` (có kiểm tra bundle sớm và fallback `wget`).
- `scripts/cleanup.py`: Dọn workflow run & release/tag cũ **riêng theo từng workflow và prefix** (`reseam-` / `rvx-`).
- `scripts/build-module.sh`: Đóng gói bản Root thành module flash qua Magisk/KernelSU.

## Hướng dẫn sử dụng

1. Vào tab **Actions**, chọn workflow tương ứng:
   - **Build YouTube & YouTube Music (Reseam)** → tải `youtube-reseam-*.apk`, `youtube-music-reseam-*.apk`
   - **Build YouTube & YouTube Music (RVX / lavinhoque33)** → tải `youtube-rvx-*.apk`, `youtube-music-rvx-*.apk`
2. Bấm **Run workflow** (có thể để trống ô phiên bản để tự dò, hoặc bật `force_build` để build lại).
