"""Versioned caching for public static assets only; never cache user pages."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from flask import request

_ASSET_SUFFIXES = {".css", ".js", ".mjs", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".gif", ".woff", ".woff2"}


@lru_cache(maxsize=512)
def _digest(path, mtime_ns, ctime_ns, size):
    # The stat values invalidate the memoized digest when an asset changes.
    with open(path, "rb") as stream:
        return sha256(stream.read()).hexdigest()[:24]


def asset_version(static_root, filename):
    if not static_root or not isinstance(filename, str):
        return None
    try:
        root = Path(static_root).resolve()
        path = (root / filename).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in _ASSET_SUFFIXES:
            return None
        if not path.is_file():
            return None
        info = path.stat()
        return _digest(str(path), info.st_mtime_ns, info.st_ctime_ns, info.st_size)
    except (OSError, ValueError, RuntimeError):
        return None


def configure_asset_cache(app):
    @app.url_defaults
    def version_static_url(endpoint, values):
        if endpoint != "static" or "v" in values:
            return
        version = asset_version(app.static_folder, values.get("filename"))
        if version:
            values["v"] = version

    @app.after_request
    def cache_versioned_static(response):
        # Only successful static GET/HEAD responses with the current version.
        # Unversioned URLs, missing assets and all HTML retain existing policy.
        if (request.endpoint == "static" and request.method in {"GET", "HEAD"}
                and response.status_code in {200, 304} and request.args.get("v")):
            filename = (request.view_args or {}).get("filename")
            if request.args["v"] == asset_version(app.static_folder, filename):
                response.headers["Cache-Control"] = "public, max-age=86400"
        return response
