import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile


# ============================================================
# CONFIG
# ============================================================

def read_version_from_txt(app_name: str) -> str:
    txt_name = "youtube_music.txt" if app_name in ("ytm", "youtube-music") else "youtube.txt"
    search_paths = [
        txt_name,
        os.path.join("..", txt_name),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", txt_name),
    ]
    for path in search_paths:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                ver = f.read().strip()
                if ver:
                    return ver
    return ""


raw_arg2 = (sys.argv[2] if len(sys.argv) > 2 else "").strip()
raw_arg3 = (sys.argv[3] if len(sys.argv) > 3 else "").strip()

app_key = (os.environ.get("APP") or (sys.argv[1] if len(sys.argv) > 1 else "youtube")).strip().lower()

# Hỗ trợ truyền trực tiếp version, đường dẫn file (../youtube.txt), hoặc tự đọc từ youtube.txt / youtube_music.txt
if raw_arg2 and os.path.isfile(raw_arg2):
    with open(raw_arg2, "r", encoding="utf-8") as f:
        version = f.read().strip()
    output_filename = raw_arg3
elif raw_arg2 and raw_arg2.lower() != "auto":
    version = os.environ.get("VERSION", "").strip() or raw_arg2
    output_filename = raw_arg3
else:
    version = (os.environ.get("VERSION") or read_version_from_txt(app_key)).strip()
    output_filename = raw_arg2 if (raw_arg2 and not raw_arg2.lower() == "auto") else raw_arg3

APP_CONFIG = {
    "youtube": {
        "label": "YouTube",
        "pkg": "com.google.android.youtube",
        "dir_prefix": "google-inc/youtube/youtube",
        "slug_prefix": "youtube",
        "default_out": "youtube.apk",
    },
    "ytm": {
        "label": "YouTube Music",
        "pkg": "com.google.android.apps.youtube.music",
        "dir_prefix": "google-inc/youtube-music/youtube-music",
        "slug_prefix": "youtube-music",
        "default_out": "youtube-music.apk",
    },
    "youtube-music": {
        "label": "YouTube Music",
        "pkg": "com.google.android.apps.youtube.music",
        "dir_prefix": "google-inc/youtube-music/youtube-music",
        "slug_prefix": "youtube-music",
        "default_out": "youtube-music.apk",
    },
}

if app_key not in APP_CONFIG:
    print(f"ERROR: Unsupported APP '{app_key}'. Use 'youtube' or 'ytm'.")
    sys.exit(1)

if not version:
    print("ERROR: VERSION is missing (not passed and not found in youtube.txt / youtube_music.txt)")
    sys.exit(1)

cfg = APP_CONFIG[app_key]
if not output_filename:
    output_filename = cfg["default_out"]

BASE = "https://www.apkmirror.com"
V = version.replace(".", "-")
UA = "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 Chrome/140.0.0.0 Mobile Safari/537.36"
ARIA2_CONNECTIONS = os.environ.get("ARIA2_CONNECTIONS", "8").strip() or "8"
MAX_HTML_RETRIES = 3


# ============================================================
# HELPERS
# ============================================================

def log(msg: str) -> None:
    print(f"[{cfg['label']} {version}] {msg}", flush=True)


