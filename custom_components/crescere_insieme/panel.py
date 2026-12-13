"""Register the local diary view in Home Assistant’s sidebar."""

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .photos import DiaryPhotosView

PANEL_PATH = "kindertap-diary"
PANEL_ELEMENT = "kindertap-diary-panel"
PANEL_MODULE = f"/{PANEL_PATH}/panel-0.2.4.js"
PANEL_LOGO = f"/{PANEL_PATH}/crescere-insieme.png"
PANEL_ASSET_REGISTERED = f"{DOMAIN}_panel_asset_registered"


async def async_register_diary_panel(hass: HomeAssistant) -> None:
    """Serve the panel from the integration package when the frontend is loaded."""
    if "frontend" not in hass.config.components:
        return

    if PANEL_ASSET_REGISTERED not in hass.data:
        package = Path(__file__).parent
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(PANEL_MODULE, str(package / "diary-panel.js"), True),
                StaticPathConfig(PANEL_LOGO, str(package / "brand" / "icon.png"), True),
            ]
        )
        hass.http.register_view(DiaryPhotosView(hass))
        hass.data[PANEL_ASSET_REGISTERED] = True

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title="Kindertap Diary",
        sidebar_icon="mdi:notebook-outline",
        module_url=PANEL_MODULE,
    )


@callback
def async_remove_diary_panel(hass: HomeAssistant) -> None:
    """Remove the sidebar view when the integration is unloaded."""
    if PANEL_ASSET_REGISTERED in hass.data:
        frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
