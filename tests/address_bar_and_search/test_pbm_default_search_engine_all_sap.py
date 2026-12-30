from shutil import copyfile

import pytest
from auto_fxui.browser_object import ContextMenu, Navigation, PanelUi, TabBar
from auto_fxui.page_object import AboutNewtab, AboutPrefs, GenericPage
from selenium.webdriver import Firefox
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

SEARCH_TERM = "soccer"
ENGINE_NAME = "Bing"
EXPECTED_URL_PART = "bing.com/search"
LOCAL_HTML = "basic_webpage.html"
HEADER = (By.CSS_SELECTOR, ".header")


@pytest.fixture()
def test_case():
    return "C4720709"  # Replace with your TestRail case ID


@pytest.fixture()
def local_page_url(tmp_path):
    copyfile(f"data/pages/{LOCAL_HTML}", tmp_path / LOCAL_HTML)
    return f"file://{tmp_path / LOCAL_HTML}"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.search.separatePrivateDefault.featureGate", True),
        ("browser.search.separatePrivateDefault.ui.enabled", True),
    ]


def test_pbm_default_search_engine_all_sap(driver: Firefox, local_page_url: str):
    """
    C0000000 - The new default search engine for PBM is used for all SAP
    """
    # Instantiate objects
    nav = Navigation(driver)
    tabs = TabBar(driver)
    panel_ui = PanelUi(driver)
    context_menu = ContextMenu(driver)
    about_prefs = AboutPrefs(driver, category="search")
    newtab = AboutNewtab(driver)
    page = GenericPage(driver, url=local_page_url)

    # 1. Launch Firefox and navigate to about:preferences#search
    about_prefs.open()

    # 2. Set default search engine for private windows to Bing
    checkbox = about_prefs.get_element("separate-private-engine-checkbox")
    if checkbox.get_attribute("checked") != "true":
        checkbox.click()
    about_prefs.private_search_engine_dropdown().select_option(ENGINE_NAME)

    # 3. Open a PB window and add the search bar
    panel_ui.open_private_window()
    tabs.switch_to_new_window()
    nav.add_search_bar_via_customizable_ui()

    # 4. Perform a search in the PB window from the newly added search bar
    nav.search_bar_search(SEARCH_TERM)
    nav.verify_domain("bing.com")

    # 5. Perform a search from the newtab searchbar
    tabs.open_and_switch_to_new_tab()
    newtab.element_clickable("incontent-search-container")
    newtab.click_on("incontent-search-container")
    nav.set_awesome_bar()
    nav.type_in_awesome_bar(SEARCH_TERM + Keys.ENTER, reset=False)
    nav.verify_domain("bing.com")

    # 6. Perform a search from the context menu
    page.open()
    page.triple_click(HEADER)
    page.context_click(HEADER)
    initial_tabs = len(driver.window_handles)
    context_menu.click_and_hide_menu("context-menu-search-selected-text")
    tabs.wait_for_num_tabs(initial_tabs + 1)
    tabs.switch_to_new_tab()
    nav.verify_domain("bing.com")
