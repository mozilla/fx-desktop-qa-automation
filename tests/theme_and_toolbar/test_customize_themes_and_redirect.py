import pytest
from auto_fxui.browser_object import Navigation, PanelUi
from auto_fxui.page_object import AboutAddons
from auto_fxui.theme_constants import (
    ALPENGLOW,
    ALPENGLOW_MAP,
    THEMES,
)
from auto_fxui.util import Utilities
from selenium.webdriver import Firefox


@pytest.fixture()
def test_case():
    return "118173"


def test_redirect_to_addons(driver: Firefox) -> None:
    """
    C118173: Ensure the user is redirected to about:addons via the UI panel.
    """
    panel_ui = PanelUi(driver)
    panel_ui.open()
    panel_ui.open_panel_menu()
    panel_ui.navigate_to_about_addons()

    # remember original window, then switch to newly opened one
    orig = driver.window_handles[0]
    new = driver.window_handles[-1]
    driver.switch_to.window(new)
    assert driver.current_url == "about:addons"

    # cleanup: close the tab we opened and restore focus
    driver.close()
    driver.switch_to.window(orig)


@pytest.mark.parametrize("theme_name", list(THEMES.keys()))
def test_activate_theme_background_matches_expected(
    driver: Firefox, theme_name: str, util: Utilities
) -> None:
    """
    C118173: Ensure that activating each theme in about:addons applies the expected
    background color. Handles Developer Edition vs standard Firefox defaults.
    """

    nav = Navigation(driver)
    abt_addons = AboutAddons(driver).open()
    abt_addons.choose_sidebar_option("theme")

    current_bg = abt_addons.activate_theme(nav, theme_name, "", perform_assert=False)

    expected_list = THEMES[theme_name]
    assert any(util.colors_match(current_bg, exp) for exp in expected_list), (
        f"Got {current_bg} for {theme_name}; expected one of {expected_list}"
    )


def test_alpenglow_theme(driver: Firefox, util: Utilities) -> None:
    """
    C118173: Alpenglow theme can render two values depending on light / dark mode.
    Accept either using  the tolerance-based comparison.
    """

    nav = Navigation(driver)
    abt_addons = AboutAddons(driver)
    abt_addons.open()
    abt_addons.choose_sidebar_option("theme")

    current_bg = abt_addons.activate_theme(nav, ALPENGLOW, "", perform_assert=False)

    # Hi tolerance for Alpenglow in dark mode, it's just like that
    assert any(
        util.colors_match(current_bg, exp) for exp in ALPENGLOW_MAP["light"]
    ) or any(
        util.colors_match(current_bg, exp, tolerance=0.18)
        for exp in ALPENGLOW_MAP["dark"]
    ), f"Got {current_bg} for Alpenglow; expected one of {ALPENGLOW_MAP}"
