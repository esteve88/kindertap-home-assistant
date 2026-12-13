"""Download a day’s permitted original photos through authenticated Home Assistant."""

from asyncio import Lock
from datetime import date
from ipaddress import ip_address
import re
from tempfile import SpooledTemporaryFile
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
MAX_PHOTO_BYTES = 30 * 1024 * 1024
MAX_ARCHIVE_BYTES = 250 * 1024 * 1024
CHUNK_BYTES = 128 * 1024
IMAGE_EXTENSIONS = {
    "image/avif": "avif",
    "image/bmp": "bmp",
    "image/gif": "gif",
    "image/heic": "heic",
    "image/heif": "heif",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/tiff": "tif",
    "image/webp": "webp",
}


class PublicPhotoResolver(ThreadedResolver):
    """Only connect to public addresses for signed gallery links."""

    async def resolve(self, host, port=0, family=0):
        addresses = await super().resolve(host, port, family)
        ips = [ip_address(address["host"]) for address in addresses]
        if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
            raise OSError("The photo host was not public")
        return addresses


def _photo_url(value: str) -> URL:
    url = URL(value, encoded=True)
    if (
        url.scheme != "https"
        or not PUBLIC_HOSTNAME.fullmatch(url.raw_host or "")
        or url.port != 443
        or url.user is not None
        or url.password is not None
    ):
        raise ValueError("Invalid Kindertap photo link")
    return url


def _image_extension(content_type: str, content: bytearray) -> str:
    if extension := IMAGE_EXTENSIONS.get(content_type):
        return extension
    if content_type in ("application/octet-stream", "binary/octet-stream"):
        if content.startswith(b"\xff\xd8\xff"):
            return "jpg"
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            return "png"
        if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            return "webp"
    raise KindertapError("Kindertap returned a file that was not a supported photo")


async def _original_photo(session, client, link, remaining_bytes):
    limit = min(MAX_PHOTO_BYTES, remaining_bytes)
    try:
        url = _photo_url(link)
        async with session.get(
            url, allow_redirects=False, cookies=client.photo_cookies(url)
        ) as response:
            if response.status != 200:
                raise KindertapError("An original photo could not be retrieved")
            if response.content_length is not None and response.content_length > limit:
                raise ArchiveTooLarge
            content = bytearray()
            async for chunk in response.content.iter_chunked(CHUNK_BYTES):
                if len(content) + len(chunk) > limit:
                    raise ArchiveTooLarge
                content.extend(chunk)
            if not content:
                raise KindertapError("Kindertap returned an empty photo")
            return _image_extension(response.content_type, content), content
    except (ClientError, TimeoutError, ValueError):
        raise KindertapError("An original photo could not be retrieved") from None


class ArchiveTooLarge(Exception):
    """The day’s downloads exceed the archive limit."""


class DiaryPhotosView(HomeAssistantView):
    """Return one private ZIP to an authorized Home Assistant user."""

    url = PHOTO_PATH
    name = "api:crescere_insieme:photos"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass
        self._download = Lock()

    async def get(self, request: web.Request) -> web.StreamResponse:
        child_id = request.query.get("child_id", "")
        day = request.query.get("date", "")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise web.HTTPBadRequest(text="Use a date in YYYY-MM-DD format") from None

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
        if self._download.locked():
            raise web.HTTPTooManyRequests(text="A diary photo download is already running")

        async with self._download:
            try:
                urls = await coordinator.client.photo_urls(child_id, day)
                if not urls:
                    raise web.HTTPNotFound(text="No downloadable photos for this date")
                with SpooledTemporaryFile(max_size=4 * 1024 * 1024) as archive:
                    await self._build_zip(archive, coordinator.client, urls)
                    await self.hass.async_add_executor_job(archive.seek, 0)
                    response = web.StreamResponse(headers={
                        "Content-Type": "application/zip",
                        "Content-Disposition": f'attachment; filename="kindertap-photos-{day}.zip"',
                        "Cache-Control": "no-store",
                    })
                    await response.prepare(request)
                    while chunk := await self.hass.async_add_executor_job(archive.read, CHUNK_BYTES):
                        await response.write(chunk)
                    await response.write_eof()
                    return response
            except InvalidAuth:
                raise web.HTTPBadGateway(text="Reconnect Kindertap before downloading photos") from None
            except KindertapError:
                raise web.HTTPBadGateway(text="Kindertap could not provide all the photos for this date") from None
            except ArchiveTooLarge:
                raise web.HTTPRequestEntityTooLarge(
                    max_size=MAX_ARCHIVE_BYTES, actual_size=MAX_ARCHIVE_BYTES + 1
                ) from None

    async def _build_zip(self, archive, client, urls):
        total_bytes = 0
        resolver = PublicPhotoResolver()
        try:
            async with ClientSession(
                connector=TCPConnector(resolver=resolver),
                cookie_jar=DummyCookieJar(),
                timeout=ClientTimeout(total=45),
            ) as session:
                with ZipFile(archive, mode="w") as bundle:
                    for index, link in enumerate(urls, start=1):
                        extension, photo = await _original_photo(
                            session, client, link, MAX_ARCHIVE_BYTES - total_bytes
                        )
                        await self.hass.async_add_executor_job(
                            bundle.writestr, f"photo-{index:03d}.{extension}", photo
                        )
                        total_bytes += len(photo)
        finally:
            await resolver.close()
