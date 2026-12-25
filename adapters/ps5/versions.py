"""Opt-in public release metadata. Never send device data or fetch assets."""

import json
import re
from http.client import HTTPException, HTTPSConnection


def latest():
    client = HTTPSConnection("api.github.com", timeout=5)
    try:
        client.request(
            "GET",
            "/repos/ps5-payload-dev/ftpsrv/releases/latest",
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
        if isinstance(tag, str) and re.fullmatch(
            r"v?[0-9]{1,6}(?:[.][0-9]{1,6}){1,2}", tag
        ):
            return tag
    except (OSError, HTTPException, ValueError, RecursionError):
        return None
    finally:
        client.close()
    return None
