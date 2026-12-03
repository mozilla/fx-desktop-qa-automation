import pytest
from auto_fxui.browser_object import Navigation, PanelUi, TabBar
from pytest_httpserver import HTTPServer
from selenium.webdriver import Firefox


@pytest.fixture()
def test_case():
    return "2359314"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("browser.privatebrowsing.resetPBM.enabled", True),
        ("browser.privatebrowsing.felt-privacy-v1", True),
    ]


@pytest.fixture()
def test_urls(httpserver: HTTPServer) -> list[str]:
    paths = ["/first", "/second"]
    for path in paths:
        httpserver.expect_request(path).respond_with_data(
            f"<html><body>Private session {path}</body></html>",
            content_type="text/html",
        )
    return [httpserver.url_for(path) for path in paths]


def test_data_clearance_from_private_window_can_be_canceled(
    driver: Firefox, panel_ui: PanelUi, tabs: TabBar, test_urls: list[str]
):
    """
    C2359314 - Verify that data clearance from a Private Window can be canceled
    """
    # Instantiate objects
    nav = Navigation(driver)

    # Step 1: Open a private window.
    panel_ui.open_and_switch_to_new_window("private")

    # Step 2: Open two pages and record the session's tabs.
    tabs.open_urls_in_tabs(test_urls, open_first_in_current_tab=True)

    open_tabs = set(driver.window_handles)

    # Step 3: Open the End private session confirmation panel.
    nav.click_on("end-private-session-button")

    nav.element_visible("delete-session-data-button")

    # Step 4: Cancel and verify the panel closes without replacing any tabs.
    # WebDriver click cannot scroll the moz-button into view; use pointer actions.
    nav.multi_click(1, "cancel-session-data-button")
    nav.element_not_visible("delete-session-data-button")

    assert set(driver.window_handles) == open_tabs, (
        "Canceling data clearance should preserve all existing tabs"
    )
    nav.url_contains(test_urls[-1])

    # Step 5: Reopen the panel and verify confirmation is still required.
    nav.click_on("end-private-session-button")

    nav.element_visible("delete-session-data-button")
    nav.element_attribute_contains("always-ask-pbm-checkbox", "checked", "true")
