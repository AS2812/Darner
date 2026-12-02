#!/usr/bin/env python3
"""Publish mirrored releases with the repository's short-lived workflow token."""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from relay import Relay

API = "https://api.github.com/repos/tyr0nsur/Darner"


class ApiError(RuntimeError):
    def __init__(self, method, status, details):
        self.status = status
        super().__init__(f"GitHub rejected {method} ({status}){details}")


def validation_details(error):
    # Limit the log to structured field/code identifiers. A validation message
    # can include the submitted release content or an external download URL.
    try:
        payload = json.load(error)
    except (ValueError, OSError):
        return ""
    if not isinstance(payload, dict) or not isinstance(payload.get("errors"), list):
        return ""
    problems = []
    for item in payload["errors"][:8]:
        if not isinstance(item, dict):
            continue
        identifiers = [item.get(key, "") for key in ("resource", "field", "code")]
        if all(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_]*", value) for value in identifiers):
            problems.append("/".join(value for value in identifiers if value))
    summary = ", ".join(problem for problem in problems if problem)
    return f": {summary}" if summary else ""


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
        raise ApiError(method, error.code, validation_details(error)) from None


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
        current = existing.get(name)
        declared = f"sha256:{asset['sha256']}" if asset.get("sha256") else None
        if declared and current and current["size"] == asset["size"] and current.get("digest") == declared:
            continue
        if asset.get("message"):
            setting = os.environ.get("MIRROR_MESSAGE_RELAY")
            if not setting:
                raise RuntimeError("The announcement relay credential is missing")
            data = Relay(json.loads(setting)).download(record, asset)
            digest = declared
        else:
            data, digest = download(record["tag"], asset)
        if current and current["size"] == len(data) and current.get("digest") == digest:
            continue
        if current and asset.get("message") and current["state"] == "uploaded":
            raise ValueError(f"{name} already exists with a different checksum")
        if current:
            request(f"releases/assets/{current['id']}", "DELETE")
        upload = release["upload_url"].split("{", 1)[0] + "?" + urlencode({"name": name})
        uploaded, _ = request(upload, "POST", raw=data)
        if uploaded["state"] != "uploaded" or uploaded["size"] != len(data) or uploaded.get("digest") != digest:
            raise RuntimeError(f"Could not verify uploaded release asset {name}")
        print(f"Verified {name} ({digest})")
    # A migrated release may retain metadata while its files stay on the mirror.


def published_release(tag):
    try:
        release, _ = request(f"releases/tags/{quote(tag, safe='')}")
    except ApiError as error:
        if error.status != 404:
            raise
        return None
    if release["tag_name"] != tag:
        raise ValueError(f"GitHub returned a different release for {tag}")
    return None if release["draft"] else release


def apply_release(record, release, latest):
    update_assets(record, release)
    changes = {key: record[key] for key in ("name", "body", "prerelease") if release[key] != record[key]}
    if release["draft"]:
        changes["draft"] = False
        changes["make_latest"] = "true" if record["tag"] == latest else "false"
    elif changes.get("prerelease") is False and record["tag"] == latest:
        changes["make_latest"] = "true"
    if changes:
        request(f"releases/{release['id']}", "PATCH", changes)


def publish():
    records = json.loads(Path("releases.json").read_text(encoding="utf-8"))["releases"]
    stable = [record["tag"] for record in records if not record["prerelease"]]
    latest = stable[-1] if stable else None
    existing = {}
    for release in pages("releases"):
        tag = release["tag_name"]
        selected = existing.get(tag)
        # Keep the published release regardless of API ordering. Otherwise
        # resume one draft consistently across runs.
        if selected is None or (release["draft"], release["id"]) < (selected["draft"], selected["id"]):
            existing[tag] = release

    for record in records:
        tag = record["tag"]
        release = existing.get(tag)
        if release is None or release["draft"]:
            release = published_release(tag) or release
        if release is None:
            # GitHub can create a missing tag at main when a draft is published.
            # Wait for the mirrored tag to be visible before creating a release.
            request(f"git/ref/tags/{quote(tag, safe='/')}")
            desired = {key: record[key] for key in ("name", "body", "prerelease")}
            release, _ = request("releases", "POST", {"tag_name": tag, **desired, "draft": True})
        try:
            apply_release(record, release, latest)
        except ApiError as error:
            if not release["draft"] or error.status != 422:
                raise
            published = published_release(tag)
            if published is None:
                raise
            apply_release(record, published, latest)
    print(f"Synchronized {len(records)} releases")


if __name__ == "__main__":
    publish()
