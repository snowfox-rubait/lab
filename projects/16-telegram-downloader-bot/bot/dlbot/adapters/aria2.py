"""aria2 adapters over JSON-RPC: direct downloads and torrents (separate RPC endpoints).

The torrent RPC lives inside gluetun's network namespace, so if the VPN drops there is
no route out at all (kill switch by construction, not by proxy setting).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx

from ..config import parse_rate
from ..cookiejar import CookieJar, CookieJarError
from ..redact import redact
from .base import Adapter, AdapterError, NeedsConfirm, Progress, Report


class Aria2Error(Exception):
    pass


class Aria2RPC:
    def __init__(self, url: str, secret: str, timeout: float = 15.0):
        self.url, self.secret = url, secret
        self._c = httpx.AsyncClient(timeout=timeout, trust_env=False)  # local RPC: never via a proxy

    async def call(self, method: str, *params: Any) -> Any:
        payload = {"jsonrpc": "2.0", "id": "dlbot", "method": f"aria2.{method}",
                   "params": [f"token:{self.secret}", *params]}
        try:
            r = await self._c.post(self.url, json=payload)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise Aria2Error(f"RPC unreachable: {type(e).__name__}") from None
        if "error" in data:
            raise Aria2Error(str(data["error"].get("message", "rpc error")))
        return data["result"]

    async def close(self) -> None:
        await self._c.aclose()


# per-download options the bot is allowed to set. Nothing else ever reaches aria2.
ALLOWED_OPTS = {
    "dir", "continue", "auto-file-renaming", "allow-overwrite", "max-tries", "retry-wait", "timeout",
    "connect-timeout", "split", "max-connection-per-server", "check-certificate", "load-cookies",
    "user-agent", "all-proxy", "pause-metadata", "follow-torrent", "seed-ratio", "seed-time",
    "bt-stop-timeout", "max-download-limit", "file-allocation",
}
_KEYS = ["gid", "status", "totalLength", "completedLength", "downloadSpeed", "errorMessage",
         "followedBy", "files", "bittorrent", "seeder"]


class Aria2Adapter(Adapter):
    def __init__(self, cfg: Any, rpc: Aria2RPC, *, torrent: bool = False):
        self.cfg, self.rpc, self.torrent = cfg, rpc, torrent
        self.name = "torrent" if torrent else "aria2"

    # ---- options ---------------------------------------------------------------------
    def options(self, job: Any, jobdir: Path, cookies: str | None = None) -> dict[str, str]:
        o: dict[str, str] = {
            "dir": str(jobdir), "continue": "true", "auto-file-renaming": "true",
            "allow-overwrite": "false", "max-tries": "5", "retry-wait": "10",
            "timeout": "60", "connect-timeout": "30", "check-certificate": "true",
            "file-allocation": "none",
        }
        if self.torrent:
            o.update({
                "pause-metadata": "true", "follow-torrent": "true",
                "seed-ratio": str(self.cfg.g("aria2.seed_ratio", 1.0)),
                "seed-time": str(self.cfg.g("aria2.seed_time_minutes", 30)),
                "bt-stop-timeout": str(int(self.cfg.g("limits.no_progress_minutes", 20)) * 60),
            })
        else:
            o.update({"split": "4", "max-connection-per-server": "4"})
            proxy = self.cfg.g("downloads.proxy", "")
            if proxy:
                o["all-proxy"] = proxy
            ck = cookies if cookies is not None else self.cfg.profile_cookies(job.profile)
            if ck:
                o["load-cookies"] = ck
        ua = self.cfg.g("downloads.user_agent", "")
        if ua:
            o["user-agent"] = ua
        bad = set(o) - ALLOWED_OPTS
        assert not bad, f"non-whitelisted aria2 options: {bad}"
        return o

    # ---- rpc helpers -----------------------------------------------------------------------
    async def status(self, gid: str) -> dict | None:
        try:
            return await self.rpc.call("tellStatus", gid, _KEYS)
        except Aria2Error as e:
            if "not found" in str(e).lower() or "gid" in str(e).lower():
                return None
            raise

    async def apply_limits(self, speed_bytes: int) -> None:
        up = parse_rate(self.cfg.g("aria2.upload_limit", ""))
        await self.rpc.call("changeGlobalOption", {
            "max-overall-download-limit": str(speed_bytes),
            "max-overall-upload-limit": str(up) if self.torrent else "0",
        })

    async def known_gids(self) -> list[str]:
        act = await self.rpc.call("tellActive", ["gid"])
        wait = await self.rpc.call("tellWaiting", 0, 200, ["gid"])
        return [d["gid"] for d in [*act, *wait]]

    async def remove(self, gid: str) -> None:
        for m in ("forceRemove", "removeDownloadResult"):
            try:
                await self.rpc.call(m, gid)
            except Aria2Error:
                pass

    # ---- Adapter API -------------------------------------------------------------------------
    async def run(self, job: Any, url: str, jobdir: Path, report: Report) -> None:
        jar = CookieJar(self.cfg)
        cookies: str | None = None
        temporary = False
        try:
            gid = job.ext_id
            st = await self.status(gid) if gid else None
            if st is None:  # fresh start, or aria2 lost it (e.g. its session file was reset)
                if not self.torrent:
                    try:
                        cookies, temporary = await jar.cookie_path(job.profile, job.id, selector=(job.options or {}).get("cookie_selector"))
                    except CookieJarError as e:
                        raise AdapterError(f"cookie-jar: {e}") from None
                try:
                    gid = await self.rpc.call("addUri", [url], self.options(job, jobdir, cookies=cookies))
                except Aria2Error as e:
                    raise AdapterError(redact(str(e)), retryable=True) from None
                report(Progress(ext_id=gid))
            elif st["status"] == "paused" and not self.torrent:
                await self.rpc.call("unpause", gid)

            confirmed = bool((job.options or {}).get("confirmed"))
            thr = int(float(self.cfg.g("limits.torrent_confirm_gb", 5.0)) * 1024**3)
            while True:
                st = await self.status(gid)
                if st is None:
                    raise AdapterError("aria2 lost the download", retryable=True)
                follow = st.get("followedBy")
                if follow:  # magnet metadata finished -> the real torrent has a new gid
                    gid = follow[0]
                    report(Progress(ext_id=gid))
                    await asyncio.sleep(0.5)
                    continue
                total, done = int(st.get("totalLength") or 0), int(st.get("completedLength") or 0)
                speed = int(st.get("downloadSpeed") or 0)
                title = None
                bt = (st.get("bittorrent") or {}).get("info") or {}
                if bt.get("name"):
                    title = bt["name"]
                elif st.get("files"):
                    title = Path(st["files"][0].get("path") or "").name or None
                eta = int((total - done) / speed) if speed and total else None
                report(Progress(done=done, total=total or None, speed=float(speed), eta=eta, title=title, ext_id=gid))

                s = st["status"]
                if s == "paused":
                    if self.torrent and total:  # paused by pause-metadata: size is known now
                        if total > thr and not confirmed:
                            raise NeedsConfirm(total, title, "torrent")
                        await self.rpc.call("unpause", gid)
                    elif self.torrent:
                        await self.rpc.call("unpause", gid)
                elif s == "complete":
                    return
                elif s == "error":
                    raise AdapterError(redact(st.get("errorMessage") or "aria2 error")[:300],
                                       retryable="timeout" in (st.get("errorMessage") or "").lower())
                elif s == "removed":
                    raise AdapterError("download was removed from aria2")
                elif self.torrent and total and done >= total and st.get("seeder") == "true":
                    return  # finished downloading; aria2 keeps seeding within its seed limits
                await asyncio.sleep(1.5)
        finally:
            jar.cleanup(cookies, temporary)

    async def stop(self, job: Any, *, remove: bool) -> None:
        if not job.ext_id:
            return
        try:
            if remove:
                await self.remove(job.ext_id)
            else:
                await self.rpc.call("forcePause", job.ext_id)
        except Aria2Error:
            pass

    async def health(self) -> tuple[bool, str]:
        try:
            v = await self.rpc.call("getVersion")
            return True, f"aria2 {v.get('version', '?')}"
        except Aria2Error as e:
            return False, str(e)

    async def version(self) -> str:
        ok, msg = await self.health()
        return msg if ok else "unreachable"
