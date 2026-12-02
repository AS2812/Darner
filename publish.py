#!/usr/bin/env python3
"""Publish mirrored releases with the repository's short-lived workflow token."""
import hashlib
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

API = "https://api.github.com/repos/tyr0nsur/Darner"


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(path, method="GET", body=None, raw=None):
    url = path if path.startswith("https://") else f"{API}/{path}"
    hostname = urlsplit(url).netloc
    if hostname not in {"api.github.com", "uploads.github.com"}:
        raise ValueError("Unexpected GitHub endpoint")
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        headers["Content-Type"] = "application/octet-stream"
    try:
        with build_opener(SameOriginRedirect()).open(Request(url, data=data, headers=headers, method=method), timeout=90) as response:
            result = response.read()
            return json.loads(result) if result else None, response.headers.get("Link", "")
    except HTTPError as error:
        raise RuntimeError(f"GitHub rejected {method} ({error.code})") from None


def pages(path):
    page = 1
    while True:
        rows, links = request(f"{path}?per_page=100&page={page}")
        yield from rows
        if 'rel="next"' not in links:
            return
        page += 1


def download(tag, asset):
    name = asset["name"]
    if not name or Path(name).name != name or any(char in name for char in "\\/\r\n"):
        raise ValueError("Invalid asset filename")
    base = os.environ["MIRROR_DOWNLOAD_BASE"].strip().rstrip("/")
    if urlsplit(base).scheme != "https":
        raise ValueError("The release source must use HTTPS")
    url = f"{base}/{quote(tag, safe='')}/{quote(name, safe='')}"
    try:
        with urlopen(Request(url, headers={"User-Agent": "Darner-Mirror/1"}), timeout=90) as response:
            data = response.read(asset["size"] + 1)
    except (HTTPError, OSError):
        raise RuntimeError(f"Could not retrieve release asset {name}") from None
    if len(data) != asset["size"]:
        raise ValueError(f"{name} has a different size than expected")
    digest = hashlib.sha256(data).hexdigest()
    if asset.get("sha256") and asset["sha256"] != digest:
        raise ValueError(f"{name} does not match the published SHA-256")
    return data, f"sha256:{digest}"


def update_assets(record, release):
    existing = {asset["name"]: asset for asset in release["assets"]}
    for asset in record["assets"]:
        name = asset["name"]
        current = existing.pop(name, None)
        declared = f"sha256:{asset['sha256']}" if asset.get("sha256") else None
        if declared and current and current["size"] == asset["size"] and current.get("digest") == declared:
            continue
        data, digest = download(record["tag"], asset)
        if current and current["size"] == len(data) and current.get("digest") == digest:
            continue
        if current:
            request(f"releases/assets/{current['id']}", "DELETE")
        upload = release["upload_url"].split("{", 1)[0] + "?" + urlencode({"name": name})
        uploaded, _ = request(upload, "POST", raw=data)
        if uploaded["state"] != "uploaded" or uploaded["size"] != len(data) or uploaded.get("digest") != digest:
            raise RuntimeError(f"Could not verify uploaded release asset {name}")
        print(f"Verified {name} ({digest})")
    for remaining in existing.values():
        request(f"releases/assets/{remaining['id']}", "DELETE")


def publish():
    records = json.loads(Path("releases.json").read_text(encoding="utf-8"))["releases"]
    existing = {release["tag_name"]: release for release in pages("releases")}
    official = {record["tag"] for record in records}
    stable = [record["tag"] for record in records if not record["prerelease"]]
    latest = stable[-1] if stable else None
    for record in records:
        tag = record["tag"]
        release = existing.get(tag)
        if not release:
            former = next((value for key, value in existing.items()
                           if key.endswith("/" + tag) and key not in official), None)
            release = former
        desired = {"tag_name": tag, "name": record["name"], "body": record["body"],
                   "prerelease": record["prerelease"]}
        if not release:
            release, _ = request("releases", "POST", {**desired, "draft": True})
        update_assets(record, release)
        changes = {key: value for key, value in desired.items() if release[key] != value}
        if release["draft"]:
            changes["draft"] = False
        if changes:
            changes["make_latest"] = "true" if tag == latest else "false"
            request(f"releases/{release['id']}", "PATCH", changes)
    print(f"Synchronized {len(records)} releases")


if __name__ == "__main__":
    publish()
