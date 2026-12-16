from shutil import copyfile

import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import GenericPage
from selenium.webdriver import Firefox
from selenium.webdriver.common.by import By

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "DE"
SEARCH_TERM = "soccer"
LOCAL_HTML = "basic_webpage.html"
HEADER = (By.CSS_SELECTOR, ".header")
SELECTED_TEXT = "This is a test page"


@pytest.fixture()
def test_case():
    return "3029768"


@pytest.fixture()
def local_page_url(tmp_path):
    copyfile(f"data/pages/{LOCAL_HTML}", tmp_path / LOCAL_HTML)
    return f"file://{tmp_path / LOCAL_HTML}"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", REGION),
        ("cookiebanners.service.mode", 1),
    ]


def test_search_code_google_non_us(
    driver: Firefox, google_search_codes, local_page_url: str
):
    """
    C1365269 - Default Search Code: Google - non-US.
    Verifies the correct search code is applied for Awesomebar and selected text search.
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    page = GenericPage(driver, url=local_page_url)

    codes = google_search_codes(REGION)

    # Search via Awesomebar
    nav.record_requests(GOOGLE)
    nav.search(SEARCH_TERM)
    nav.verify_search_client_code(SEARCH_TERM, codes["address_bar"], GOOGLE_SEARCH)
    nav.clear_awesome_bar()

    # Search via selected text context menu
    page.open()
    page.triple_click(HEADER)
    page.context_click(HEADER)
    nav.record_requests(GOOGLE)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    nav.verify_search_client_code(SELECTED_TEXT, codes["context_menu"], GOOGLE_SEARCH)
