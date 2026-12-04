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

    # Google may redirect automated searches with a different client, so check the
    # first request, the one Firefox sent.
    def assert_search_code():
        sent = nav.wait_for_requests()[0]
        client = parse_qs(urlparse(sent).query).get("client")
        assert client == [FX_SEARCH_CODE], f"Expected client={FX_SEARCH_CODE} in {sent}"

    # Search via Awesomebar
    nav.record_requests(GOOGLE_SEARCH)
    nav.search(SEARCH_TERM)
    assert_search_code()
    nav.clear_awesome_bar()

    # Search via selected text context menu
    example.search_selected_header_via_context_menu()
    nav.record_requests(GOOGLE_SEARCH)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    assert_search_code()
