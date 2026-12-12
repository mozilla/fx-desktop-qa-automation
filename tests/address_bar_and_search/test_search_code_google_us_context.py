import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import ExamplePage
from selenium.webdriver import Firefox

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "US"


@pytest.fixture()
def test_case():
    return "4572279"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", REGION),
        ("cookiebanners.service.mode", 1),
    ]


def test_search_code_google_us_context(driver: Firefox, google_search_codes):
    """
    C4572279 - Context Menu- Google Client ID
    Validates the search code for Google client ID when returned by a context menu search
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    example = ExamplePage(driver)

    codes = google_search_codes(REGION)

    # Search via context menu of selected text
    example.search_selected_header_via_context_menu()
    nav.record_requests(GOOGLE)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    nav.expect_search_client_code(
        "Example Domain", codes["context_menu"], GOOGLE_SEARCH
    )
