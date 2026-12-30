import pytest
from selenium.webdriver import Firefox
from selenium.webdriver.common.keys import Keys

from auto_fxui.browser_object import Navigation

DESIRED_SITE = "https://www.ecosia.org"
SEARCH_ENGINE = "Ecosia"
TYPED_TEXT = "test123"
DOMAIN = "ecosia.org"


@pytest.fixture()
def test_case():
    return "3897532"


@pytest.fixture()
def add_to_prefs_list():
    return [("browser.search.widget.new", True)]


def test_contextual_search_new_search_box(driver: Firefox):
    """
    C3897532 - Contextual search is functional from the new search box on a search engine page(Ecosia).
    """
    nav = Navigation(driver)

    # Setup: add the new search bar to the toolbar.
    nav.add_search_bar_via_customizable_ui()

    # Step 1: Navigate to www.ecosia.org.
    nav.search(DESIRED_SITE)
    nav.url_contains(DOMAIN)
    initial_handles = driver.window_handles

    # Step 2: Type the engine name in the new search box widget.
    nav.type_in_search_bar(TYPED_TEXT)
    nav.element_attribute_is("searchbar-input", "value", TYPED_TEXT)
    nav.element_visible(
        "searchbar-opensearch-contextual-search-button", labels=[SEARCH_ENGINE]
    )

    # Step 3: Tab to the "Search with Ecosia" button and activate it.
    nav.perform_key_combo_chrome(Keys.TAB)
    nav.element_visible(
        "searchbar-opensearch-contextual-search-button-selected",
        labels=[SEARCH_ENGINE],
    )
    nav.perform_key_combo_chrome(Keys.ENTER)

    # Step 4: Verify Ecosia search results loaded in the same tab.
    nav.url_contains(f"{DOMAIN}/search")
    nav.url_contains(TYPED_TEXT)
    assert len(driver.window_handles) == len(initial_handles), (
        "Search opened in a new tab instead of the same tab"
    )
