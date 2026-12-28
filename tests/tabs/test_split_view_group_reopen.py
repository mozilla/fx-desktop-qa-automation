import pytest
from auto_fxui.browser_object import ContextMenu, SplitView, TabBar
from selenium.webdriver import Firefox

URLS = [
    "about:about",
    "about:mozilla",
    "about:license",
    "about:robots",
    "about:logo",
    "about:support",
]
GROUP_NAME = "Test Group"


@pytest.fixture()
def test_case():
    return "3903452"


@pytest.fixture()
def add_to_prefs_list():
    return [("browser.tabs.splitView.enabled", True)]


def test_split_view_group_reopen(
    driver: Firefox,
    sys_platform: str,
):
    """
    C3903452 - Verify that Split Views are restored when reopening groups
    """

    # Instantiate objects
    tabs = TabBar(driver)
    context_menu = ContextMenu(driver)
    split_view = SplitView(driver)

    tabs.open_urls_in_tabs(URLS, open_first_in_current_tab=True)
    tabs.wait_for_num_tabs(len(URLS))

    # Create a tab group containing two Split Views
    tabs.create_websites_tab_group(context_menu, GROUP_NAME, 1, [2, 3, 4, 5])

    selected_tabs_1 = tabs.select_multiple_tabs_by_indices([2, 3], sys_platform)
    tabs.context_click(selected_tabs_1[1])
    context_menu.click_and_hide_menu("context-menu-add-split-view")

    selected_tabs_2 = tabs.select_multiple_tabs_by_indices([4, 5], sys_platform)
    tabs.context_click(selected_tabs_2[1])
    context_menu.click_and_hide_menu("context-menu-add-split-view")
    split_view.expect_split_view_count(2)

    # Save and close the group, then restore it
    tabs.save_and_close_tab_group()
    tabs.wait_for_num_tabs(1)
    tabs.reopen_tabs_with_shortcut(1)

    # Verify that both Split Views are restored
    split_view.expect_split_view_count(2)
