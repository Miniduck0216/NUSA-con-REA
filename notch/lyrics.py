"""Letras sincronizadas desde LRCLIB (lrclib.net), una base de letras abierta y comunitaria.

Privacidad: al sonar una canción se envían artista, título, álbum y duración a lrclib.net.
Se puede apagar en Ajustes → Música y letras. Las letras se guardan solo en memoria.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from .data import parse_lrc

API = "https://lrclib.net/api"
USER_AGENT = "mi-notch/1.0 (notch personal para Windows)"

_NOISE = re.compile(
    r"\s*[\(\[][^)\]]*(official|video|lyric|letra|audio|visualizer|hd|4k|mv|remaster)[^)\]]*[\)\]]",
    re.I,
)


def clean_track(artist: str, title: str) -> tuple[str, str]:
    """Limpia títulos de vídeo: 'Artista - Canción (Official Video)' → ('Artista', 'Canción').

    Si el artista viene vacío o es un canal tipo 'Artista - Topic'/'VEVO', usa lo que hay antes del guion.
    """
    title = _NOISE.sub("", title).strip()
    artist = re.sub(r"\s*(-\s*Topic|VEVO)$", "", artist or "", flags=re.I).strip()
    if " - " in title and (not artist or artist.lower() in title.lower().split(" - ")[0].lower()):
        left, right = title.split(" - ", 1)
        artist, title = left.strip(), right.strip()
    title = re.sub(r"\s*[\(\[]?\s*(ft\.|feat\.).*$", "", title, flags=re.I).strip()
    return artist, title


def build_get_url(artist: str, title: str, album: str, duration: float) -> str:
    params = {"artist_name": artist, "track_name": title}
    if album:
        params["album_name"] = album
    if duration > 0:
        params["duration"] = str(round(duration))
    return f"{API}/get?{urllib.parse.urlencode(params)}"


def build_search_url(artist: str, title: str) -> str:
    return f"{API}/search?{urllib.parse.urlencode({'track_name': title, 'artist_name': artist})}"


def pick_synced(payload) -> list[tuple[float, str]] | None:
    """Líneas con tiempo desde la respuesta de /get (dict) o /search (lista). None si no hay sincronizada."""
    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if isinstance(item, dict) and item.get("syncedLyrics"):
            lines = [(t, s) for t, s in parse_lrc(item["syncedLyrics"])]
            if lines:
                return lines
    return None


def _fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read().decode("utf-8"))


class LyricsService:
    """Pide letras en segundo plano, una vez por canción. Estado por clave: 'loading' | 'none' | líneas."""

    def __init__(self, fetch=_fetch_json) -> None:
        self._fetch = fetch
        self._cache: dict[tuple, object] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple):
        with self._lock:
            return self._cache.get(key)

    def request(self, key: tuple, artist: str, title: str, album: str, duration: float, sync: bool = False) -> None:
        with self._lock:
            if key in self._cache:
                return
            self._cache[key] = "loading"
        job = lambda: self._load(key, artist, title, album, duration)  # noqa: E731
        if sync:
            job()
        else:
            threading.Thread(target=job, name="lyrics", daemon=True).start()

    def _load(self, key, artist, title, album, duration) -> None:
        a, t = clean_track(artist, title)
        result: object = "none"
        if t:
            for url in (build_get_url(a, t, album, duration), build_search_url(a, t)):
                try:
                    lines = pick_synced(self._fetch(url))
                except (urllib.error.URLError, OSError, ValueError):
                    lines = None
                if lines:
                    result = lines
                    break
        with self._lock:
            self._cache[key] = result
