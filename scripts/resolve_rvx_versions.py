import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter


# ============================================================
# CONFIG
# ============================================================

RVX_REPO = "lavinhoque33/revanced-patches"
RVX_DEFAULT_REF = "rvx-latest"

YT_PACKAGE = "com.google.android.youtube"
YTM_PACKAGE = "com.google.android.apps.youtube.music"

FULL_VER_RE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,3})\.(\d{1,3})(?![\d.])")

YT_MAJOR_MIN, YT_MAJOR_MAX = 19, 30
YTM_MAJOR_MIN, YTM_MAJOR_MAX = 7, 15

USER_AGENT = "github-actions-rvx-version-resolver"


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


def fetch_json(url: str, timeout: int = 20):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pick_best_version(counts: Counter, major_min: int, major_max: int) -> str:
    valid = [
        (cnt, ver_tuple(ver), ver)
        for ver, cnt in counts.items()
        if is_valid_full_version(ver, major_min, major_max)
    ]
    if not valid:
        return ""
    valid.sort(reverse=True)
    return valid[0][2]


def resolve_from_patches_json(ref: str, repo: str = RVX_REPO) -> tuple[str, str, Counter, Counter]:
    refs_to_try: list[str] = []
    if ref and ref.strip():
        refs_to_try.append(ref.strip())
    if RVX_DEFAULT_REF not in refs_to_try:
        refs_to_try.append(RVX_DEFAULT_REF)

    last_err = None
    for candidate_ref in refs_to_try:
        url = f"https://raw.githubusercontent.com/{repo}/{candidate_ref}/patches-list.json"
        try:
            data = fetch_json(url)
            patches = data.get("patches", []) if isinstance(data, dict) else []
            if not patches:
                continue

            yt_counts_default: Counter = Counter()
            yt_counts_all: Counter = Counter()
            ytm_counts_default: Counter = Counter()
            ytm_counts_all: Counter = Counter()

            for patch in patches:
                if not isinstance(patch, dict):
                    continue
                is_default = bool(patch.get("use", False))
                compat = patch.get("compatiblePackages") or {}
                if not isinstance(compat, dict):
                    continue

                yt_vers = compat.get(YT_PACKAGE) or []
                if isinstance(yt_vers, list):
                    for v in yt_vers:
                        vs = str(v).strip()
                        if is_valid_full_version(vs, YT_MAJOR_MIN, YT_MAJOR_MAX):
                            yt_counts_all[vs] += 1
                            if is_default:
                                yt_counts_default[vs] += 1

                ytm_vers = compat.get(YTM_PACKAGE) or []
                if isinstance(ytm_vers, list):
                    for v in ytm_vers:
                        vs = str(v).strip()
                        if is_valid_full_version(vs, YTM_MAJOR_MIN, YTM_MAJOR_MAX):
                            ytm_counts_all[vs] += 1
                            if is_default:
                                ytm_counts_default[vs] += 1

            yt_counts = yt_counts_default or yt_counts_all
            ytm_counts = ytm_counts_default or ytm_counts_all
            yt_best = pick_best_version(yt_counts, YT_MAJOR_MIN, YT_MAJOR_MAX)
            ytm_best = pick_best_version(ytm_counts, YTM_MAJOR_MIN, YTM_MAJOR_MAX)
            print(f"Fetched patches-list.json from ref '{candidate_ref}' (version={data.get('version', 'unknown')})")
            return yt_best, ytm_best, yt_counts, ytm_counts
        except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, ValueError) as exc:
            last_err = exc
            print(f"Note: failed to read patches-list.json at ref '{candidate_ref}': {exc}")

    if last_err:
        print(f"Falling back after patches-list.json error: {last_err}")
    return "", "", Counter(), Counter()


