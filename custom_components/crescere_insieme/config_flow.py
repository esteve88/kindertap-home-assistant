"""Set up a local diary source from the Home Assistant UI."""

from pathlib import Path

from homeassistant import config_entries

from .const import DIARY_FILENAME, DOMAIN
from .diary import load_diaries


class DiaryConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure the local Crescere Insieme diary."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Check that the configured diary file is readable."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            path = Path(self.hass.config.path(DIARY_FILENAME))
            try:
                await self.hass.async_add_executor_job(load_diaries, path)
            except OSError:
                errors["base"] = "file_unavailable"
            except ValueError:
                errors["base"] = "invalid_diary"
            else:
                return self.async_create_entry(title="Crescere Insieme", data={})

        return self.async_show_form(step_id="user", errors=errors)
