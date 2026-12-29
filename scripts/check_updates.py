import json
import os
import re
import urllib.error
import urllib.request


def gh_get_json(url: str, token: str = ""):
    headers = {
        "User-Agent": "github-actions-update-checker",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_repo_tag(target_repo: str, token: str = "") -> str:
    # 1. Thử /releases/latest
    try:
        data = gh_get_json(f"https://api.github.com/repos/{target_repo}/releases/latest", token)
        if isinstance(data, dict):
            tag = (data.get("tag_name") or "").strip()
            if tag:
                return tag
    except urllib.error.HTTPError as e:
        print(f"[{target_repo}] /releases/latest -> HTTP {e.code}")

    # 2. Fallback /releases (lấy release đầu tiên, kể cả prerelease)
    try:
        releases = gh_get_json(f"https://api.github.com/repos/{target_repo}/releases?per_page=5", token)
        if isinstance(releases, list) and releases:
            tag = (releases[0].get("tag_name") or "").strip()
            if tag:
                return tag
    except urllib.error.HTTPError as e:
        print(f"[{target_repo}] /releases -> HTTP {e.code}")

    # 3. Fallback /tags (lấy tag mới nhất nếu repo không tạo Release)
    try:
        tags = gh_get_json(f"https://api.github.com/repos/{target_repo}/tags?per_page=5", token)
        if isinstance(tags, list) and tags:
            tag = (tags[0].get("name") or "").strip()
            if tag:
                return tag
    except urllib.error.HTTPError as e:
        print(f"[{target_repo}] /tags -> HTTP {e.code}")

    raise RuntimeError(f"Không tìm thấy release hoặc tag nào cho {target_repo}")


def extract_tag_for_keyword(keyword: str, text: str) -> str:
    for line in text.splitlines():
        if keyword.lower() in line.lower() and ":" in line:
            after_colon = line.split(":", 1)[1].strip()
            m_link = re.search(
                r"\[([vV]?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9._-]+)?)\]\([^)]+\)",
                after_colon,
            )
            if m_link:
                return m_link.group(1).strip()
            m = re.search(r"([vV]?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9._-]+)?)", after_colon)
            if m:
                return m.group(1).strip()
            cleaned = after_colon.strip("*` ").split()[0] if after_colon.strip("*` ") else ""
            if cleaned:
                return cleaned.strip("*`")
    return ""


def get_latest_release_body(repo: str, token: str, tag_prefix: str = "", allow_legacy_fallback: bool = False) -> str:
    try:
        releases = gh_get_json(f"https://api.github.com/repos/{repo}/releases?per_page=100", token) or []
    except urllib.error.HTTPError as e:
        if e.code == 404:
            print("No releases found yet; proceeding to build.")
            return ""
        raise

    if not isinstance(releases, list) or not releases:
        print("No previous release found yet; proceeding to build.")
        return ""

    releases.sort(
        key=lambda rel: (rel.get("published_at") or "", rel.get("id") or 0),
        reverse=True,
    )

    if tag_prefix:
        matching = [r for r in releases if (r.get("tag_name") or "").strip().startswith(tag_prefix)]
        if matching:
            print(f"Comparing against latest '{tag_prefix}*' release: {matching[0].get('tag_name')}")
            return matching[0].get("body") or ""
        if allow_legacy_fallback:
            legacy = [r for r in releases if (r.get("tag_name") or "").strip().startswith("build-")]
            if legacy:
                print(f"No '{tag_prefix}*' release yet; comparing against legacy release: {legacy[0].get('tag_name')}")
                return legacy[0].get("body") or ""
        print(f"No previous '{tag_prefix}*' release found yet; proceeding to build.")
        return ""

    print(f"Comparing against latest release: {releases[0].get('tag_name')}")
    return releases[0].get("body") or ""


def main() -> None:
    token = os.environ.get("GH_TOKEN", "").strip()
    repo = os.environ["GH_REPO"].strip()
    force = os.environ.get("FORCE_BUILD", "false").strip().lower() == "true"
    source = os.environ.get("SOURCE", "all").strip().lower()
    tag_prefix = os.environ.get("TAG_PREFIX", "").strip()

    if source not in ("all", "reseam", "rvx"):
        raise ValueError(f"Unsupported SOURCE='{source}'. Expected 'all', 'reseam', or 'rvx'.")

    if source == "reseam" and not tag_prefix:
        tag_prefix = "reseam-"
    elif source == "rvx" and not tag_prefix:
        tag_prefix = "rvx-"

    targets = []
    if source in ("all", "reseam"):
        targets.extend([
            ("Reseam/reseam", "cli_tag", "cli_raw_tag", "Reseam CLI"),
            ("Reseam/patches", "patches_tag", "patches_raw_tag", "Reseam Patches"),
        ])
    if source in ("all", "rvx"):
        targets.extend([
            ("MorpheApp/morphe-desktop", "morphe_cli_tag", "morphe_cli_raw_tag", "Morphe CLI"),
            ("lavinhoque33/revanced-patches", "rvx_patches_tag", "rvx_patches_raw_tag", "RVX Patches"),
        ])

    body = get_latest_release_body(
        repo,
        token,
        tag_prefix=tag_prefix,
        allow_legacy_fallback=(source == "reseam"),
    )

    changed = False
    missing_prev = False
    outputs: dict[str, str] = {}

    for target_repo, link_key, raw_key, label in targets:
        latest = resolve_repo_tag(target_repo, token)
        prev = extract_tag_for_keyword(target_repo, body) if body else ""
        if not prev:
            missing_prev = True
        if latest != prev:
            changed = True

        outputs[link_key] = f"[{latest}](https://github.com/{target_repo}/releases/tag/{latest})"
        outputs[raw_key] = latest
        print(f"Latest release {label:15s}: {prev or '(none)'} -> Current: {latest}")

    if missing_prev and body:
        print("DEBUG release body:")
        print(body)

    should_build = changed or force
    outputs["should_build"] = "true" if should_build else "false"
    print(f"Source: {source} | Tag prefix: {tag_prefix or '(any)'} | Changed: {changed} | Force: {force} | Should build: {should_build}")

    github_output = os.environ.get("GITHUB_OUTPUT", "").strip()
    if github_output:
        with open(github_output, "a", encoding="utf-8") as out:
            for k, v in outputs.items():
                out.write(f"{k}={v}\n")


if __name__ == "__main__":
    main()