def fetch_html(url: str) -> str:
    if shutil.which("curl"):
        try:
            result = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--max-redirs", "10",
                    "--connect-timeout", "20",
                    "--max-time", "45",
                    "--retry", "2",
                    "-A", UA,
                    url,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            if result.returncode == 0 and result.stdout:
                return result.stdout
        except Exception as e:
            log(f"curl error: {e}")

    if shutil.which("wget"):
        try:
            result = subprocess.run(
                [
                    "wget",
                    "-q",
                    "--max-redirect=10",
                    "--timeout=45",
                    "--tries=2",
                    "-U", UA,
                    url,
                    "-O", "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            return result.stdout
        except Exception as e:
            log(f"wget error: {e}")

    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def peek_remote_filename(url: str) -> str:
    if not shutil.which("curl"):
        return ""
    try:
        res = subprocess.run(
            [
                "curl",
                "-sIL",
                "--max-redirs", "10",
                "--connect-timeout", "10",
                "--max-time", "20",
                "-A", UA,
                url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        headers = res.stdout or ""
        matches = re.findall(r'content-disposition:.*filename\*?=[\'"]?(?:UTF-8\'\')?([^;\r\n"\']+)', headers, re.I)
        if matches:
            return urllib.parse.unquote(matches[-1].strip())
        loc_matches = re.findall(r'^location:\s*(\S+)', headers, re.I | re.M)
        if loc_matches:
            return os.path.basename(urllib.parse.urlparse(loc_matches[-1]).path)
    except Exception:
        pass
    return ""


def download_with_aria2c(url: str, filename: str) -> None:
    abs_path = os.path.abspath(filename)
    out_dir = os.path.dirname(abs_path) or "."
    out_name = os.path.basename(abs_path)
    os.makedirs(out_dir, exist_ok=True)

    cmd = [
        "aria2c",
        "--console-log-level=warn",
        "--summary-interval=0",
        "--allow-overwrite=true",
        "--auto-file-renaming=false",
        "--file-allocation=none",
        "--check-certificate=true",
        "--max-tries=5",
        "--retry-wait=2",
        "--connect-timeout=20",
        "--timeout=60",
        "-x", ARIA2_CONNECTIONS,
        "-s", ARIA2_CONNECTIONS,
        "-k", "1M",
        "-U", UA,
        "-d", out_dir,
        "-o", out_name,
        url,
    ]
    subprocess.run(cmd, check=True)


def download_with_wget(url: str, filename: str) -> None:
    subprocess.run(
        [
            "wget",
            "-q",
            "--max-redirect=10",
            "--timeout=120",
            "--tries=5",
            "-U", UA,
            url,
            "-O", filename,
        ],
        check=True,
    )


def download(url: str, filename: str) -> str:
    if shutil.which("aria2c"):
        try:
            log(f"Downloading with aria2c (-x {ARIA2_CONNECTIONS} -s {ARIA2_CONNECTIONS})...")
            download_with_aria2c(url, filename)
            return "aria2c"
        except Exception as exc:
            log(f"aria2c failed ({exc}), falling back to wget...")
            for stale in (filename, f"{filename}.aria2"):
                if os.path.exists(stale):
                    try:
                        os.remove(stale)
                    except OSError:
                        pass

    if shutil.which("wget"):
        log("Downloading with wget...")
        download_with_wget(url, filename)
        return "wget"

    log("Downloading with urllib...")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as resp, open(filename, "wb") as out:
        shutil.copyfileobj(resp, out)
    return "urllib"


def clean_url(url: str) -> str:
    if not url:
        return url
    return url.replace("&amp;", "&").replace("amp;", "").strip()


def absolute_url(url: str, base: str):
    url = clean_url(url)
    if not url:
        return None
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("//"):
        return "https:" + url
    return urllib.parse.urljoin(base, url)


# ============================================================
# APKMIRROR PARSERS
# ============================================================

def find_download_button(html: str) -> tuple[str | None, str]:
    if not html:
        return None, ""

    patterns = [
        r'<a[^>]*class=["\'][^"\']*downloadButton[^"\']*["\'][^>]*href=["\']([^"\']+)["\'][^>]*>([\s\S]{0,300}?)</a>',
        r'<a[^>]*href=["\']([^"\']+)["\'][^>]*class=["\'][^"\']*downloadButton[^"\']*["\'][^>]*>([\s\S]{0,300}?)</a>',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match and match.group(1):
            inner_text = re.sub(r"<[^>]+>", " ", match.group(2) or "")
            inner_text = " ".join(inner_text.split())
            return clean_url(match.group(1)), inner_text

    fallback = re.search(r'downloadButton[\s\S]{0,2000}?href=["\']([^"\']+)["\']', html, re.IGNORECASE)
    if fallback and fallback.group(1):
        return clean_url(fallback.group(1)), ""
    return None, ""


def is_bundle_button_text(button_text: str) -> bool:
    return "bundle" in (button_text or "").lower()


def find_here(html: str):
    if not html:
        return None

    patterns = [
        r'href=["\']([^"\']+)["\'][^>]*>\s*here\s*<',
        r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>\s*here\s*</a>',
        r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>[\s\S]{0,300}?\bhere\b[\s\S]{0,300}?</a>',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match and match.group(1):
            return clean_url(match.group(1))
    return None


# ============================================================
# FILE VALIDATION
# ============================================================

def check_file(filename: str) -> str:
    if not os.path.exists(filename):
        return "invalid"

    try:
        with zipfile.ZipFile(filename, "r") as zf:
            names = zf.namelist()
            if any(n == "base.apk" or n.startswith("splits/") or "split_config." in n for n in names):
                return "bundle"
            if "AndroidManifest.xml" in names:
                return "apk"
    except Exception as e:
        log(f"File check error: {e}")

    return "invalid"


# ============================================================
# CANDIDATE PROCESSOR
# ============================================================

def candidate(relative_path: str, number: int, total: int) -> bool:
    page = f"{BASE}/apk/{relative_path}"
    temp = f"{app_key}-{os.getpid()}-{number}.tmp"
    t0 = time.monotonic()

    log(f"=== CANDIDATE {number}/{total}: {page} ===")

    try:
        html = fetch_html(page)
        if not html:
            raise RuntimeError("Không tải được APKMirror page")

        button, button_text = find_download_button(html)
        retry = 0
        while not button and retry < MAX_HTML_RETRIES:
            retry += 1
            log(f"Retry downloadButton {retry}/{MAX_HTML_RETRIES}...")
            time.sleep(2)
            html = fetch_html(page)
            button, button_text = find_download_button(html)

        if not button:
            raise RuntimeError("Không tìm thấy downloadButton")

        if is_bundle_button_text(button_text):
            log(f"Download button indicates bundle ('{button_text}') - skip before downloading.")
            return False

        download_page = absolute_url(button, page)
        if not download_page:
            raise RuntimeError("Download page URL không hợp lệ")

        log(f"DOWNLOAD PAGE ({button_text or 'button'}): {download_page}")

        html2 = fetch_html(download_page)
        if not html2:
            raise RuntimeError("Không tải được download page")

        real_url = find_here(html2)
        retry = 0
        while not real_url and retry < MAX_HTML_RETRIES:
            retry += 1
            log(f"Retry final URL {retry}/{MAX_HTML_RETRIES}...")
            time.sleep(2)
            html2 = fetch_html(download_page)
            real_url = find_here(html2)

        if not real_url:
            raise RuntimeError("Không tìm thấy link 'here'")

        real_url = absolute_url(real_url, download_page)
        if not real_url:
            raise RuntimeError("Final download URL không hợp lệ")

        remote_name = peek_remote_filename(real_url)
        if remote_name.lower().endswith((".apkm", ".xapk", ".apks")):
            log(f"Remote filename is bundle ({remote_name}) - skip before downloading.")
            return False

        log(f"REAL DOWNLOAD: {real_url}")

        for stale in (temp, f"{temp}.aria2"):
            if os.path.exists(stale):
                os.remove(stale)

        dl_start = time.monotonic()
        tool_used = download(real_url, temp)
        dl_sec = time.monotonic() - dl_start

        file_type = check_file(temp)
        log(f"FILE TYPE: {file_type} (downloaded via {tool_used} in {dl_sec:.1f}s)")

        if file_type != "apk":
            log(f"Skipping ({file_type}).")
            for stale in (temp, f"{temp}.aria2"):
                if os.path.exists(stale):
                    os.remove(stale)
            return False

        out_parent = os.path.dirname(os.path.abspath(output_filename))
        if out_parent:
            os.makedirs(out_parent, exist_ok=True)
        if os.path.exists(output_filename):
            os.remove(output_filename)

        shutil.move(temp, output_filename)
        size_mb = os.path.getsize(output_filename) / 1024 / 1024
        total_sec = time.monotonic() - t0
        speed_mb_s = (size_mb / dl_sec) if dl_sec > 0 else 0.0

        log(f"SUCCESS: {output_filename} | {size_mb:.2f} MB | dl={dl_sec:.1f}s ({speed_mb_s:.2f} MB/s) | total={total_sec:.1f}s")
        return True

    except Exception as error:
        log(f"Candidate {number} failed: {error}")
        for stale in (temp, f"{temp}.aria2"):
            if os.path.exists(stale):
                try:
                    os.remove(stale)
                except OSError:
                    pass
        return False


# ============================================================
# MAIN
# ============================================================

def main() -> None:
    prefix_dir = f"{cfg['dir_prefix']}-{V}-release"
    slug = f"{cfg['slug_prefix']}-{V}"

    candidates = [
        f"{prefix_dir}/{slug}-2-android-apk-download/",
        f"{prefix_dir}/{slug}-android-apk-download/",
        f"{prefix_dir}/{slug}-3-android-apk-download/",
        f"{prefix_dir}/{slug}-4-android-apk-download/",
    ]

    log(f"Starting APKMirror download (pkg={cfg['pkg']}, out={output_filename}, aria2c={bool(shutil.which('aria2c'))})")

    for i, path in enumerate(candidates, start=1):
        if candidate(path, i, len(candidates)):
            return

    raise RuntimeError(f"Không tìm thấy NORMAL APK cho {cfg['label']} {version}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Interrupted by user")
        sys.exit(130)
    except Exception as error:
        log(f"ERROR: {error}")
        sys.exit(1)
