"""Serve Kindertap gallery photos through authenticated Home Assistant."""

from asyncio import Lock, Semaphore, current_task, gather
from contextlib import asynccontextmanager
from datetime import date
from ipaddress import ip_address
import re
from tempfile import SpooledTemporaryFile
from time import monotonic
from zipfile import ZipFile

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, TCPConnector, web
from aiohttp.resolver import ThreadedResolver
from yarl import URL

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components.http import KEY_HASS_USER, HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry

from .api import InvalidAuth, KindertapError
from .const import DOMAIN, child_unique_id

PHOTO_PATH = "/api/crescere_insieme/photos"
PUBLIC_HOSTNAME = re.compile(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]*", re.I)
PARENT_URL = URL("https://www.kindertap.com/parent/")
MAX_PHOTO_BYTES = 30 * 1024 * 1024
MAX_ARCHIVE_BYTES = 250 * 1024 * 1024
CHUNK_BYTES = 128 * 1024
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class PublicPhotoResolver(ThreadedResolver):
    """Only connect to public addresses for gallery links and redirects."""

    async def resolve(self, host, port=0, family=0):
        addresses = await super().resolve(host, port, family)
        ips = [ip_address(address["host"]) for address in addresses]
        if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
            raise OSError("The photo host was not public")
        return addresses


class ArchiveTooLarge(Exception):
    """The photos exceeded a download size limit."""


def _photo_url(value: str, base: URL = PARENT_URL) -> URL:
    url = base.join(URL(value, encoded=True))
    if (
        url.scheme != "https"
        or not PUBLIC_HOSTNAME.fullmatch(url.raw_host or "")
        or url.port != 443
        or url.user is not None
        or url.password is not None
    ):
        raise ValueError("Invalid Kindertap photo link")
    return url


