"""Cookie Master Bot integration.

The browser extension exports an age-encrypted bundle. Telegram only transports
ciphertext; this module hands the bundle to the local `cookie-jar` CLI and, at
job runtime, materializes a short-lived Netscape cookie file for tools that
need a path. Plaintext cookies are never stored by the bot.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from .redact import redact

BUNDLE_KIND = "cookie-master-bot-bundle"
BUNDLE_VERSION = 1


class CookieJarError(Exception):
    pass


def parse_bundle(raw: bytes) -> dict[str, Any]:
    try:
        bundle = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise CookieJarError("not a cookie bundle JSON file") from e
    if not isinstance(bundle, dict):
        raise CookieJarError("cookie bundle is not a JSON object")
    if bundle.get("kind") != BUNDLE_KIND or bundle.get("version") != BUNDLE_VERSION:
        raise CookieJarError("unsupported cookie bundle")
    for key in ("site", "profile", "recipient", "encrypted_cookies"):
        if not isinstance(bundle.get(key), str) or not bundle[key]:
            raise CookieJarError(f"cookie bundle missing {key}")
    return bundle


def is_bundle_document(media: dict[str, Any]) -> bool:
    if media.get("kind") != "document":
        return False
    name = (media.get("file_name") or "").lower()
    mime = (media.get("mime") or "").lower()
    return name.endswith(".json") and (name.startswith("cookie-master-") or mime == "application/json")


def _safe_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-") or "cookies"


class CookieJar:
    def __init__(self, cfg: Any):
        self.cfg = cfg

    def _binary(self) -> str:
        return str(self.cfg.g("cookie_jar.binary", "/usr/local/bin/cookie-jar"))

    def _home(self) -> str:
        return str(self.cfg.g("cookie_jar.home", "/var/lib/dlbot/cookie-jar"))

    def _identity_file(self) -> str:
        return str(self.cfg.g("cookie_jar.identity_file", "/etc/dlbot/cookie-jar/identity.txt"))

    def _runtime_dir(self) -> Path:
        return Path(str(self.cfg.g("cookie_jar.runtime_dir", "/var/lib/dlbot/cookie-runtime")))

    def _env(self) -> dict[str, str]:
        return {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(self.cfg.path("state") / "home") if hasattr(self.cfg, "path") else "/var/lib/dlbot/home",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "COOKIE_JAR_HOME": self._home(),
            "COOKIE_JAR_IDENTITY_FILE": self._identity_file(),
        }

    async def _run(self, argv: list[str], *, timeout: float = 30.0) -> tuple[int, str, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, env=self._env(), stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
        except FileNotFoundError as e:
            raise CookieJarError("cookie-jar binary is not installed") from e
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise CookieJarError("cookie-jar timed out") from None
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    async def import_bundle_bytes(self, raw: bytes) -> tuple[str, str]:
        bundle = parse_bundle(raw)
        runtime = self._runtime_dir() / "imports"
        runtime.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(runtime, 0o700)
        except OSError:
            pass
        fd, tmp_name = tempfile.mkstemp(prefix="bundle-", suffix=".json", dir=str(runtime))
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.chmod(tmp, 0o600)
            rc, _out, err = await self._run([self._binary(), "import", str(tmp)])
            if rc != 0:
                msg = redact((err or _out).strip().splitlines()[-1] if (err or _out).strip() else "cookie-jar import failed")
                raise CookieJarError(msg[:200])
            return str(bundle["site"]), str(bundle["profile"])
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass

    async def list_entries(self) -> list[dict[str, str]]:
        rc, out, err = await self._run([self._binary(), "list"])
        if rc != 0:
            msg = redact((err or out).strip().splitlines()[-1] if (err or out).strip() else "cookie-jar list failed")
            raise CookieJarError(msg[:200])
        entries: list[dict[str, str]] = []
        for line in out.splitlines():
            m = re.match(r"^(\d+)\s+(\S+)\s+(.+?)\s{2,}(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s*$", line.strip())
            if m:
                entries.append({"id": m.group(1), "site": m.group(2), "profile": m.group(3).strip(), "saved_at": m.group(4)})
        return entries

    async def resolve_entry(self, selector: str) -> dict[str, str]:
        entries = await self.list_entries()
        sel = selector.strip()
        if "/" in sel:
            site, profile = sel.split("/", 1)
            matches = [e for e in entries if e["site"] == site and e["profile"] == profile]
        elif sel.isdigit():
            matches = [e for e in entries if e["id"] == sel]
        else:
            matches = [e for e in entries if e["profile"] == sel or e["site"] == sel]
        if len(matches) != 1:
            choices = ", ".join(f"{e['site']}/{e['profile']}" for e in entries) or "none"
            raise CookieJarError(f"cookie selector '{selector}' matched {len(matches)} entries; use site/profile. Known: {choices}"[:240])
        return matches[0]

    async def resolve_selector(self, selector: str) -> tuple[str, str]:
        entry = await self.resolve_entry(selector)
        return entry["site"], entry["profile"]

    @staticmethod
    def _cookie_file_expired(path: Path) -> bool:
        """True when a Netscape cookie file has cookies and every one is expired.

        Session cookies (expiry 0) count as usable. Server-side revocation is not
        observable here; this only catches timestamp-expired cookie files.
        """
        now = int(time.time())
        saw_cookie = False
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            return False
        for line in lines:
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_"):]
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 7:
                continue
            saw_cookie = True
            try:
                expiry = int(float(parts[4]))
            except ValueError:
                continue
            if expiry == 0 or expiry > now:
                return False
        return saw_cookie

    async def cookie_path(self, profile: str | None, job_id: int | str, selector: str | None = None) -> tuple[str | None, bool]:
        """Return (cookie path, is_temporary).

        Cookie-jar profiles materialize a per-job file; static profiles keep the
        old behaviour. A configured cookie-jar profile fails closed: silently
        using stale static cookies would hide a broken jar.
        """
        if selector:
            site, jar_profile = await self.resolve_selector(selector)
        else:
            profile_selector = self.cfg.profile_cookie_jar(profile) if hasattr(self.cfg, "profile_cookie_jar") else None
            if not profile_selector:
                return self.cfg.profile_cookies(profile), False
            site, jar_profile = profile_selector
        runtime = self._runtime_dir()
        runtime.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(runtime, 0o700)
        except OSError:
            pass
        out = runtime / f"job-{job_id}-{_safe_part(profile or jar_profile)}.txt"
        rc, _stdout, err = await self._run([
            self._binary(), "materialize", "--site", site, "--profile", jar_profile, "--out", str(out),
        ])
        if rc != 0:
            msg = redact((err or _stdout).strip().splitlines()[-1] if (err or _stdout).strip() else "cookie-jar materialize failed")
            raise CookieJarError(msg[:200])
        if self._cookie_file_expired(out):
            self.cleanup(str(out), True)
            raise CookieJarError(f"cookie expired for {site}/{jar_profile}; re-import it or unpin it")
        return str(out), True

    def cleanup(self, path: str | None, temporary: bool) -> None:
        if not path or not temporary:
            return
        try:
            p = Path(path)
            if self._runtime_dir() in p.resolve().parents:
                p.unlink()
        except OSError:
            pass
