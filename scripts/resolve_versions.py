import argparse
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile


# ============================================================
# CONFIG (Dễ chỉnh sửa trực tiếp tại đây)
# ============================================================

YT_PACKAGE = "com.google.android.youtube"
YTM_PACKAGE = "com.google.android.apps.youtube.music"

PATCHES_WEB_URL = "https://reseam.app/vi/patches/"

# Bắt buộc đủ 3 cụm X.Y.Z (ví dụ: 21.37.42, 20.26.46, 21.23.492)
FULL_VER_RE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
VERSION_HINT_RE = re.compile(r"\b(?:versions?|target_?versions?)\b", re.IGNORECASE)

# Bỏ qua các file nhị phân/code dễ chứa chuỗi User-Agent giả lập
SKIP_BUNDLE_EXTENSIONS = (".dex", ".so", ".art", ".oat", ".vdex", ".png", ".jpg", ".webp")

# Giới hạn dải major hợp lệ cho từng app
YT_MAJOR_MIN, YT_MAJOR_MAX = 19, 30
YTM_MAJOR_MIN, YTM_MAJOR_MAX = 7, 15

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
)


# ============================================================
# HELPERS
# ============================================================

def is_valid_full_version(ver: str, major_min: int, major_max: int) -> bool:
    parts = ver.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return False
    major = int(parts[0])
    return major_min <= major <= major_max


def ver_tuple(version: str) -> tuple[int, int, int]:
    a, b, c = version.split(".")
    return (int(a), int(b), int(c))


def fetch_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/javascript,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="ignore")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} when fetching {url}") from exc


def looks_like_user_agent(context_text: str) -> bool:
    lowered = context_text.lower()
    return (
        "youtube.creator/" in lowered
        or ("linux;" in lowered and "android " in lowered)
        or "dalvik/" in lowered
        or "okhttp/" in lowered
    )


def extract_versions_from_slice(
    slice_text: str,
    major_min: int,
    major_max: int,
    origin: str = "",
    debug: bool = False,
) -> set[str]:
    matched: set[str] = set()
    for m in FULL_VER_RE.finditer(slice_text):
        major_s, minor_s, patch_s = m.groups()
        candidate = f"{int(major_s)}.{int(minor_s)}.{int(patch_s)}"
        if not is_valid_full_version(candidate, major_min, major_max):
            continue

        s = max(0, m.start() - 80)
        e = min(len(slice_text), m.end() + 80)
        ctx = slice_text[s:e]

        if looks_like_user_agent(ctx):
            if debug:
                snippet = " ".join(ctx.split())
                print(f"[DEBUG] skipped(user-agent)={candidate} origin={origin} context={snippet!r}")
            continue

        matched.add(candidate)
        if debug:
            snippet = " ".join(ctx.split())
            print(f"[DEBUG] matched={candidate} origin={origin} context={snippet!r}")

    return matched


def is_exact_package_match(text: str, idx: int, pkg_name: str) -> bool:
    # Nếu ngay sau pkg_name là ký tự chữ/số/dấu chấm (ví dụ .apps.youtube.creator) thì không phải package khớp đúng
    end_idx = idx + len(pkg_name)
    if end_idx < len(text):
        nxt = text[end_idx]
        if nxt.isalnum() or nxt in "._-":
            return False
    return True