def resolve_from_morphe_cli(jar_path: str, bundle_path: str, package_name: str, major_min: int, major_max: int) -> str:
    if not (jar_path and os.path.isfile(jar_path) and bundle_path and os.path.isfile(bundle_path)):
        return ""

    cmd = [
        "java", "-jar", jar_path,
        "list-versions",
        "-p", bundle_path,
        "--filter-package-names", package_name,
    ]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        output = proc.stdout or ""
    except Exception as exc:
        print(f"Note: morphe CLI list-versions failed for {package_name}: {exc}")
        return ""

    if proc.returncode != 0:
        print(f"Note: morphe CLI list-versions exited {proc.returncode} for {package_name}")
        return ""

    versions: dict[str, int] = {}
    for line in output.splitlines():
        m_ver = FULL_VER_RE.search(line)
        if not m_ver:
            continue
        ver = f"{int(m_ver.group(1))}.{int(m_ver.group(2))}.{int(m_ver.group(3))}"
        if not is_valid_full_version(ver, major_min, major_max):
            continue
        m_cnt = re.search(r"\((\d+)\s+patch", line, re.IGNORECASE)
        cnt = int(m_cnt.group(1)) if m_cnt else 1
        versions[ver] = max(versions.get(ver, 0), cnt)

    if not versions:
        return ""
    return pick_best_version(Counter(versions), major_min, major_max)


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
    parser = argparse.ArgumentParser(description="Resolve RVX (lavinhoque33) YouTube and YouTube Music versions.")
    parser.add_argument("--repo", default=RVX_REPO, help="GitHub repo hosting RVX patches")
    parser.add_argument("--ref", default=os.environ.get("RVX_PATCHES_RAW_TAG", ""), help="Git tag or branch ref")
    parser.add_argument("--jar", default="", help="Optional path to morphe-desktop JAR for CLI fallback")
    parser.add_argument("--bundle", default="", help="Optional path to patches-rvx.mpp for CLI fallback")
    parser.add_argument("--yt-version", default=os.environ.get("INPUT_RVX_YT_VER", ""), help="Override YT version")
    parser.add_argument("--ytm-version", default=os.environ.get("INPUT_RVX_YTM_VER", ""), help="Override YTM version")
    parser.add_argument("--yt-out", default="youtube_rvx.txt", help="Output file path for RVX YT version")
    parser.add_argument("--ytm-out", default="youtube_music_rvx.txt", help="Output file path for RVX YTM version")
    parser.add_argument("--env-file", default="", help="Optional path to write RVX_YT_VER=... and RVX_YTM_VER=...")
    parser.add_argument(
        "--allow-any-major",
        action="store_true",
        help="Allow manual override versions outside configured major ranges",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    yt_ver = args.yt_version.strip()
    ytm_ver = args.ytm_version.strip()

    yt_min = 1 if args.allow_any_major else YT_MAJOR_MIN
    yt_max = 99 if args.allow_any_major else YT_MAJOR_MAX
    ytm_min = 1 if args.allow_any_major else YTM_MAJOR_MIN
    ytm_max = 99 if args.allow_any_major else YTM_MAJOR_MAX

    if yt_ver and not is_valid_full_version(yt_ver, yt_min, yt_max):
        print(f"ERROR: Provided RVX YT version '{yt_ver}' is invalid or outside major {yt_min}-{yt_max}.")
        sys.exit(1)
    if ytm_ver and not is_valid_full_version(ytm_ver, ytm_min, ytm_max):
        print(f"ERROR: Provided RVX YTM version '{ytm_ver}' is invalid or outside major {ytm_min}-{ytm_max}.")
        sys.exit(1)

    source_used = "override"
    if not yt_ver or not ytm_ver:
        j_yt, j_ytm, yt_counts, ytm_counts = resolve_from_patches_json(args.ref, repo=args.repo)
        if yt_counts or ytm_counts:
            source_used = "patches-list.json"
            print("Matched RVX YT versions:", sorted(yt_counts.items(), key=lambda x: ver_tuple(x[0])))
            print("Matched RVX YTM versions:", sorted(ytm_counts.items(), key=lambda x: ver_tuple(x[0])))
        if not yt_ver and j_yt:
            yt_ver = j_yt
        if not ytm_ver and j_ytm:
            ytm_ver = j_ytm

    if not yt_ver and args.jar and args.bundle:
        yt_ver = resolve_from_morphe_cli(args.jar, args.bundle, YT_PACKAGE, YT_MAJOR_MIN, YT_MAJOR_MAX)
        if yt_ver:
            source_used = f"{source_used}+morphe-cli" if source_used != "override" else "morphe-cli"

    if not ytm_ver and args.jar and args.bundle:
        ytm_ver = resolve_from_morphe_cli(args.jar, args.bundle, YTM_PACKAGE, YTM_MAJOR_MIN, YTM_MAJOR_MAX)
        if ytm_ver:
            source_used = f"{source_used}+morphe-cli" if source_used != "override" else "morphe-cli"

    if not yt_ver:
        print("ERROR: Could not resolve any RVX YouTube version (X.Y.Z).")
        sys.exit(1)
    if not ytm_ver:
        print("ERROR: Could not resolve any RVX YouTube Music version (X.Y.Z).")
        sys.exit(1)

    print(f"RVX source used: {source_used}")
    print(f"Resolved RVX YouTube version: {yt_ver}")
    print(f"Resolved RVX YouTube Music version: {ytm_ver}")

    write_version_file(args.yt_out, yt_ver)
    write_version_file(args.ytm_out, ytm_ver)

    if args.env_file:
        with open(args.env_file, "w", encoding="utf-8") as f:
            f.write(f"RVX_YT_VER={yt_ver}\n")
            f.write(f"RVX_YTM_VER={ytm_ver}\n")


if __name__ == "__main__":
    main()