def _image_format(content: bytearray) -> tuple[str, str]:
    """Recognize image containers, including originals served as generic binary data."""
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp", "image/webp"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "image/gif"
    if content.startswith((b"II*\0", b"MM\0*")):
        return "tif", "image/tiff"
    if content.startswith(b"BM"):
        return "bmp", "image/bmp"
    if content[4:8] == b"ftyp":
        if content[8:12] in (b"avif", b"avis"):
            return "avif", "image/avif"
        if content[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"):
            return "heic", "image/heic"
    raise KindertapError("Kindertap returned an unsupported image format")


@asynccontextmanager
async def _photo_session():
    resolver = PublicPhotoResolver()
    try:
        async with ClientSession(
            connector=TCPConnector(resolver=resolver),
            cookie_jar=DummyCookieJar(),
            timeout=ClientTimeout(total=25),
        ) as session:
            yield session
    finally:
        await resolver.close()


async def _fetch_photo(session, client, link, limit, *, download=False):
    """Follow the portal's original-photo flow without exposing its signed links."""
    try:
        url = _photo_url(link)
        if download and not url.raw_query_string:
            url = url.with_query("download=yes")
        for _ in range(5):
            async with session.get(
                url, allow_redirects=False, cookies=client.photo_cookies(url)
            ) as response:
                if response.status in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                    url = _photo_url(response.headers["Location"], url)
                    continue
                if response.status != 200:
                    raise KindertapError(f"The photo server returned HTTP {response.status}")
                if response.content_length is not None and response.content_length > limit:
                    raise ArchiveTooLarge
                content = bytearray()
                async for chunk in response.content.iter_chunked(CHUNK_BYTES):
                    if len(content) + len(chunk) > limit:
                        raise ArchiveTooLarge
                    content.extend(chunk)
                extension, content_type = _image_format(content)
                return extension, content_type, content
        raise KindertapError("The photo server redirected too many times")
    except TimeoutError:
        raise KindertapError("The photo server timed out") from None
    except (ClientError, ValueError):
        raise KindertapError("Home Assistant could not connect to the photo server") from None


class DiaryPhotosView(HomeAssistantView):
    """Serve the gallery, an individual photo, or a ZIP for a permitted child."""

    url = PHOTO_PATH
    name = "api:crescere_insieme:photos"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass
        self._download = Lock()
        self._gallery_lock = Lock()
        self._image_slots = Semaphore(4)
        self._galleries = {}
        self._requests = set()
        self.active = True

    async def async_stop(self):
        """Close in-flight requests and discard cached account data on unload."""
        self.active = False
        requests = tuple(self._requests)
        for task in requests:
            task.cancel()
        if requests:
            await gather(*requests, return_exceptions=True)
        self._galleries.clear()


    def _client(self, request, child_id):
        registry = entity_registry.async_get(self.hass)
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, child_unique_id(child_id, "diary"))
        entry = registry.async_get(entity_id) if entity_id else None
        if entry is None or not request[KEY_HASS_USER].permissions.check_entity(entity_id, POLICY_READ):
            raise web.HTTPNotFound(text="Diary unavailable")
        config = self.hass.config_entries.async_get_entry(entry.config_entry_id)
        coordinator = getattr(config, "runtime_data", None)
        if (
            config is None
            or config.state is not ConfigEntryState.LOADED
            or coordinator is None
            or coordinator.client is None
            or child_id not in (coordinator.data or {})
        ):
            raise web.HTTPNotFound(text="Diary unavailable")
        return coordinator.client

    async def _gallery(self, client, child_id, day, *, refresh=False):
        # Keep signed URLs briefly in memory and isolate them across account reloads.
        key = (client, child_id, day)
        async with self._gallery_lock:
            cached = self._galleries.get(key)
            if not refresh and cached and monotonic() - cached[0] < 60:
                return cached[1]
            photos = await client.gallery(child_id, day)
            self._galleries[key] = (monotonic(), photos)
            if len(self._galleries) > 12:
                del self._galleries[next(iter(self._galleries))]
            return photos

    async def get(self, request: web.Request) -> web.StreamResponse:
        if not self.active:
            raise web.HTTPNotFound(text="Diary unavailable")
        task = current_task()
        self._requests.add(task)
        try:
            return await self._get(request)
        finally:
            self._requests.discard(task)

    async def _get(self, request: web.Request) -> web.StreamResponse:
        child_id = request.query.get("child_id", "")
        day = request.query.get("date", "")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise web.HTTPBadRequest(text="Use a date in YYYY-MM-DD format") from None

        client = self._client(request, child_id)
        mode = request.query.get("mode", "zip")
        try:
            photos = await self._gallery(client, child_id, day, refresh=mode == "zip")
            if mode == "gallery":
                return web.json_response([
                    {"id": photo_id, "date": photo["date"], "download": bool(photo["original"])}
                    for photo_id, photo in photos.items()
                ], headers=NO_STORE)
            if mode == "zip":
                return await self._zip(request, client, day, photos)
            if mode not in ("thumbnail", "preview", "original"):
                raise web.HTTPBadRequest(text="Unknown gallery action")
            photo = photos.get(request.query.get("photo_id"))
            if not photo or not photo[mode]:
                raise web.HTTPNotFound(text="This photo is unavailable")
            return await self._single(client, photo[mode], day, mode)
        except InvalidAuth:
            raise web.HTTPBadGateway(text="Reconnect Kindertap before opening photos") from None
        except KindertapError as err:
            raise web.HTTPBadGateway(text=str(err)) from None
        except ArchiveTooLarge:
            raise web.HTTPRequestEntityTooLarge(
                max_size=MAX_PHOTO_BYTES, actual_size=MAX_PHOTO_BYTES + 1
            ) from None

    async def _single(self, client, link, day, mode):
        download = mode == "original"
        async with self._image_slots, _photo_session() as session:
            extension, content_type, photo = await _fetch_photo(
                session, client, link, MAX_PHOTO_BYTES, download=download
            )
        headers = dict(NO_STORE)
        if download:
            headers["Content-Disposition"] = f'attachment; filename="kindertap-photo-{day}.{extension}"'
        return web.Response(body=bytes(photo), content_type=content_type, headers=headers)

    async def _zip(self, request, client, day, photos):
        originals = [photo["original"] for photo in photos.values() if photo["original"]]
        if not originals:
            raise web.HTTPNotFound(text="No downloadable photos for this date")
        if self._download.locked():
            raise web.HTTPTooManyRequests(text="A diary photo download is already running")
        async with self._download:
            with SpooledTemporaryFile(max_size=4 * 1024 * 1024) as archive:
                failures = await self._build_zip(archive, client, originals)
                await self.hass.async_add_executor_job(archive.seek, 0)
                response = web.StreamResponse(headers={
                    **NO_STORE,
                    "Content-Type": "application/zip",
                    "Content-Disposition": f'attachment; filename="kindertap-photos-{day}.zip"',
                    "X-Kindertap-Skipped-Photos": str(failures),
                })
                await response.prepare(request)
                while chunk := await self.hass.async_add_executor_job(archive.read, CHUNK_BYTES):
                    await response.write(chunk)
                await response.write_eof()
                return response

    async def _build_zip(self, archive, client, links):
        total_bytes = 0
        failures = []
        async with _photo_session() as session:
            with ZipFile(archive, mode="w") as bundle:
                for index, link in enumerate(links, start=1):
                    try:
                        extension, _, photo = await _fetch_photo(
                            session, client, link, min(MAX_PHOTO_BYTES, MAX_ARCHIVE_BYTES - total_bytes),
                            download=True,
                        )
                    except ArchiveTooLarge:
                        failures.append(f"Photo {index}: photo or archive size limit reached")
                        continue
                    except KindertapError as err:
                        failures.append(f"Photo {index}: {err}")
                        continue
                    await self.hass.async_add_executor_job(
                        bundle.writestr, f"photo-{index:03d}.{extension}", photo
                    )
                    total_bytes += len(photo)
                if len(failures) == len(links):
                    raise KindertapError(f"No originals could be downloaded. {failures[0]}.")
                if failures:
                    await self.hass.async_add_executor_job(
                        bundle.writestr, "photos-not-downloaded.txt", "\n".join(failures) + "\n"
                    )
        return len(failures)