def extract_full_versions_near_package(
    text: str,
    pkg_name: str,
    major_min: int,
    major_max: int,
    origin: str = "",
    debug: bool = False,
) -> set[str]:
    found: set[str] = set()
    start = 0
    pkg_len = len(pkg_name)

    while True:
        idx = text.find(pkg_name, start)
        if idx == -1:
            break

        if not is_exact_package_match(text, idx, pkg_name):
            start = idx + pkg_len
            continue

        left = max(0, idx - 120)
        right = min(len(text), idx + 1200)
        chunk = text[left:right]

        # Cắt nếu gặp một package Android khác nằm sau vị trí hiện tại
        search_after = (idx - left) + pkg_len
        next_pkg_idx = chunk.find("com.google.android.", search_after)
        if next_pkg_idx != -1:
            chunk = chunk[:next_pkg_idx]

        # Chỉ quét quanh từ khóa liên quan tới version
        hinted_versions: set[str] = set()
        for m in VERSION_HINT_RE.finditer(chunk):
            h_start = max(0, m.start() - 40)
            h_end = min(len(chunk), m.end() + 300)
            hinted_versions.update(
                extract_versions_from_slice(
                    chunk[h_start:h_end],
                    major_min,
                    major_max,
                    origin=f"{origin}:hint",
                    debug=debug,
                )
            )

        if hinted_versions:
            found.update(hinted_versions)
        else:
            found.update(
                extract_versions_from_slice(
                    chunk,
                    major_min,
                    major_max,
                    origin=f"{origin}:fallback",
                    debug=debug,
                )
            )

        start = idx + pkg_len

    return found


def scan_bundle(bundle_path: str, debug: bool = False) -> tuple[set[str], set[str]]:
    yt_found: set[str] = set()
    ytm_found: set[str] = set()

    if not bundle_path or not os.path.exists(bundle_path):
        print(f"Bundle not found at '{bundle_path}', skipping bundle scan.")
        return yt_found, ytm_found

    try:
        with zipfile.ZipFile(bundle_path, "r") as zf:
            for name in sorted(zf.namelist()):
                lower_name = name.lower()
                if name.endswith("/") or lower_name.endswith(SKIP_BUNDLE_EXTENSIONS):
                    if debug and not name.endswith("/"):
                        print(f"[DEBUG] skipped entry={name}")
                    continue
                raw = zf.read(name).decode("utf-8", errors="ignore")
                origin = f"bundle:{name}"
                yt_found.update(
                    extract_full_versions_near_package(
                        raw, YT_PACKAGE, YT_MAJOR_MIN, YT_MAJOR_MAX, origin=origin, debug=debug
                    )
                )
                ytm_found.update(
                    extract_full_versions_near_package(
                        raw, YTM_PACKAGE, YTM_MAJOR_MIN, YTM_MAJOR_MAX, origin=origin, debug=debug
                    )
                )
    except Exception as exc:
        print(f"Zip inspection note: {exc}")

    return yt_found, ytm_found


def resolve_js_url(base_url: str, path: str) -> str:
    if path.startswith("https://") or path.startswith("http://"):
        return path
    if path.startswith("//"):
        return "https:" + path
    if path.startswith("/"):
        return "https://reseam.app" + path
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def scan_web(url: str, debug: bool = False) -> tuple[set[str], set[str]]:
    yt_found: set[str] = set()
    ytm_found: set[str] = set()

    try:
        html = fetch_text(url)
        yt_found.update(
            extract_full_versions_near_package(
                html, YT_PACKAGE, YT_MAJOR_MIN, YT_MAJOR_MAX, origin="web:html", debug=debug
            )
        )
        ytm_found.update(
            extract_full_versions_near_package(
                html, YTM_PACKAGE, YTM_MAJOR_MIN, YTM_MAJOR_MAX, origin="web:html", debug=debug
            )
        )

        js_paths = sorted(set(re.findall(r"""["']([^"']*\.js(?:\?[^"']*)?)["']""", html)))
        for path in js_paths[:30]:
            js_url = resolve_js_url(url, path)
            try:
                js_text = fetch_text(js_url)
                origin = f"web:js:{js_url}"
                yt_found.update(
                    extract_full_versions_near_package(
                        js_text, YT_PACKAGE, YT_MAJOR_MIN, YT_MAJOR_MAX, origin=origin, debug=debug
                    )
                )
                ytm_found.update(
                    extract_full_versions_near_package(
                        js_text, YTM_PACKAGE, YTM_MAJOR_MIN, YTM_MAJOR_MAX, origin=origin, debug=debug
                    )
                )
            except Exception:
                continue
    except Exception as exc:
        print(f"Web fetch note: {exc}")

    return yt_found, ytm_found


