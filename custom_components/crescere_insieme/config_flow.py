"""Configure the Kindertap parent connection from Home Assistant."""

from aiohttp import ClientTimeout, CookieJar
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from homeassistant.util import dt as dt_util

from .api import DEFAULT_PORTAL, InvalidAuth, KindertapClient, KindertapError, MfaRequired, normalize_portal
from .const import DOMAIN


def create_client(hass, config, *, auto_cleanup=True):
    """Create an isolated session for the configured parent account."""
    session = async_create_clientsession(
        hass, auto_cleanup=auto_cleanup, cookie_jar=CookieJar(), timeout=ClientTimeout(total=20)
    )
    client = KindertapClient(
        session, config[CONF_URL], config[CONF_USERNAME], config[CONF_PASSWORD]
    )
    return client, session


class DiaryConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Connect the existing integration to a Kindertap parent account."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self._account_form("user", user_input)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._account_form("reauth_confirm", user_input, self._get_reauth_entry())

    async def _account_form(self, step_id, user_input, entry=None):
        errors = {}
        values = user_input or (entry.data if entry else {})
        if user_input is not None:
            try:
                portal = normalize_portal(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                config = {
                    CONF_URL: portal,
                    CONF_USERNAME: user_input[CONF_USERNAME].strip(),
                    CONF_PASSWORD: user_input[CONF_PASSWORD],
                }
                client, session = create_client(self.hass, config, auto_cleanup=False)
                try:
                    children = await client.children()
                    if children:
                        await client.diary(next(iter(children)), dt_util.now().date().isoformat())
                    else:
                        errors["base"] = "no_children"
                except MfaRequired:
                    errors["base"] = "mfa_required"
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except KindertapError:
                    errors["base"] = "cannot_connect"
                finally:
                    session.detach()
                if not errors:
                    if entry:
                        return self.async_update_reload_and_abort(entry, data=config)
                    return self.async_create_entry(title="Kindertap", data=config)

        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema({
                vol.Required(CONF_URL, default=values.get(CONF_URL, DEFAULT_PORTAL)): str,
                vol.Required(CONF_USERNAME, default=values.get(CONF_USERNAME, "")): str,
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }),
            errors=errors,
        )
