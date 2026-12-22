import pytest
from selenium.common.exceptions import TimeoutException
from selenium.webdriver import ActionChains, Firefox, Keys
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from auto_fxui.browser_object_navigation import Navigation

# Test configuration
DESIRED_SITE = "https://www.ecosia.org"
SEARCH_QUERY = "test123"
PAGE_LOAD_TIMEOUT = 15
MODAL_TIMEOUT = 3
MAX_TAB_PRESSES = 8

# Locators (update here if Ecosia's DOM changes)
SEARCH_BOX_LOCATOR = (By.CSS_SELECTOR, "textarea[name='q']")
CLOSE_MODAL_BTN_LOCATOR = (
    By.CSS_SELECTOR,
    "[data-test-id='app-promo-modal'] button[aria-label*='Close' i], "
    "[role='dialog'] button[aria-label*='Close' i]",
)


@pytest.fixture()
def test_case():
    return "3897532"


def test_contextual_search_new_search_box(driver: Firefox):
    """
    C3897532 - Contextual search is functional from the new search box on a search engine page
    """

    # Instantiate objects
    nav = Navigation(driver)
    wait = WebDriverWait(driver, timeout=PAGE_LOAD_TIMEOUT)

    # 1. Navigate to www.ecosia.org
    nav.search(DESIRED_SITE)
    initial_handles = driver.window_handles

    # Switch to web content context
    with driver.context(driver.CONTEXT_CONTENT):
        # 2. Wait until the desired web page is ready
        assert wait.until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        ), "Ecosia page did not finish loading"

        search_box = wait.until(EC.visibility_of_element_located(SEARCH_BOX_LOCATOR))
        assert search_box.is_enabled(), "Search box is not enabled for input"

        # 3. Check if the app modal is displayed, and if so, close it
        try:
            close_modal_btn = WebDriverWait(driver, timeout=MODAL_TIMEOUT).until(
                EC.element_to_be_clickable(CLOSE_MODAL_BTN_LOCATOR)
            )
            close_modal_btn.click()
            wait.until(EC.invisibility_of_element(close_modal_btn))
        except TimeoutException:
            pass

        # 4. Focus on the search bar and type something
        search_box.click()
        search_box.send_keys(SEARCH_QUERY)

        # 5. Press Tab to select the Search with Ecosia button and assert focus
        # Use ActionChains so Tab passes through non-interactable elements (e.g., <audio-recorder>)
        actions = ActionChains(driver)
        active_element = search_box
        for _ in range(MAX_TAB_PRESSES):
            actions.send_keys(Keys.TAB).perform()
            active_element = driver.switch_to.active_element
            if active_element.get_attribute("type") == "submit":
                break

        assert active_element.get_attribute("type") == "submit", (
            f"Expected submit button to be focused after Tab, got: "
            f"{active_element.tag_name} (type={active_element.get_attribute('type')})"
        )

        # 6. Submit the search and assert it happened in the same tab
        active_element.send_keys(Keys.ENTER)
        wait.until(EC.url_contains("q="))

        assert len(driver.window_handles) == len(initial_handles), (
            "Search opened in a new tab instead of the same tab"
        )
        assert SEARCH_QUERY in driver.current_url, (
            f"Expected search query '{SEARCH_QUERY}' in URL, got: {driver.current_url}"
        )
