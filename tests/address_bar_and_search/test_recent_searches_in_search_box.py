from urllib.parse import quote, quote_plus

import pytest
from auto_fxui.browser_object import Navigation, TabBar
from auto_fxui.page_object import AboutPrefs
from selenium.webdriver import Firefox
from selenium.webdriver.support.ui import WebDriverWait

DEFAULT_SEARCH_ENGINE_NAME = "DuckDuckGo"

ADDRESS_BAR_TERMS = ["mozilla history", "firefox history"]
SEARCH_BAR_TERMS = ["python history", "selenium history"]


@pytest.fixture()
def test_case():
    return "3897551"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.widget.new", True),
        # Avoid remote search suggestions / network-dependent flakiness
        ("browser.search.suggest.enabled", False),
        ("browser.urlbar.suggest.searches", False),
        # Keep search results in the current tab
        ("browser.search.openintab", False),
    ]


def _wait_for_search_results(driver: Firefox, term: str, timeout: int = 15):
    """Wait until the current tab navigates to the search results URL."""
    encoded_terms = {quote_plus(term), quote(term)}
    WebDriverWait(driver, timeout).until(
        lambda d: any(part in d.current_url for part in encoded_terms)
    )


def test_recent_searches_in_search_box(driver: Firefox):
    """
    C3897551 - Verify that recent searches are visible in the Search Box.
    """
    nav = Navigation(driver)
    tabs = TabBar(driver)
    about_prefs = AboutPrefs(driver, category="search")

    # Setup: add the Search Bar to the toolbar.
    nav.add_search_bar_via_customizable_ui()

    # Set DuckDuckGo as the default search engine.
    about_prefs.open()
    about_prefs.search_engine_dropdown().select_option(DEFAULT_SEARCH_ENGINE_NAME)
    about_prefs.wait_for_default_search_engine(DEFAULT_SEARCH_ENGINE_NAME)

    # Step 1: Perform searches using the address bar.
    for term in ADDRESS_BAR_TERMS:
        tabs.open_and_switch_to_new_tab()
        nav.search(term)
        _wait_for_search_results(driver, term)

    # Step 2: Perform searches using the Search Bar.
    for term in SEARCH_BAR_TERMS:
        tabs.open_and_switch_to_new_tab()
        nav.search_bar_search(term)
        _wait_for_search_results(driver, term)

    # Step 3: Focus the empty Search Bar and wait for recent searches.
    tabs.open_and_switch_to_new_tab()
    nav.clear_search_bar()
    nav.click_on("searchbar-input")
    nav.verify_search_bar_is_focused()

    expected_searches = ADDRESS_BAR_TERMS + SEARCH_BAR_TERMS

    nav.expect_searchbar_suggestion_titles(expected_searches)
    nav.expect_searchbar_history_suggestion_titles(expected_searches)
