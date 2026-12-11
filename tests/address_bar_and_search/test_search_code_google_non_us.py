import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import ExamplePage
from selenium.webdriver import Firefox

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "DE"
SEARCH_TERM = "soccer"


@pytest.fixture()
def test_case():
    return "3029768"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", REGION),
        ("cookiebanners.service.mode", 1),
    ]


def test_search_code_google_non_us(driver: Firefox, google_search_codes):
    """
    C1365269 - Default Search Code: Google - non-US.
    Verifies the correct search code is applied for Awesomebar and selected text search.
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    example = ExamplePage(driver)

    codes = google_search_codes(REGION)

    # Search via Awesomebar
    nav.record_requests(GOOGLE)
    nav.search(SEARCH_TERM)
    nav.expect_search_client_code(SEARCH_TERM, codes["address_bar"], GOOGLE_SEARCH)
    nav.clear_awesome_bar()

    # Search via selected text context menu
    example.search_selected_header_via_context_menu()
    nav.record_requests(GOOGLE)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    nav.expect_search_client_code(
        "Example Domain", codes["context_menu"], GOOGLE_SEARCH
    )
