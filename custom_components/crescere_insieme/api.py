"""Read-only Kindertap parent web client."""

from asyncio import Lock
from datetime import datetime
import re
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession
from yarl import URL

API = "https://api.kindertap.com/v1"
DEFAULT_PORTAL = "https://crescereinsieme.kindertap.com"
PORTAL_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)?kindertap\.com")
CUSTOMER_CODE = re.compile(r'\bvar\s+customerCode\s*=\s*[\'"]([A-Za-z0-9]+)[\'"]')
WHITE_LABEL = re.compile(r"\bvar\s+whiteLabel\s*=\s*true\b")


class KindertapError(Exception):
    """The portal could not complete a diary request."""


class InvalidAuth(KindertapError):
    """The parent session or credentials were rejected."""


class MfaRequired(InvalidAuth):
    """The web portal requires an interactive verification step."""


def normalize_portal(value: str) -> str:
    """Accept an HTTPS Kindertap hostname with an optional trailing slash."""
    value = value.strip()
    portal = urlsplit(value if "://" in value else f"https://{value}")
    host = portal.hostname or ""
    if (
        portal.scheme != "https"
        or not PORTAL_HOST.fullmatch(host)
        or portal.netloc.lower() != host
        or portal.path not in ("", "/")
        or portal.query
        or portal.fragment
    ):
        raise ValueError("Enter a Kindertap portal hostname")
    return f"https://{'www.kindertap.com' if host == 'kindertap.com' else host}"


class KindertapClient:
    """Use a separate cookie jar for one family account."""

    def __init__(self, session: ClientSession, portal: str, username: str, password: str):
        self._session = session
        self._portal = portal
        self._username = username
        self._password = password
        self._tenant = None
        self._white_label = False
        self._generation = 0
        self._auth_lock = Lock()

    async def _authenticate(self, generation: int) -> None:
        async with self._auth_lock:
            if generation != self._generation:
                return
            try:
                if self._tenant is None:
                    async with self._session.get(
                        f"{self._portal}/en/login/", allow_redirects=False
                    ) as response:
                        if response.status != 200:
                            raise KindertapError("Kindertap portal did not return its login page")
                        page = await response.text()
                    code = CUSTOMER_CODE.search(page)
                    self._white_label = bool(WHITE_LABEL.search(page))
                    if self._white_label and not code:
                        raise KindertapError("Could not identify the Kindertap tenant")
                    self._tenant = code.group(1) if code else ""
                async with self._session.post(
                    f"{API}/auth/",
                    json={
                        "authSource": "webApp",
                        "whiteLabel": self._white_label,
                        "customerCode": self._tenant,
                        "username": self._username,
                        "password": self._password,
                    },
                    headers={"Origin": self._portal},
                    allow_redirects=False,
                ) as response:
                    if response.status in (401, 403):
                        raise InvalidAuth("Kindertap rejected the credentials")
                    result = await response.json(content_type=None)
                    if response.status != 200:
                        if isinstance(result, dict) and result.get("type") == "auth_badLogin":
                            raise InvalidAuth("Kindertap rejected the credentials")
                        raise KindertapError("Kindertap sign-in returned an unexpected status")
            except (ClientError, TimeoutError, ValueError):
                raise KindertapError("Could not contact the Kindertap sign-in service") from None
            if not isinstance(result, dict):
                raise KindertapError("Kindertap sign-in returned an unexpected response")
            if result.get("mfa") or result.get("twoFA"):
                raise MfaRequired("Kindertap requires interactive verification")
            if not result.get("userType") or result["userType"] == "employee":
                raise InvalidAuth("A Kindertap parent account is required")
            if not self._tenant:
                code = result.get("customerCode")
                if not code:
                    try:
                        async with self._session.get(
                            f"{API}/auth/ping",
                            params={"appStatus": "parentApp"},
                            headers={"Origin": "https://www.kindertap.com"},
                            allow_redirects=False,
                        ) as response:
                            if response.status != 200:
                                raise InvalidAuth("Kindertap did not accept the parent session")
                            status = await response.json(content_type=None)
                            code = status.get("customerCode") if isinstance(status, dict) else None
                    except (ClientError, TimeoutError, ValueError):
                        raise KindertapError("Could not read the Kindertap session") from None
                if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9]+", code):
                    raise KindertapError("Sign in using your nursery’s Kindertap hostname")
                self._tenant = code
            self._generation += 1

    async def _fetch(self, resource: str, params: dict[str, str]):
        if not self._generation:
            await self._authenticate(0)
        for attempt in range(2):
            generation = self._generation
            try:
                async with self._session.get(
                    f"{API}/cust/{self._tenant}/{resource}",
                    params=params,
                    headers={"Origin": "https://www.kindertap.com"},
                    allow_redirects=False,
                ) as response:
                    if response.status == 200:
                        return await response.json(content_type=None)
                    if response.status != 401:
                        if response.status in (400, 403):
                            result = await response.json(content_type=None)
                            if not isinstance(result, dict) or result.get("type") != "auth_badToken":
                                raise KindertapError("Kindertap rejected the diary request")
                        else:
                            raise KindertapError("Kindertap rejected the diary request")
            except (ClientError, TimeoutError, ValueError):
                raise KindertapError("Could not read the Kindertap response") from None
            if attempt == 0:
                await self._authenticate(generation)
        raise InvalidAuth("Kindertap did not accept the parent session")

    async def children(self) -> dict[str, str]:
        """Get only active children visible to this parent."""
        children = await self._fetch("kids/", {"sons": "yes", "active": "yes"})
        if not isinstance(children, list) or any(not isinstance(child, dict) for child in children):
            raise KindertapError("Kindertap returned an unexpected child list")
        visible = sorted(
            (child for child in children if child.get("id") and child.get("allowedForDiary")),
            key=lambda child: str(child["id"]),
        )
        return {
            str(child["id"]): (child.get("name") or "").strip() or f"Nursery child {index}"
            for index, child in enumerate(visible, start=1)
        }

    async def diary(self, child_id: str, day: str) -> dict | None:
        """Get one date for a child returned by the parent child list."""
        return parse_diary(await self._fetch(
            "diary", {"kid": child_id, "date": day, "device": "web-parent"}
        ))

    def photo_cookies(self, url: URL):
        """Use parent cookies only for Kindertap’s own media hosts."""
        if PORTAL_HOST.fullmatch(url.host or ""):
            return self._session.cookie_jar.filter_cookies(url)
        return None

    async def gallery(self, child_id: str, day: str) -> dict[str, dict]:
        """Get all viewable photos and their allowed originals for one day."""
        params = {"kid": child_id, "dateStart": day, "dateStop": day, "nextSeek": "", "limit": "50"}
        seen_cursors = {""}
        photos = {}
        while True:
            page = await self._fetch("mediasDocs", params)
            if not isinstance(page, dict) or not isinstance(page.get("medias"), list):
                raise KindertapError("Kindertap returned an unexpected gallery format")
            for item in page["medias"]:
                if not isinstance(item, dict):
                    raise KindertapError("Kindertap returned an unexpected gallery item")
                if item.get("video") or item.get("mediaType") not in (None, "photo"):
                    continue
                original = item.get("file")
                thumbnail = item.get("fileS") or item.get("fileL") or original
                if not isinstance(thumbnail, str) or not thumbnail:
                    continue
                preview = item.get("fileL") or original or thumbnail
                photo_id = str(item.get("id") or len(photos) + 1)
                photos.setdefault(photo_id, {
                    "thumbnail": thumbnail,
                    "preview": preview,
                    "original": (original or preview) if item.get("mediaDownload") else None,
                    "date": item.get("date"),
                })
            if page.get("end"):
                return photos
            cursor = page.get("nextSeek")
            if not isinstance(cursor, (int, str)) or str(cursor) in seen_cursors:
                raise KindertapError("Kindertap did not finish paging through the gallery")
            if len(seen_cursors) >= 100:
                raise KindertapError("The Kindertap gallery returned too many pages")
            params["nextSeek"] = str(cursor)
            seen_cursors.add(str(cursor))


