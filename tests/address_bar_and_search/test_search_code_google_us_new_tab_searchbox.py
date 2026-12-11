import pytest
from auto_fxui.browser_object import Navigation, TabBar
from auto_fxui.page_object import AboutNewtab
from selenium.webdriver import Firefox
from selenium.webdriver.common.keys import Keys

GOOGLE = "https://www.google.com/"
GOOGLE_SEARCH = f"{GOOGLE}search?"
REGION = "US"
SEARCH_TERM = "soccer"


@pytest.fixture()
def test_case():
    return "4618650"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.region", REGION),
        ("cookiebanners.service.mode", 1),
        ("browser.newtabpage.activity-stream.testing.shouldInitializeFeeds", True),
        ("browser.urlbar.newtab.featureGate", True),
    ]


def test_search_code_google_us_new_tab_searchbox(driver: Firefox, google_search_codes):
    """
    C4618650 - New tab searchbar: Google - clientID.
    Searches from the new tab page's search box and checks the Google client code.
    """
    # Instantiate objects
    nav = Navigation(driver)
    tabs = TabBar(driver)
    newtab = AboutNewtab(driver)

    codes = google_search_codes(REGION)

    # Search from the new tab page's search box
    tabs.open_and_switch_to_new_tab()
    newtab.element_clickable("newtab-searchbar-input")
    nav.record_requests(GOOGLE)
    search_input = newtab.get_element("newtab-searchbar-input")
    search_input.clear()
    search_input.send_keys(SEARCH_TERM + Keys.ENTER)
    nav.expect_search_client_code(
        SEARCH_TERM, codes["new_tab_searchbox"], GOOGLE_SEARCH
    )
