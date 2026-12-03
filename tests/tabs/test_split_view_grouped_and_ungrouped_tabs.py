import pytest
from auto_fxui.browser_object import ContextMenu, SplitView, TabBar
from selenium.webdriver import Firefox

URLS = ["about:about", "about:mozilla", "about:license", "about:robots", "about:logo"]
GROUP_NAME = "Test Group"
UNGROUPED_TAB_TITLE = "The Book of Mozilla, 6:27"


@pytest.fixture()
def test_case():
    return "3903442"


@pytest.fixture()
def add_to_prefs_list():
    return [("browser.tabs.splitView.enabled", True)]


def test_split_view_grouped_and_ungrouped_tabs(driver: Firefox):
    """
    C3903442 - Verify that creating and separating a Split View between a grouped
    tab and an ungrouped tab keeps both tabs together in the group.
    """

    # Instantiate objects
    tabs = TabBar(driver)
    context_menu = ContextMenu(driver)
    split_view = SplitView(driver)

    tabs.open_urls_in_tabs(URLS, open_first_in_current_tab=True)
    tabs.wait_for_num_tabs(len(URLS))
    tabs.create_websites_tab_group(context_menu, GROUP_NAME, 4, [5])

    # Split the grouped tab with the ungrouped one
    split_view.create_split_view(5, UNGROUPED_TAB_TITLE)
    split_view.expect_split_view_count(1)
    assert URLS[1] in tabs.get_tab_groups()[0]["urls"]

    # Separate and check both tabs stay next to each other in the group
    split_view.select_urlbar_menu_option(SplitView.SEPARATE_TABS)
    split_view.expect_split_view_count(0)
    group_urls = tabs.get_tab_groups()[0]["urls"]
    assert URLS[1] in group_urls
    assert abs(group_urls.index(URLS[1]) - group_urls.index(URLS[4])) == 1
