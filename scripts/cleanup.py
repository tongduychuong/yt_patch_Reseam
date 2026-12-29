import json
import os
import urllib.error
import urllib.request


def gh_req(method: str, url: str, headers: dict, data=None):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else None


def cleanup_workflow_runs(
    repo: str,
    headers: dict,
    current_run_id: int,
    keep_count: int = 5,
    workflow_file: str = "",
) -> None:
    if workflow_file:
        url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow_file}/runs?per_page=100"
    else:
        url = f"https://api.github.com/repos/{repo}/actions/runs?per_page=100"

    runs_data = gh_req("GET", url, headers)
    runs = (runs_data or {}).get("workflow_runs", [])
    runs.sort(key=lambda r: r.get("id", 0), reverse=True)

    keep_run_ids = {r.get("id") for r in runs[:keep_count]}
    keep_run_ids.add(current_run_id)

    scope = workflow_file or "all workflows"
    for r in runs:
        rid = r.get("id")
        if rid and rid not in keep_run_ids:
            try:
                gh_req("DELETE", f"https://api.github.com/repos/{repo}/actions/runs/{rid}", headers)
                print(f"[{scope}] Deleted old workflow run: {rid}")
            except urllib.error.HTTPError as e:
                print(f"[{scope}] Skip run {rid} (HTTP {e.code})")


def delete_release_and_tag(repo: str, headers: dict, rel: dict, kept_tags: set[str], scope: str) -> None:
    rel_id = rel.get("id")
    tag_name = (rel.get("tag_name") or "").strip()
    if rel_id:
        try:
            gh_req("DELETE", f"https://api.github.com/repos/{repo}/releases/{rel_id}", headers)
            print(f"[{scope}] Deleted old release: {tag_name or rel_id}")
        except urllib.error.HTTPError as e:
            print(f"[{scope}] Failed to delete release {rel_id}: HTTP {e.code}")

    if tag_name and tag_name not in kept_tags:
        try:
            gh_req("DELETE", f"https://api.github.com/repos/{repo}/git/refs/tags/{tag_name}", headers)
            print(f"[{scope}] Deleted old git tag: {tag_name}")
        except urllib.error.HTTPError as e:
            print(f"[{scope}] Skip deleting tag {tag_name} (HTTP {e.code})")


def cleanup_releases_and_tags(
    repo: str,
    headers: dict,
    keep_count: int = 1,
    tag_prefix: str = "",
    keep_prefixes: list[str] | None = None,
    legacy_prefixes: list[str] | None = None,
) -> None:
    all_releases = gh_req("GET", f"https://api.github.com/repos/{repo}/releases?per_page=100", headers) or []
    all_releases.sort(
        key=lambda rel: (rel.get("published_at") or "", rel.get("id") or 0),
        reverse=True,
    )

    prefixes = [p.strip() for p in (keep_prefixes or []) if p.strip()]
    if not prefixes and tag_prefix:
        prefixes = [tag_prefix.strip()]

    kept_tags: set[str] = set()
    to_delete: list[tuple[str, dict]] = []

    if prefixes:
        has_kept_reseam = False
        for prefix in prefixes:
            group = [r for r in all_releases if (r.get("tag_name") or "").strip().startswith(prefix)]
            kept_group = group[:keep_count]
            group_kept_tags = {
                (rel.get("tag_name") or "").strip()
                for rel in kept_group
                if (rel.get("tag_name") or "").strip()
            }
            kept_tags.update(group_kept_tags)
            if prefix == "reseam-" and kept_group:
                has_kept_reseam = True
            print(f"[prefix='{prefix}'] Keeping latest release(s): {', '.join(sorted(group_kept_tags)) or '(none)'}")
            for rel in group[keep_count:]:
                to_delete.append((f"prefix='{prefix}'", rel))

        for lp in (legacy_prefixes or []):
            lp = lp.strip()
            if not lp:
                continue
            # Chỉ xóa release legacy (build-*) khi đã có ít nhất 1 release reseam-* mới
            if lp == "build-" and not has_kept_reseam:
                print(f"[legacy='{lp}'] Skipping cleanup until a 'reseam-*' release exists.")
                continue
            legacy_group = [r for r in all_releases if (r.get("tag_name") or "").strip().startswith(lp)]
            for rel in legacy_group:
                to_delete.append((f"legacy='{lp}'", rel))
    else:
        kept_releases = all_releases[:keep_count]
        kept_tags = {
            (rel.get("tag_name") or "").strip()
            for rel in kept_releases
            if (rel.get("tag_name") or "").strip()
        }
        print(f"[all releases] Keeping latest release(s): {', '.join(sorted(kept_tags)) or '(none)'}")
        for rel in all_releases[keep_count:]:
            to_delete.append(("all releases", rel))

    for scope, rel in to_delete:
        delete_release_and_tag(repo, headers, rel, kept_tags, scope)


def main() -> None:
    repo = os.environ["GH_REPO"].strip()
    token = os.environ["GH_TOKEN"].strip()
    current_run_id = int(os.environ["CURRENT_RUN_ID"])
    keep_runs = int(os.environ.get("KEEP_RUNS", "5"))
    keep_releases = int(os.environ.get("KEEP_RELEASES", "1"))
    workflow_file = os.environ.get("WORKFLOW_FILE", "").strip()
    tag_prefix = os.environ.get("TAG_PREFIX", "").strip()
    keep_prefixes = [p.strip() for p in os.environ.get("KEEP_PREFIXES", "").split(",") if p.strip()]
    legacy_prefixes = [p.strip() for p in os.environ.get("LEGACY_PREFIXES", "").split(",") if p.strip()]

    headers = {
        "User-Agent": "github-actions-cleanup",
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
    }

    cleanup_workflow_runs(
        repo,
        headers,
        current_run_id,
        keep_count=keep_runs,
        workflow_file=workflow_file,
    )
    cleanup_releases_and_tags(
        repo,
        headers,
        keep_count=keep_releases,
        tag_prefix=tag_prefix,
        keep_prefixes=keep_prefixes,
        legacy_prefixes=legacy_prefixes,
    )


if __name__ == "__main__":
    main()
