"""Opt-in public release metadata for ftpsrv. Never send device data."""

import json
import re
from http.client import HTTPException, HTTPSConnection

RELEASE_PATH = "/repos/ps5-payload-dev/ftpsrv/releases/latest"
TAG = re.compile(r"v?[0-9]{1,6}(?:[.][0-9]{1,6}){1,2}")
ASSET = "ftpsrv-ps5.elf"


def release(timeout=8):
    """Return the validated latest stable release metadata or None."""
    client = HTTPSConnection("api.github.com", timeout=timeout)
    try:
        client.request(
            "GET",
            RELEASE_PATH,
            headers={
                "User-Agent": "Nero-version-check",
                "Accept": "application/vnd.github+json",
            },
        )
        response = client.getresponse()
        if response.status != 200:
            return None
        body = response.read(131073)
        if len(body) > 131072:
            return None
        result = json.loads(body)
        if (
            not isinstance(result, dict)
            or result.get("draft") is not False
            or result.get("prerelease") is not False
        ):
            return None
        tag = result.get("tag_name")
        if not isinstance(tag, str) or not TAG.fullmatch(tag):
            return None
        assets = {}
        for item in result.get("assets", []):
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                return None
            digest = item.get("digest")
            size = item.get("size")
            url = item.get("browser_download_url")
            if (
                not isinstance(digest, str)
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                or type(size) is not int
                or not 0 < size <= 16 * 1024 * 1024
                or not isinstance(url, str)
                or not url.startswith("https://github.com/ps5-payload-dev/ftpsrv/releases/download/")
            ):
                return None
            assets[item["name"]] = {
                "digest": digest,
                "size": size,
                "url": url,
            }
        if ASSET not in assets:
            return None
        return {"tag": tag, "assets": assets}
    except (OSError, HTTPException, ValueError, RecursionError):
        return None
    finally:
        client.close()


def latest():
    info = release()
    return None if info is None else info["tag"]
