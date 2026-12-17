"""Find, download and unpack Steam's UI (the steamui folder) from Valve's public CDN.

Valve's Windows client manifests name the current build of each branch and its steamui_websrc_all package. That
package is byte-identical to a Steam Deck's ~/.steam/steam/steamui (checked for stable 1794536281), and Valve keeps
old packages, so a build can be fetched again later from the file name recorded in builds/.
"""
from __future__ import annotations
import hashlib
import os
import re
import shutil
import ssl
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass

CDN = "https://client-update.steamstatic.com"
MANIFESTS = {"stable": "steam_client_win64", "beta": "steam_client_publicbeta_win64"}
USER_AGENT = "cssloader-mappings"


@dataclass
class Release:
    branch: str
    version: str
    file: str     # steamui_websrc_all.zip.<sha1>
    sha256: str
    size: int

    @property
    def package(self) -> dict:
        return {"file": self.file, "sha256": self.sha256}


SYSTEM_CA_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")


def _tls_context() -> ssl.SSLContext:
    """Python's default trust store, or the system's bundle when Python ships without one (python.org on macOS)."""
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and not os.environ.get("SSL_CERT_FILE"):
        bundle = next((p for p in SYSTEM_CA_BUNDLES if os.path.isfile(p)), None)
        if bundle:
            context.load_verify_locations(cafile=bundle)
    return context


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120, context=_tls_context()) as response:
        return response.read()


def parse_manifest(text: str, branch: str) -> Release:
    version = re.search(r'"version"\s*"(\d+)"', text)
    block = re.search(r'"steamui_websrc_all"\s*\{(.*?)\}', text, re.S)
    if not version or not block:
        raise ValueError("manifest has no version or no steamui_websrc_all package")
    field = lambda name: re.search(rf'"{name}"\s*"([^"]+)"', block.group(1)).group(1)
    file = field("file")
    if not re.fullmatch(r"steamui_websrc_all\.zip\.[0-9a-f]{40}", file):
        raise ValueError(f"unexpected package name {file!r}")
    return Release(branch, version.group(1), file, field("sha2"), int(field("size")))


def latest(branch: str) -> Release:
    return parse_manifest(_get(f"{CDN}/{MANIFESTS[branch]}").decode("utf-8", "replace"), branch)


def cached_steamui(cache_dir: str, branch: str, version: str) -> str | None:
    path = os.path.join(cache_dir, "steamui", f"{branch}-{version}")
    return path if os.path.isfile(os.path.join(path, "index.html")) else None


def extract(zip_path: str, dest: str):
    """Unpack the package's steamui/ into dest. Valve's zips mix \\ and / in their paths."""
    root = os.path.realpath(dest)
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/") or not name.startswith("steamui/"):
                continue
            target = os.path.realpath(os.path.join(root, name[len("steamui/"):]))
            if not target.startswith(root + os.sep):
                raise ValueError(f"package entry escapes the folder: {info.filename!r}")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def fetch(cache_dir: str, branch: str, version: str, package: dict, log=print) -> str:
    """The steamui folder of a build, downloading and unpacking its package on first use."""
    cached = cached_steamui(cache_dir, branch, version)
    if cached:
        return cached
    log(f"downloading {package['file']} for {branch}/{version}")
    data = _get(f"{CDN}/{package['file']}")
    digest = hashlib.sha256(data).hexdigest()
    if digest != package["sha256"]:
        raise ValueError(f"{package['file']}: sha256 {digest}, expected {package['sha256']}")
    dest = os.path.join(cache_dir, "steamui", f"{branch}-{version}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with tempfile.TemporaryDirectory(dir=os.path.dirname(dest)) as work:
        zip_path = os.path.join(work, "package.zip")
        with open(zip_path, "wb") as fp:
            fp.write(data)
        unpacked = os.path.join(work, "steamui")
        extract(zip_path, unpacked)
        os.replace(unpacked, dest)
    return dest


def add_local(cache_dir: str, branch: str, version: str, steamui: str) -> str:
    """Register a steamui folder copied from a client (tools/deck/snapshot.sh) as a build's cache entry."""
    if not os.path.isfile(os.path.join(steamui, "index.html")):
        raise ValueError(f"{steamui} has no index.html; pass the steamui folder itself")
    dest = os.path.join(cache_dir, "steamui", f"{branch}-{version}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.lexists(dest):
        os.remove(dest) if os.path.islink(dest) else shutil.rmtree(dest)
    os.symlink(os.path.abspath(steamui), dest)
    return dest


def is_module_build(steamui: str) -> bool:
    with open(os.path.join(steamui, "index.html"), encoding="utf-8", errors="replace") as fp:
        return 'type="module"' in fp.read()


def clstamp(steamui: str) -> str | None:
    with open(os.path.join(steamui, "index.html"), encoding="utf-8", errors="replace") as fp:
        found = re.search(r"CLSTAMP\s*=\s*[\"'](\d+)[\"']", fp.read())
    return found.group(1) if found else None
