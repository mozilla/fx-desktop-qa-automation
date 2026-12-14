import pytest
from auto_fxui.browser_object import ContextMenu, Navigation, Sidebar, SplitView, TabBar
from selenium.webdriver import Firefox

URLS = ["https://example.com/", "https://www.wikipedia.org/"]


@pytest.fixture()
def test_case():
    return "3903454"


@pytest.fixture()
def add_to_prefs_list():
    return [("browser.tabs.splitView.enabled", True)]


@pytest.mark.parametrize(
    "vertical_tabs, sidebar_expanded",
    [(False, None), (True, True), (True, False)],
    ids=["horizontal_tabs", "vertical_tabs_expanded", "vertical_tabs_collapsed"],
)
def test_split_view_context_menu_two_selected_tabs(
    driver: Firefox,
    vertical_tabs: bool,
    sidebar_expanded: bool | None,
    sys_platform: str,
):
    """
    C3903454 - Verify that the Split View context menu option is working when two tabs are selected in Horizontal and Vertical mode
    """
    # Initialize browser objects

    tabs = TabBar(driver)
    context_menu = ContextMenu(driver)
    sidebar = Sidebar(driver)
    split_view = SplitView(driver)
    nav = Navigation(driver)

    # Enable vertical tabs when required
    if vertical_tabs:
        nav.toggle_vertical_tabs()
        sidebar.expect_sidebar_expanded()
        if sidebar_expanded is False:
            sidebar.click_sidebar_button()
            sidebar.expect_sidebar_expanded(False)

    # Open two tabs and wait for open
    tabs.open_urls_in_tabs(URLS, open_first_in_current_tab=True)
    tabs.wait_for_num_tabs(len(URLS))

    # Select two tabs
    selected_tabs = tabs.select_multiple_tabs_by_indices([1, 2], sys_platform)

    # Open the context menu and verify that the "Open in Split View" option is displayed
    tabs.context_click(selected_tabs[1])
    context_menu.element_visible("context-menu-add-split-view")
    context_menu.element_attribute_contains(
        "context-menu-add-split-view", "label", "Open in Split View"
    )
    # Create Split View
    context_menu.click_and_hide_menu("context-menu-add-split-view")

    # Verify that Split View is active with two tabs and correct URL on each side
    split_view.expect_split_view_active()
    split_view.expect_panel_url(SplitView.LEFT, URLS[0])
    split_view.expect_panel_url(SplitView.RIGHT, URLS[1])
    assert split_view.count_tabs_in_split_view() == 2
