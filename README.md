# YouTube & YouTube Music Auto Builder (Reseam & RVX)

Repository tự động build **YouTube** và **YouTube Music** bằng 2 workflow tách biệt theo từng nguồn patch:

1. **Reseam** (`.github/workflows/build-youtube-reseam.yml`, tag `reseam-build-*`) — sử dụng [Reseam CLI](https://github.com/Reseam/reseam) và [Reseam Patches](https://github.com/Reseam/patches) (`.reseam`).
2. **RVX / lavinhoque33** (`.github/workflows/build-youtube-rvx.yml`, tag `rvx-build-*`) — sử dụng [Morphe Desktop CLI](https://github.com/MorpheApp/morphe-desktop) (Java 21) và [lavinhoque33/revanced-patches](https://github.com/lavinhoque33/revanced-patches) (`.mpp`).
