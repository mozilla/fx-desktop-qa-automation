from shutil import copyfile

import pytest
from auto_fxui.browser_object import ContextMenu, Navigation
from auto_fxui.page_object import GenericPage
from selenium.webdriver import Firefox
from selenium.webdriver.common.by import By

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "US"
LOCAL_HTML = "basic_webpage.html"
HEADER = (By.CSS_SELECTOR, ".header")
SELECTED_TEXT = "This is a test page"


@pytest.fixture()
def test_case():
    return "4572279"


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


def test_search_code_google_us_context(
    driver: Firefox, google_search_codes, local_page_url: str
):
    """
    C4572279 - Context Menu- Google Client ID
    Validates the search code for Google client ID when returned by a context menu search
    """
    # Instantiate objects
    nav = Navigation(driver)
    context_menu = ContextMenu(driver)
    page = GenericPage(driver, url=local_page_url)

    codes = google_search_codes(REGION)

    # Search via context menu of the selected page header
    page.open()
    page.triple_click(HEADER)
    page.context_click(HEADER)
    nav.record_requests(GOOGLE)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    nav.verify_search_client_code(SELECTED_TEXT, codes["context_menu"], GOOGLE_SEARCH)
