import pytest
from auto_fxui.browser_object_navigation import Navigation
from auto_fxui.page_object_about_pages import AboutTelemetry
from auto_fxui.page_object_prefs import AboutPrefs
from selenium.webdriver import Firefox

TEXT = "Firefox"
SEARCH_PROVIDER = "Google"


@pytest.fixture()
def test_case():
    return "3028909"


def test_search_engine_result_page_load_on_reload(driver: Firefox):
    """
    C3028909 - Search Engine Result Page loads as a result of a reload
    """

    prefs = AboutPrefs(driver, category="search")
    prefs.open()
    prefs.select_default_search_engine_by_key(SEARCH_PROVIDER)
    prefs.wait_for_default_search_engine(SEARCH_PROVIDER)

    nav = Navigation(driver)
    telemetry = AboutTelemetry(driver)

    # Go to "Customize Toolbar", drag Search bar to Toolbar and click Done
    nav.add_search_bar_to_toolbar()

    # Using the search bar perform a search
    nav.search_bar_search(TEXT)
    nav.url_contains(TEXT)
    nav.refresh_page()

    # Go to about:telemetry -> Raw JSON -> Raw data
    telemetry.open()
    telemetry.open_raw_json_data()

    # Verify the ping
    ping_value = telemetry.get_searchbar_ping_value(SEARCH_PROVIDER)
    assert ping_value == 1, (
        f"Expected searchbar ping for {SEARCH_PROVIDER} with value 1, "
        f"got {ping_value!r}"
    )