def write_version_file(path: str, version: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{version}\n")


# ============================================================
# MAIN
# ============================================================

def parse_args():
    parser = argparse.ArgumentParser(description="Resolve full YT and YTM versions.")
    parser.add_argument("--bundle", default="patches.reseam", help="Path to patches.reseam")
    parser.add_argument("--yt-version", default=os.environ.get("INPUT_YT_VER", ""), help="Override YT version")
    parser.add_argument("--ytm-version", default=os.environ.get("INPUT_YTM_VER", ""), help="Override YTM version")
    parser.add_argument("--yt-out", default="youtube.txt", help="Output file path for YT version")
    parser.add_argument("--ytm-out", default="youtube_music.txt", help="Output file path for YTM version")
    parser.add_argument("--env-file", default="", help="Optional path to write YT_VER=... and YTM_VER=...")
    parser.add_argument(
        "--allow-any-major",
        action="store_true",
        help="Allow manual override versions outside configured major ranges",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print matched origins and surrounding context",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    yt_ver = args.yt_version.strip()
    ytm_ver = args.ytm_version.strip()

    yt_min = 1 if args.allow_any_major else YT_MAJOR_MIN
    yt_max = 99 if args.allow_any_major else YT_MAJOR_MAX
    ytm_min = 1 if args.allow_any_major else YTM_MAJOR_MIN
    ytm_max = 99 if args.allow_any_major else YTM_MAJOR_MAX

    if yt_ver and not is_valid_full_version(yt_ver, yt_min, yt_max):
        print(f"ERROR: Provided YT version '{yt_ver}' is invalid or outside major {yt_min}-{yt_max}.")
        sys.exit(1)
    if ytm_ver and not is_valid_full_version(ytm_ver, ytm_min, ytm_max):
        print(f"ERROR: Provided YTM version '{ytm_ver}' is invalid or outside major {ytm_min}-{ytm_max}.")
        sys.exit(1)

    yt_candidates: set[str] = set()
    ytm_candidates: set[str] = set()
    source_used = "override"

    if not yt_ver or not ytm_ver:
        b_yt, b_ytm = scan_bundle(args.bundle, debug=args.debug)
        if b_yt or b_ytm:
            source_used = "bundle"
        if not yt_ver:
            yt_candidates.update(b_yt)
        if not ytm_ver:
            ytm_candidates.update(b_ytm)

    if (not yt_ver and not yt_candidates) or (not ytm_ver and not ytm_candidates):
        w_yt, w_ytm = scan_web(PATCHES_WEB_URL, debug=args.debug)
        if w_yt or w_ytm:
            source_used = "bundle+web" if source_used == "bundle" else "web"
        if not yt_ver:
            yt_candidates.update(w_yt)
        if not ytm_ver:
            ytm_candidates.update(w_ytm)

    yt_sorted = sorted(yt_candidates, key=ver_tuple)
    ytm_sorted = sorted(ytm_candidates, key=ver_tuple)

    print(f"Source used: {source_used}")
    print("All matched full YT versions:", yt_sorted)
    print("All matched full YTM versions:", ytm_sorted)

    if not yt_ver:
        if not yt_sorted:
            print("ERROR: Could not resolve any full YouTube version (X.Y.Z).")
            sys.exit(1)
        yt_ver = yt_sorted[-1]

    if not ytm_ver:
        if not ytm_sorted:
            print("ERROR: Could not resolve any full YouTube Music version (X.Y.Z).")
            sys.exit(1)
        ytm_ver = ytm_sorted[-1]

    print(f"Resolved YouTube version: {yt_ver}")
    print(f"Resolved YouTube Music version: {ytm_ver}")

    write_version_file(args.yt_out, yt_ver)
    write_version_file(args.ytm_out, ytm_ver)

    if args.env_file:
        with open(args.env_file, "w", encoding="utf-8") as f:
            f.write(f"YT_VER={yt_ver}\n")
            f.write(f"YTM_VER={ytm_ver}\n")


if __name__ == "__main__":
    main()
