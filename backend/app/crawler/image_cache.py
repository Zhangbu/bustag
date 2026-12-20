"""Cover / sample image download and local cache."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("crawler.image_cache")

_SAFE_FANHAO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_IMAGE_MAGIC = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"RIFF", "image/webp"),
)


def detect_image_media_type(data: bytes, fallback: str = "image/jpeg") -> str:
    """Detect common image content types from magic bytes."""
    for magic, media_type in _IMAGE_MAGIC:
        if data.startswith(magic):
            if magic == b"RIFF" and data[8:12] != b"WEBP":
                continue
            return media_type
    return fallback


class CoverCache:
    """Download cover/sample images into ``data/cache/{covers,samples}``."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        *,
        sample_cache_dir: Path | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 20.0,
        user_agent: str | None = None,
    ) -> None:
        self._cache_dir = cache_dir
        self._sample_cache_dir = sample_cache_dir
        self._transport = transport
        self._timeout = timeout
        self._user_agent = user_agent

    @property
    def cache_dir(self) -> Path:
        if self._cache_dir is not None:
            return self._cache_dir
        return get_settings().data_dir / "cache" / "covers"

    @property
    def sample_cache_dir(self) -> Path:
        if self._sample_cache_dir is not None:
            return self._sample_cache_dir
        if self._cache_dir is not None:
            return self._cache_dir.parent / "samples"
        return get_settings().data_dir / "cache" / "samples"

    def is_safe_fanhao(self, fanhao: str) -> bool:
        return bool(_SAFE_FANHAO_RE.fullmatch(fanhao or ""))

    def path_for(self, fanhao: str) -> Path | None:
        if not self.is_safe_fanhao(fanhao):
            return None
        return self.cache_dir / f"{fanhao}.jpg"

    def get_cached(self, fanhao: str) -> Path | None:
        path = self.path_for(fanhao)
        return path if path is not None and path.is_file() else None

    def sample_path_for(self, fanhao: str, index: int) -> Path | None:
        if not isinstance(index, int) or index < 0:
            return None
        if not self.is_safe_fanhao(fanhao):
            return None
        return self.sample_cache_dir / f"{fanhao}_{index}.jpg"

    def get_cached_sample(self, fanhao: str, index: int) -> Path | None:
        path = self.sample_path_for(fanhao, index)
        return path if path is not None and path.is_file() else None

    async def _download(
        self,
        target: Path,
        source_url: str,
        *,
        label: str,
        proxy: str | None = None,
        referer: str | None = None,
        cookie: str | None = None,
        user_agent: str | None = None,
    ) -> Path:
        if not source_url.startswith(("http://", "https://")):
            raise ValueError(f"{label} URL must be an absolute http(s) URL")

        target.parent.mkdir(parents=True, exist_ok=True)
        resolved_referer = (referer or "").strip()
        if not resolved_referer:
            parsed = urlparse(source_url)
            if parsed.scheme and parsed.netloc:
                resolved_referer = f"{parsed.scheme}://{parsed.netloc}/"

        headers: dict[str, str] = {
            "User-Agent": (user_agent or self._user_agent or "Mozilla/5.0").strip(),
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        }
        if resolved_referer:
            headers["Referer"] = resolved_referer
        if cookie and cookie.strip():
            headers["Cookie"] = cookie.strip()

        kwargs: dict[str, object] = {
            "timeout": self._timeout,
            "follow_redirects": True,
            "headers": headers,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        if proxy:
            kwargs["proxy"] = proxy

        async with httpx.AsyncClient(**kwargs) as client:  # type: ignore[arg-type]
            response = await client.get(source_url)
            response.raise_for_status()
            content = response.content

        if not content:
            raise ValueError(f"Empty {label.lower()} response")
        media_type = response.headers.get("content-type", "")
        if media_type and not media_type.lower().startswith("image/"):
            # Some CDNs return application/octet-stream but valid image bytes.
            if detect_image_media_type(content, fallback="") == "":
                raise ValueError(f"Unexpected {label.lower()} content type: {media_type}")

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{target.stem}.",
            suffix=".part",
            dir=str(target.parent),
        )
        try:
            with open(descriptor, "wb") as handle:
                handle.write(content)
            Path(temporary_name).replace(target)
        except Exception:
            Path(temporary_name).unlink(missing_ok=True)
            raise
        logger.info("Cached %s %s (%s bytes)", label.lower(), target.name, len(content))
        return target

    async def ensure(
        self,
        fanhao: str,
        source_url: str,
        *,
        proxy: str | None = None,
        referer: str | None = None,
        cookie: str | None = None,
        user_agent: str | None = None,
    ) -> Path:
        """Return a cached cover, downloading and persisting it on a miss."""
        target = self.path_for(fanhao)
        if target is None:
            raise ValueError("Unsafe fanhao for cover cache")
        if target.is_file():
            return target
        return await self._download(
            target,
            source_url,
            label="Cover",
            proxy=proxy,
            referer=referer,
            cookie=cookie,
            user_agent=user_agent,
        )

    async def ensure_sample(
        self,
        fanhao: str,
        index: int,
        source_url: str,
        *,
        proxy: str | None = None,
        referer: str | None = None,
        cookie: str | None = None,
        user_agent: str | None = None,
    ) -> Path:
        """Return a cached sample image, downloading it on a miss."""
        target = self.sample_path_for(fanhao, index)
        if target is None:
            raise ValueError("Unsafe fanhao or index for sample cache")
        if target.is_file():
            return target
        return await self._download(
            target,
            source_url,
            label="Sample",
            proxy=proxy,
            referer=referer,
            cookie=cookie,
            user_agent=user_agent,
        )


def detect_cached_media_type(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            return detect_image_media_type(handle.read(16))
    except OSError:
        return "image/jpeg"


__all__ = ["CoverCache", "detect_cached_media_type", "detect_image_media_type"]
