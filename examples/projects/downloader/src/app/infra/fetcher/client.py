from dataclasses import dataclass

from app.core.errors import Unavailable


class FetchError(Unavailable):
    """Dış sistem hatası: video çekilemedi (core.errors ailesinden)."""


@dataclass(frozen=True)
class VideoInfo:
    title: str
    seconds: int


class FetcherClient:
    """İş kuralı yok: yalnız yt-dlp'ye açılan kapı. Testte videos ile beslenir."""

    def __init__(self, videos: dict[str, VideoInfo] | None = None, broken: set[str] | None = None) -> None:
        self.videos = videos or {}
        self.broken = broken or set()

    async def probe(self, url: str) -> VideoInfo:
        if url not in self.videos:
            raise FetchError("yt-dlp", url)
        return self.videos[url]

    async def download(self, url: str, fmt: str) -> bytes:
        if url in self.broken or url not in self.videos:
            raise FetchError("yt-dlp", url)
        return f"{url}:{fmt}".encode()
