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


def cleanup_releases_and_tags(
    repo: str,
    headers: dict,
    keep_count: int = 1,
    tag_prefix: str = "",
) -> None:
    releases = gh_req("GET", f"https://api.github.com/repos/{repo}/releases?per_page=100", headers) or []

    if tag_prefix:
        releases = [r for r in releases if (r.get("tag_name") or "").strip().startswith(tag_prefix)]

    releases.sort(
        key=lambda rel: (rel.get("published_at") or "", rel.get("id") or 0),
        reverse=True,
    )

    kept_releases = releases[:keep_count]
    kept_tags = {
        (rel.get("tag_name") or "").strip()
        for rel in kept_releases
        if (rel.get("tag_name") or "").strip()
    }
    scope = f"prefix='{tag_prefix}'" if tag_prefix else "all releases"
    print(f"[{scope}] Keeping latest release(s): {', '.join(sorted(kept_tags)) or '(none)'}")

    for rel in releases[keep_count:]:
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


def main() -> None:
    repo = os.environ["GH_REPO"].strip()
    token = os.environ["GH_TOKEN"].strip()
    current_run_id = int(os.environ["CURRENT_RUN_ID"])
    keep_runs = int(os.environ.get("KEEP_RUNS", "5"))
    keep_releases = int(os.environ.get("KEEP_RELEASES", "1"))
    workflow_file = os.environ.get("WORKFLOW_FILE", "").strip()
    tag_prefix = os.environ.get("TAG_PREFIX", "").strip()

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
    )


if __name__ == "__main__":
    main()
