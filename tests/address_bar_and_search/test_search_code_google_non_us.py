from urllib.parse import parse_qs, urlparse

import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import ExamplePage
from selenium.webdriver import Firefox

GOOGLE_SEARCH = "https://www.google.com/search?"
FX_SEARCH_CODE = "firefox-b-d"
SEARCH_TERM = "soccer"


@pytest.fixture()
def test_case():
    return "3029768"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", "DE"),
        ("cookiebanners.service.mode", 1),
    ]


def test_search_code_google_non_us(driver: Firefox):
    """
    C1365269 - Default Search Code: Google - non-US.
    Verifies the correct search code is applied for Awesomebar and selected text search.
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    example = ExamplePage(driver)

    # Google may redirect automated searches to its own /search URL and a CAPTCHA, so
    # look for the URL Firefox requested among the new ones in history.
    def assert_search_code(seen: list[str]):
        new = nav.wait_for_new_history_urls(GOOGLE_SEARCH, seen)
        clients = [
            parse_qs(urlparse(url).query).get("client", [None])[0] for url in new
        ]
        assert FX_SEARCH_CODE in clients, f"Expected client={FX_SEARCH_CODE} in {new}"

    # Search via Awesomebar
    seen = nav.get_history_urls(GOOGLE_SEARCH)
    nav.search(SEARCH_TERM)
    assert_search_code(seen)
    nav.clear_awesome_bar()

    # Search via selected text context menu
    example.search_selected_header_via_context_menu()
    seen = nav.get_history_urls(GOOGLE_SEARCH)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    assert_search_code(seen)
