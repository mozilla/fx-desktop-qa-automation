import pytest
from auto_fxui.browser_object import Navigation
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

    codes = google_search_codes(REGION)

    # Search via the Awesomebar
    nav.record_requests(GOOGLE)
    nav.search(SEARCH_TERM)
    nav.expect_search_client_code(SEARCH_TERM, codes["address_bar"], GOOGLE_SEARCH)
