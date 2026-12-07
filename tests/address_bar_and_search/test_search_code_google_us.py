from urllib.parse import parse_qs, urlparse

import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import ExamplePage
from selenium.webdriver import Firefox

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "US"
SEARCH_TERM = "soccer"


@pytest.fixture()
def test_case():
    return "3029765"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", REGION),
        ("cookiebanners.service.mode", 1),
    ]


def test_search_code_google_us(driver: Firefox, google_search_codes):
    """
    C3029765 - Default Search Code: Google - US
    This tests searching via Awesomebar and selected text
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    example = ExamplePage(driver)

    codes = google_search_codes(REGION)

    # Check the first search request Firefox sent, before any Google redirect.
    def assert_search_code(term: str, expected: str):
        requests = nav.wait_for_requests(until_prefix=GOOGLE_SEARCH)
        sent = next(url for url in requests if url.startswith(GOOGLE_SEARCH))
        client = parse_qs(urlparse(sent).query).get("client")
        assert client == [expected], (
            f"Expected client={expected} in {sent}. "
            f"The search engine builds {nav.get_search_submission(term)}. "
            f"Google requests, in order: {requests}"
        )

    # Search via the Awesomebar
    nav.record_requests(GOOGLE)
    nav.search(SEARCH_TERM)
    assert_search_code(SEARCH_TERM, codes["address_bar"])
    nav.clear_awesome_bar()

    # Search via context menu of selected text
    example.search_selected_header_via_context_menu()
    nav.record_requests(GOOGLE)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    assert_search_code("Example Domain", codes["context_menu"])
