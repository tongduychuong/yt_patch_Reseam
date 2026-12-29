# YouTube & YouTube Music Auto Builder (Reseam & RVX)

Repository tự động build **YouTube** và **YouTube Music** từ 2 nguồn patch:

1. **Reseam** — sử dụng [Reseam CLI](https://github.com/Reseam/reseam) và [Reseam Patches](https://github.com/Reseam/patches) (`.reseam`).
2. **RVX (lavinhoque33)** — sử dụng [Morphe Desktop CLI](https://github.com/MorpheApp/morphe-desktop) (Java 21) và [lavinhoque33/revanced-patches](https://github.com/lavinhoque33/revanced-patches) (`.mpp`).

## Cấu trúc thư mục

- `.github/workflows/build-youtube-reseam.yml`: GitHub Actions workflow chính (tự kiểm tra cập nhật mỗi giờ, build và phát hành Release).
- `scripts/check_updates.py`: Kiểm tra tag/release mới nhất của `Reseam/reseam`, `Reseam/patches`, `MorpheApp/morphe-desktop`, và `lavinhoque33/revanced-patches`.
- `scripts/resolve_versions.py`: Tự dò phiên bản YouTube / YouTube Music cho Reseam (`youtube.txt`, `youtube_music.txt`).
- `scripts/resolve_rvx_versions.py`: Tự dò phiên bản YouTube / YouTube Music cho RVX (`youtube_rvx.txt`, `youtube_music_rvx.txt`).
- `scripts/download_apk.py`: Tải APK gốc từ APKMirror theo đúng phiên bản đã dò.
- `scripts/cleanup.py`: Dọn workflow run và release cũ (giữ 5 run gần nhất, 1 release mới nhất).
- `scripts/build-module.sh`: Đóng gói bản Root thành module flash qua Magisk/KernelSU.

## Hướng dẫn sử dụng

1. Vào tab **Actions** -> chọn **Build YouTube & YouTube Music (Reseam & RVX)** -> bấm **Run workflow** (có thể để trống các ô phiên bản để tự dò, hoặc bật `force_build` để build lại).
2. Sau khi chạy xong, vào mục **Releases** để tải:
   - `youtube-reseam-<version>.apk`
   - `youtube-music-reseam-<version>.apk`
   - `youtube-rvx-<version>.apk`
   - `youtube-music-rvx-<version>.apk`