def _fields(**values) -> dict:
    """Omit empty optional diary fields."""
    return {key: value for key, value in values.items() if value is not None and value != ""}


def _clock(value) -> str | None:
    match = re.search(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b", value) if isinstance(value, str) else None
    return match.group().zfill(5) if match else None


def _minutes(start: str, end: str) -> int:
    delta = datetime.strptime(end, "%H:%M") - datetime.strptime(start, "%H:%M")
    return int(delta.total_seconds() // 60) % (24 * 60)


def parse_diary(payload) -> dict | None:
    """Map the fields rendered by the parent web diary."""
    if not isinstance(payload, dict) or any(
        not isinstance(payload.get(key), list)
        or any(not isinstance(item, dict) for item in payload[key])
        for key in ("posts", "attendances")
    ):
        raise KindertapError("Kindertap returned an unexpected diary format")

    entries = {}
    attendance = [
        _fields(arrival=_clock(event.get("inDatePrint")), departure=_clock(event.get("outDatePrint")))
        for event in payload["attendances"]
    ]
    if attendance:
        entries["attendance"] = attendance
        entries.update(_fields(
            arrival=attendance[0].get("arrival"), departure=attendance[-1].get("departure")
        ))

    for post in payload["posts"]:
        hiding = post.get("tempHide") or {}
        subtype = post.get("subtype")
        if hiding.get("hidden") or hiding.get("atTime") or hiding.get("noAttendance") or subtype == "medias":
            continue
        child = post.get("kid") or {}
        start = _clock(post.get("datePrint"))
        end = _clock(child.get("dateStopPrint") if subtype == "nap" else post.get("dateStopPrint"))
        event = _fields(start=start, end=end, note=post.get("text"), child_note=child.get("text"))
        if subtype in ("lunch", "dinner", "snackMorning", "snackAfternoon"):
            event["items"] = [
                _fields(food=item.get("name"), amount=(((item.get("kid") or {}).get("qty")) or {}).get("text"))
                for item in (post.get("subposts") or [])
                if not any((item.get("tempHide") or {}).get(key) for key in ("hidden", "atTime", "noAttendance"))
            ]
            if subtype.startswith("snack"):
                event["period"] = "morning" if subtype == "snackMorning" else "afternoon"
                subtype = "snacks"
        elif subtype == "activity":
            event.update(_fields(name=post.get("nameLong") or post.get("name")))
            subtype = "activities"
        elif subtype == "nap":
            if start and end:
                entries["nap_minutes"] = entries.get("nap_minutes", 0) + _minutes(start, end)
            subtype = "naps"
        elif subtype in ("pee", "poo"):
            event.update(_fields(type=subtype, amount=(child.get("qty") or {}).get("text")))
            if subtype == "poo":
                entries["bowel_movements"] = entries.get("bowel_movements", 0) + 1
            subtype = "diaper_changes"
        elif subtype in ("notice", "generic"):
            subtype = "communications"
        else:
            event.update(_fields(type=subtype, name=post.get("name")))
            subtype = "other"
        entries.setdefault(subtype, []).append(event)
    return entries or None
