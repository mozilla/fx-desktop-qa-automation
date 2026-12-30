import logging
import re
import time
from typing import Callable, Literal
from urllib.parse import parse_qs, urlparse

from selenium.common.exceptions import (
    InvalidSessionIdException,
    NoSuchWindowException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver import ActionChains, Firefox
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .browser_object_context_menu import ContextMenu
from .browser_object_panel_ui import PanelUi
from .classes.bookmark import Bookmark
from .page_base import BasePage, Page
from .page_object_customize_firefox import CustomizeFirefox
from .util import BrowserActions


class Navigation(BasePage):
    """Page Object Model for nav buttons, AwesomeBar and toolbar"""

    URL_TEMPLATE = "about:blank"

    # XPath selectors for Firefox's PanelMultiView widget system. The Library menu is a stack of nested subviews.
    # When you navigate deeper, Firefox keeps the previous views in the DOM and just marks them as offscreen. These
    # XPaths help us target the currently active/visible view. They live here (not in the JSON selectors) because
    # they're "state" checks for panel transitions, not a single element we interact with.
    XPATH_LIBRARY_RECENTLY_CLOSED_TABS_VIEW_VISIBLE = (
        "//*[@id='appMenu-library-recentlyClosedTabs' and @visible='true' "
        "and not(ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' offscreen ')])]"
    )
    XPATH_PANEL_OPEN = "//*[@panelopen='true']"
    XPATH_RECENTLY_CLOSED_TABS_NOT_OFFSCREEN = (
        "//*[@id='appMenuRecentlyClosedTabs' and not(ancestor::*[contains(concat(' ', normalize-space("
        "@class), ' '), ' offscreen ')])]"
    )
    BROWSER_MODES = {
        "Bookmarks": "*",
        "Tabs": "%",
        "History": "^",
        "Actions": ">",
    }
    VALID_SEARCH_MODES = {
        "Google",
        "eBay",
        "Bing",
        "DuckDuckGo",
        "Wikipedia (en)",
        "Firefox Add-ons",
    }
    _TARGET_URI_RE = re.compile(r'targetURI="([^"]+)"', re.IGNORECASE)

    def __init__(self, driver: Firefox, **kwargs):
        super().__init__(driver, **kwargs)
        self.search_bar = None
        self.awesome_bar = None
        self.change_search_settings_button = None
        self.bookmarks_toolbar = "bookmarks-toolbar"
        self.context_menu = ContextMenu(self.driver)
        self.panel_ui = PanelUi(self.driver)
        self.customize = CustomizeFirefox(self.driver)

    @BasePage.context_chrome
    def set_awesome_bar(self) -> BasePage:
        """Set the awesome_bar attribute of the Navigation object"""
        self.awesome_bar = self.get_element("awesome-bar")
        return self

    @BasePage.context_chrome
    def get_awesome_bar(self) -> WebElement:
        """Get the Awesome Bar. Prefer this over get_element."""
        self.set_awesome_bar()
        return self.awesome_bar

    @BasePage.context_chrome
    def get_awesome_bar_text(self):
        """
        Get the text directly from the awesome bar.
        This is different from 'driver.current_url' which pulls from href
        """
        awesome_bar = self.get_element("awesome-bar").get_attribute("value")
        return awesome_bar

    @BasePage.context_chrome
    def clear_awesome_bar(self) -> BasePage:
        """Clear the Awesome Bar. Prefer this over get_element("awesome-bar").clear()"""
        self.set_awesome_bar()
        self.awesome_bar.clear()
        return self

    @BasePage.context_chrome
    def append_to_awesome_bar_and_submit(self, text: str) -> BasePage:
        """Append text to the current Awesome Bar value and submit."""
        awesome_bar = self.get_element("awesome-bar")
        awesome_bar.click()
        awesome_bar.send_keys(Keys.END)
        awesome_bar.send_keys(text)
        self.wait.until(
            lambda _: (
                self.get_element("awesome-bar").get_attribute("value").endswith(text)
            )
        )
        awesome_bar.send_keys(Keys.ENTER)
        return self

    @BasePage.context_chrome
    def type_in_awesome_bar(self, term: str, reset=True) -> BasePage:
        """
        Type text into the Awesome Bar.

        reset=True (default): refocuses and clicks the Awesome Bar before typing,
        which moves the cursor to the end.

        reset=False: keeps the current cursor position (useful when tests manually
        move the caret with arrow keys).
        """
        if reset:
            self.set_awesome_bar()
            self.awesome_bar.click()

        self.awesome_bar.send_keys(term)
        return self

    @BasePage.context_chrome
    def verify_result_term(self, url):
        """
        Verify the result url and action term after typing in the Awesome Bar.
        """
        url_element = self.get_element("search-result-url")
        action_element = self.get_element("search-result-action-term")
        self.expect(lambda _: (url_element.text, action_element.text) == (url, "Visit"))

    def set_search_mode_via_awesome_bar(self, mode: str) -> BasePage:
        """
        Given a `mode`, set the Awesome Bar search mode. Returns self.

        Parameter
        ---------
        mode: str
            The name of the search mode, or the keystroke shortcut (e.g. ^ for History)
        """
        if mode in self.BROWSER_MODES:
            abbr = self.BROWSER_MODES[mode]
        else:
            abbr = mode.lower()[:2]
        self.type_in_awesome_bar(abbr)
        self.wait.until(
            EC.visibility_of_element_located(
                self.get_selector("tab-to-search-text-span")
            )
        )
        self.awesome_bar.send_keys(Keys.TAB)
        self.wait.until(
            EC.text_to_be_present_in_element(
                self.get_selector("search-mode-span"), mode
            )
        )
        return self

    @BasePage.context_chrome
    def click_firefox_suggest(self) -> None:
        """Click the Firefox suggested result."""
        self.get_element("firefox-suggest").click()

    @BasePage.context_chrome
    def click_switch_to_tab(self) -> None:
        """
        Clicks the 'Switch to Tab' suggestion in the URL bar results.
        Assumes the caller already typed into the awesome bar.

        This uses a minimal wait that returns the list of matches only
        when at least one element is found.
        """

        # Wait until at least one switch-to-tab result is present
        switch_items = self.wait.until(
            lambda d: self.get_elements("switch-to-tab") or None
        )

        # Click the first matching row
        switch_items[0].click()

    @BasePage.context_chrome
    def find_switch_tab_result(self, url_fragment: str) -> WebElement | None:
        """
        Return the switch-to-tab result in the URL bar whose URL contains
        `url_fragment`, or None if it is not listed right now. Does not wait.
        """
        try:
            for row in self.get_elements("switch-to-tab"):
                url = row.find_element(*self.get_selector("switch-to-tab-url"))
                if url_fragment in url.get_attribute("textContent"):
                    return row
        except StaleElementReferenceException:
            pass
        return None

    @BasePage.context_chrome
    def expect_switch_tab_action_text(
        self, url_fragment: str, expected_text: str
    ) -> BasePage:
        """
        Wait until the switch-to-tab result for `url_fragment` reads
        `expected_text`, e.g. 'Move Tab to Split View'.
        """

        def _action_matches(_):
            # The results list can refresh between finding the row and reading it
            try:
                row = self.find_switch_tab_result(url_fragment)
                if row is None:
                    return False
                action = row.find_element(*self.get_selector("switch-to-tab-action"))
                return action.get_attribute("textContent").strip() == expected_text
            except StaleElementReferenceException:
                return False

        self.expect(_action_matches)
        return self

    @BasePage.context_chrome
    def click_switch_tab_result(self, url_fragment: str) -> BasePage:
        """Click the switch-to-tab result in the URL bar for `url_fragment`."""

        def _click_row(_):
            # The results list can refresh between finding the row and clicking it
            try:
                row = self.find_switch_tab_result(url_fragment)
                if row is None:
                    return False
                row.click()
                return True
            except StaleElementReferenceException:
                return False

        self.expect(_click_row)
        return self

    @BasePage.context_chrome
    def wait_for_taskbar_tab_theme(self, theme_id: str):
        """Wait until the current Taskbar Tab window has the given theme applied."""
        self.wait.until(
            lambda _: (
                self.get_element("taskbar-tab-window-root").get_attribute(
                    "theme-effective-id"
                )
                == theme_id
            )
        )
        return self

    @BasePage.context_chrome
    def wait_for_taskbar_tab_window(self):
        """
        Wait for the Taskbar Tab window and switch to it. The moved tab keeps its
        handle, so the driver stays on the discarded window until re-switched.
        """

        def _switch(_):
            for handle in self.driver.window_handles:
                try:
                    self.driver.switch_to.window(handle)
                    if self.get_elements("taskbar-tab-window-root"):
                        return True
                except NoSuchWindowException:
                    # The original window closes while the tab moves
                    continue
            return False

        self.wait.until(_switch)
        return self

    @BasePage.context_chrome
    def click_on_clipboard_suggestion(self) -> None:
        """
        Click the 'Visit from clipboard' suggestion in the URL bar.
        Requires:
          - browser.urlbar.clipboard.featureGate = true
          - Clipboard suggestion already visible
        """
        row = self.wait.until(lambda d: self.get_element("clipboard-suggestion"))
        row.click()

    @BasePage.context_chrome
    def search(self, term: str, mode=None) -> BasePage:
        """
        Search using the Awesome Bar, optionally setting the search mode first. Returns self.

        Attributes
        ----------

        term : str
            The search term

        mode : str | None
            If set, the name or keystroke shortcut of the search mode
        """
        if mode:
            self.set_search_mode_via_awesome_bar(mode).type_in_awesome_bar(
                term + Keys.ENTER
            )
        else:
            self.type_in_awesome_bar(term + Keys.ENTER)
        return self

    @BasePage.context_chrome
    def search_in_new_tab_via_keyboard(self, term: str) -> BasePage:
        """
        Type a search term in the Awesome Bar and submit it with the Alt+Shift+Enter keyboard
        shortcut, which opens the SERP in a *new* tab. Returns self.

        Argument:
            term: The search term
        """
        self.set_awesome_bar()
        self.awesome_bar.click()
        self.awesome_bar.send_keys(term)
        self.actions.key_down(Keys.ALT).key_down(Keys.SHIFT).send_keys(
            Keys.ENTER
        ).key_up(Keys.SHIFT).key_up(Keys.ALT).perform()
        return self

    @BasePage.context_chrome
    def set_search_bar(self) -> BasePage:
        """Set the search_bar attribute of the Navigation object"""
        self.search_bar = self.get_element("searchbar-input")
        return self

    @BasePage.context_chrome
    def clear_search_bar(self) -> BasePage:
        """Clear the legacy search bar."""
        self.set_search_bar()
        self.search_bar.clear()
        return self

    @BasePage.context_chrome
    def get_search_bar_text(self) -> str:
        """Get the text in the search bar."""
        return self.get_element("searchbar-input").get_attribute("value")

    @BasePage.context_chrome
    def search_bar_search(self, term: str) -> BasePage:
        """Search using either the new or legacy toolbar Search Bar.

        Parameters
        ----------
        term : str
            The search term.
        """
        if self.get_elements("searchbar-new-container"):
            input_component = "searchbar-input"
        else:
            input_component = "searchbar-input-legacy"

        search_input = self.get_element(input_component)
        search_input.click()
        search_input.clear()
        search_input.send_keys(term + Keys.ENTER)
        return self

    @BasePage.context_chrome
    def get_searchbar_suggestion_titles(self) -> list[str]:
        """Return titles of search bar suggestions."""
        elements = self.get_elements("searchbar-suggestion-titles")
        return [
            (el.text or el.get_attribute("textContent") or "").strip()
            for el in elements
        ]

    @BasePage.context_chrome
    def get_searchbar_history_suggestion_titles(self) -> list[str]:
        """Return titles of search bar suggestions that have the history icon."""
        elements = self.get_elements("searchbar-history-suggestions")
        return [
            (el.text or el.get_attribute("textContent") or "").strip()
            for el in elements
        ]

    def _wait_for_searchbar_terms(
        self,
        getter,
        expected_terms: list[str],
        description: str,
        timeout: int = 15,
    ) -> list[str]:
        def _condition(_):
            try:
                values = getter()
            except StaleElementReferenceException:
                return False

            if values and all(
                any(term in value for value in values) for term in expected_terms
            ):
                return values

            return False

        try:
            return WebDriverWait(self.driver, timeout).until(_condition)
        except TimeoutException:
            try:
                values = getter()
            except StaleElementReferenceException:
                values = []

            missing = [
                term
                for term in expected_terms
                if not any(term in value for value in values)
            ]

            raise TimeoutException(
                f"Not all expected {description} were found. "
                f"Missing: {missing}. "
                f"Found: {values}"
            ) from None

    def expect_searchbar_suggestion_titles(
        self,
        expected_terms: list[str],
        timeout: int = 15,
    ) -> list[str]:
        """Wait until all expected terms appear in search bar suggestion titles."""
        return self._wait_for_searchbar_terms(
            self.get_searchbar_suggestion_titles,
            expected_terms,
            "suggestion titles",
            timeout,
        )

    def expect_searchbar_history_suggestion_titles(
        self,
        expected_terms: list[str],
        timeout: int = 15,
    ) -> list[str]:
        """Wait until all expected terms appear in search bar history suggestions."""
        return self._wait_for_searchbar_terms(
            self.get_searchbar_history_suggestion_titles,
            expected_terms,
            "history suggestions",
            timeout,
        )

    @BasePage.context_chrome
    def search_bar_select_suggestion(self, term: str) -> BasePage:
        """Type in the search bar and submit an actual search suggestion.

        Row 0 is the heuristic ("search for <term>"), which submits as search_enter;
        selecting a lower row is what records search_suggestion.
        """
        self.search_bar = self.get_element("searchbar-input")
        self.search_bar.click()
        self.search_bar.send_keys(term)
        # Longer wait: remote suggestions arrive slower under parallel (xdist) runs.
        self.custom_wait(timeout=30).until(
            lambda _: len(self.get_elements("searchbar-suggestions")) > 1
        )
        self.get_elements("searchbar-suggestions")[1].click()
        return self

    @BasePage.context_chrome
    def search_bar_open_engine_search_form(self, engine: str) -> BasePage:
        """Open the search bar engine switcher (USB) and Shift+click an engine to load its search form.

        The search bar stays empty so Shift+click loads the engine's homepage (search form)
        rather than running a search.
        """
        self.click_on("legacy-searchmode-switcher")
        self.element_visible("search-mode-switcher-option", labels=[engine])
        option = self.get_element("search-mode-switcher-option", labels=[engine])
        self.actions.key_down(Keys.SHIFT).click(option).key_up(Keys.SHIFT).perform()
        return self

    @BasePage.context_chrome
    def shift_click_search_bar_suggestion(self) -> BasePage:
        """Shift+click the first search suggestion in the search bar."""
        self.search_bar_has_suggestions()
        suggestion = self.get_element("searchbar-external-suggestion-row")
        self.actions.key_down(Keys.SHIFT).click(suggestion).key_up(Keys.SHIFT).perform()
        return self

    def _middle_click(self, element: WebElement) -> BasePage:
        """Middle-click an element (pointer button 1 is the middle button)."""
        self.actions.move_to_element(element).perform()
        self.actions.w3c_actions.pointer_action.pointer_down(1)
        self.actions.w3c_actions.pointer_action.pointer_up(1)
        self.actions.perform()
        return self

    @BasePage.context_chrome
    def middle_click_search_bar_suggestion(self) -> BasePage:
        """Middle-click the first search suggestion in the search bar."""
        self.search_bar_has_suggestions()
        self._middle_click(self.get_element("searchbar-external-suggestion-row"))
        return self

    @BasePage.context_chrome
    def search_bar_middle_click_engine(self, engine: str) -> BasePage:
        """Open the search bar engine list (USB) and middle-click an engine."""
        self.click_on("legacy-searchmode-switcher")
        self.element_visible("search-mode-switcher-option", labels=[engine])
        option = self.get_element("search-mode-switcher-option", labels=[engine])
        self._middle_click(option)
        return self

    @BasePage.context_chrome
    def type_in_search_bar(self, term: str) -> BasePage:
        """
        Type in search bar without hitting enter
        Argument:
            term: The search term
        """
        self.search_bar = self.get_element("searchbar-input")
        self.search_bar.click()
        self.search_bar.send_keys(term)
        return self

    @BasePage.context_chrome
    def verify_search_bar_is_focused(self):
        """
        Verify the toolbar Search Bar is focused.

        Note: In Firefox chrome context, WebDriver's active element APIs (e.g. switch_to.active_element) are not
        supported, and focus state is not reliably exposed via a stable DOM attribute that we can assert with a CSS
        selector. We therefore use a small JS check against ownerDocument.activeElement to reliably confirm the input
        is the focused element in the chrome document.Verify the search bar is focused by checking if it's the active
        element."""
        search_input = self.get_element("searchbar-input")
        self.wait.until(
            lambda d: d.execute_script(
                "return arguments[0].ownerDocument.activeElement === arguments[0]",
                search_input,
            )
        )

    def open_awesome_bar_settings(self):
        """Open search settings from the awesome bar"""
        self.click_on("search-settings")
        return self

    @BasePage.context_chrome
    def click_on_legacy_search_settings_button(self) -> BasePage:
        self.click_on("legacy-searchmode-switcher")
        self.element_visible("legacy-searchbar-search-settings")
        self.js_click_on("legacy-searchbar-search-settings")
        return self

    @BasePage.context_chrome
    def click_in_awesome_bar(self) -> BasePage:
        self.set_awesome_bar()
        self.awesome_bar.click()
        return self

    @BasePage.context_chrome
    def click_search_mode_switcher(self) -> BasePage:
        """Open the Unified Search Button (USB) popup.

        The switcher is a toolbar button that toggles the search-mode
        panel-list. When clicked right after typing in the urlbar, the first
        click is occasionally swallowed while the urlbar is still settling, so
        the popup never opens and callers time out waiting for an engine
        option. Re-click until the popup is actually open, checking its state
        first each poll so an already-open popup is never toggled shut.
        """
        self.element_visible("searchmode-switcher")

        def _popup_open() -> bool:
            popups = self.get_elements("legacy-searchbar-switcher-popup")
            return bool(popups) and popups[0].is_displayed()

        def _open_popup(_) -> bool:
            if _popup_open():
                return True
            self.click_on("searchmode-switcher")
            return _popup_open()

        self.expect(_open_popup)
        return self

    @BasePage.context_chrome
    def set_search_mode(self, search_mode: str, local=False) -> BasePage:
        """
        set new search location

        Parameter:
            search_mode (str): search mode to be selected
        """
        self.click_search_mode_switcher()

        # The switcher popup is a <menupopup> whose engine entries are <menuitem>s that
        # populate asynchronously. Wait for the target option itself to be clickable
        # (this is the "menu fully rendered" gate), then JS-click it — a native click
        # raises "cannot scroll into view" for menuitems.
        if local:
            self.element_clickable(
                "search-mode-local-option", labels=[search_mode.lower()]
            )
            self.js_click_on("search-mode-local-option", labels=[search_mode.lower()])
        else:
            self.element_clickable("search-mode-switcher-option", labels=[search_mode])
            self.js_click_on("search-mode-switcher-option", labels=[search_mode])
        return self

    @BasePage.context_chrome
    def add_search_mode(self, search_mode: str) -> BasePage:
        """
        add new search location

        Parameter:
            search_mode (str): search mode to be selected
        """
        self.click_search_mode_switcher()
        # Wait for the target add-engine menuitem itself (the popup renders its
        # items asynchronously), then JS-click it.
        self.element_clickable("search-mode-add-option", labels=[search_mode])
        self.js_click_on("search-mode-add-option", labels=[search_mode])
        return self

    @BasePage.context_chrome
    def context_click_in_awesome_bar(self) -> BasePage:
        self.set_awesome_bar()
        actions = ActionChains(self.driver)
        actions.context_click(self.awesome_bar).perform()
        return self

    @BasePage.context_content
    def open_page_context_menu(self):
        """Right-click the page body to open the content area context menu."""
        body = self.driver.find_element(By.TAG_NAME, "body")
        ActionChains(self.driver).context_click(body).perform()
        return self

    @BasePage.context_chrome
    def get_download_button(self) -> WebElement:
        """
        Gets the download button WebElement
        """
        downloads_button = self.get_element("downloads-button")
        return downloads_button

    @BasePage.context_chrome
    def click_download_button(self) -> BasePage:
        self.get_download_button().click()
        return self

    @BasePage.context_chrome
    def wait_for_download_animation_finish(self) -> BasePage:
        """Waits for the download button to finish playing the animation"""
        try:
            downloads_button = self.get_download_button()
            self.wait.until(
                lambda _: downloads_button.get_attribute("notification") == "finish"
            )
        except TimeoutException:
            logging.warning("Animation did not finish or did not play.")
        return self

    def search_and_check_if_suggestions_are_present(
        self, text, search_mode: str = "awesome", min_suggestions=1
    ):
        """
        Search in the given address bar and check if suggestions are present.

        Args:
            text (str): Text to search for in the suggestions.
            search_mode(str): Search mode to use. Can be 'awesome' or 'search'. Defaults to 'awesome'.
            min_suggestions (int): Minimum number of suggestions to collect.

        Raises:
            TimeoutException: If the required number of suggestions does not appear.
        """
        if search_mode == "awesome":
            self.clear_awesome_bar()
            self.type_in_awesome_bar(text)
            self.element_attribute_is("awesome-bar", "value", text)
            return self.awesome_bar_has_suggestions(min_suggestions)
        elif search_mode == "search":
            self.clear_search_bar()
            self.type_in_search_bar(text)
            self.element_attribute_is("searchbar-input", "value", text)
            return self.search_bar_has_suggestions(min_suggestions)
        else:
            raise ValueError("search_mode must be either 'awesome' or 'search'")

    @BasePage.context_chrome
    def awesome_bar_has_suggestions(self, min_suggestions: int = 1) -> bool:
        """Wait for enough external suggestions or raise TimeoutException."""
        self.wait.until(
            lambda _: (
                self._visible_suggestion_count("search-engine-suggestion-row")
                >= min_suggestions
            )
        )
        return True

    def verify_no_external_suggestions(
        self,
        text: str | None = None,
        search_mode: str = "awesome",
    ) -> bool:
        """Wait until external search suggestions remain absent."""
        if search_mode == "awesome":
            if text is not None:
                self.clear_awesome_bar()
                self.type_in_awesome_bar(text)
                self.element_attribute_is("awesome-bar", "value", text)
            element_name = "search-engine-suggestion-row"
        elif search_mode == "search":
            if text is not None:
                self.clear_search_bar()
                self.type_in_search_bar(text)
                self.element_attribute_is("searchbar-input", "value", text)
            element_name = "searchbar-external-suggestion-row"
        else:
            raise ValueError("search_mode must be either 'awesome' or 'search'")

        self._wait_for_no_visible_suggestions(element_name)
        return True

    @BasePage.context_chrome
    def search_bar_has_suggestions(self, min_suggestions: int = 1) -> bool:
        """Wait for enough external suggestions or raise TimeoutException."""
        self.wait.until(
            lambda _: (
                self._visible_suggestion_count("searchbar-external-suggestion-row")
                >= min_suggestions
            )
        )
        return True

    def _visible_suggestion_count(self, element_name: str) -> int:
        """Return the number of currently visible rows for a suggestion selector."""
        selector = self.elements[element_name]["selectorData"]
        return self.driver.execute_script(
            """
            return Array.from(document.querySelectorAll(arguments[0])).filter(
                element => element.getClientRects().length > 0
            ).length;
            """,
            selector,
        )

    @BasePage.context_chrome
    def _wait_for_no_visible_suggestions(
        self, element_name: str, stable_checks: int = 3
    ) -> BasePage:
        """Wait until no matching suggestions are visible for consecutive polls."""
        consecutive_empty_checks = 0

        def suggestions_remain_absent(_):
            nonlocal consecutive_empty_checks

            if self._visible_suggestion_count(element_name) == 0:
                consecutive_empty_checks += 1
            else:
                consecutive_empty_checks = 0

            return consecutive_empty_checks >= stable_checks

        self.wait.until(suggestions_remain_absent)
        return self

    def wait_for_suggestions_present(self, at_least: int = 1):
        """Wait until the suggestion list has at least one visible item."""
        self.set_chrome_context()
        self.expect(lambda _: len(self.get_elements("suggestion-titles")) >= at_least)
        return self

    @BasePage.context_chrome
    def wait_for_suggestions_complete(self, search_text: str) -> BasePage:
        """
        Wait for the providers to finish the requested URL bar query.
        Visible rows can belong to the previous query; await Firefox's completion signal.
        """
        self.expect(
            lambda _: self.driver.execute_async_script(
                """
                const expected = arguments[0];
                const done = arguments[arguments.length - 1];
                gURLBar.lastQueryContextPromise.then(
                    context => done(context?.searchString === expected),
                    () => done(false)
                );
                """,
                search_text,
            )
        )
        return self

    def wait_for_suggestions_absent(self):
        """Wait for the suggestions list to disappear (for non-general engines)."""
        self.set_chrome_context()
        self.element_not_visible("suggestion-titles")
        return self

    def assert_search_mode_chip_visible(self):
        """Ensure the search mode indicator (chip) is visible on the left."""
        self.set_chrome_context()
        self.get_element("search-mode-span")
        return self

    @BasePage.context_chrome
    def verify_search_mode_is_visible(self, search_mode: str) -> BasePage:
        """Verify the selected or default engine on the URL bar switcher."""
        self.element_visible("searchmode-switcher-button")
        self.element_attribute_contains(
            "searchmode-switcher-button", "aria-label", search_mode
        )
        return self

    @BasePage.context_chrome
    def verify_search_mode_is_not_visible(self, search_mode: str) -> BasePage:
        """Ensure the search mode is cleared from URLbar"""
        self.element_visible("searchmode-switcher-button")

        def engine_changed(_):
            label = self.get_element("searchmode-switcher-button").get_attribute(
                "aria-label"
            )
            return bool(label) and search_mode not in label

        self.expect(engine_changed)
        return self

    @BasePage.context_chrome
    def verify_search_mode_label(self, engine_name: str):
        """Verify that the search mode chicklet displays the correct engine."""
        chicklet = self.get_element("search-mode-chicklet")
        chip_text = (
            chicklet.text or chicklet.get_attribute("aria-label") or ""
        ).lower()
        assert engine_name.lower() in chip_text, (
            f"Expected search mode engine '{engine_name}', got '{chip_text}'"
        )
        return self

    @BasePage.context_chrome
    def verify_plain_text_in_input_awesome_bar(self, expected_text: str):
        """Verify the awesomebar input contains the exact literal text."""
        input_el = self.get_element("awesome-bar")
        value = input_el.get_attribute("value")
        assert value == expected_text, (
            f"Expected input '{expected_text}', got '{value}'"
        )
        return self

    def click_first_suggestion_row(self):
        """
        Clicks the first visible suggestion row in the list, using robust scrolling and fallback.
        """
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.by import By

        self.set_chrome_context()
        driver = self.driver

        try:
            # Prefer Firefox Suggest row if present
            row = self.get_element("firefox-suggest")
        except Exception:
            titles = self.get_elements("suggestion-titles")
            assert titles, "No visible suggestion items found."
            target = next((t for t in titles if t.is_displayed()), titles[0])
            try:
                row = target.find_element(
                    By.XPATH, "ancestor::*[contains(@class,'urlbarView-row')][1]"
                )
            except Exception:
                row = target

        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", row)
        try:
            ActionChains(driver).move_to_element(row).click().perform()
        except Exception:
            driver.execute_script("arguments[0].click();", row)

        return self

    @BasePage.context_chrome
    def click_file_download_warning_panel(self) -> BasePage:
        """exit file download warning panel if present"""

        def _get_warning_button(d):
            matches = self.get_elements("file-download-warning-button")
            if not matches:
                return False
            if matches[0].is_displayed():
                return True
            return False

        try:
            self.custom_wait(timeout=3, poll_frequency=0.25).until(_get_warning_button)
        except TimeoutException:
            return self
        self.element_clickable("file-download-warning-button")
        self.click_on("file-download-warning-button")
        return self

    def wait_for_item_to_download(self, filename: str) -> BasePage:
        """
        Check the downloads tool in the toolbar to wait for a given file to download
        """
        original_timeout = self.driver.timeouts.implicit_wait
        try:
            # Whatever our timeout, we want to lengthen it because downloads
            self.driver.implicitly_wait(original_timeout * 2)
            self.element_visible("downloads-item-by-file", labels=[filename])
            self.expect_not(
                EC.element_attribute_to_include(
                    self.get_selector("downloads-button"), "animate"
                )
            )
            with self.driver.context(self.context_id):
                self.driver.execute_script(
                    "arguments[0].setAttribute('hidden', true)",
                    self.get_element("downloads-button"),
                )
        finally:
            self.driver.implicitly_wait(original_timeout)
        return self

    @BasePage.context_chrome
    def verify_download_name(self, expected_pattern: str) -> BasePage:
        """
        Verify download name matches expected pattern.
        Argument:
            expected_pattern: Regex pattern to match against download name
        """
        download_name = self.get_element("download-target-element")
        download_value = download_name.get_attribute("value")
        assert re.match(expected_pattern, download_value), (
            f"The download name is incorrect: {download_value}"
        )
        return self

    @BasePage.context_chrome
    def wait_for_download_completion(self) -> BasePage:
        """Wait until the most recent download reaches 100% progress."""

        def _download_complete(_):
            try:
                element = self.get_element("download-progress-element")
                return element.get_attribute("value") == "100"
            except StaleElementReferenceException:
                return False

        self.wait.until(_download_complete)
        return self

    @BasePage.context_chrome
    def refresh_page(self) -> BasePage:
        """
        Refreshes the current page by clicking the refresh button in the browser.
        """

        self.get_element("refresh-button").click()
        self.wait_for_page_to_load()
        return self

    @BasePage.context_chrome
    def hard_reload_with_key_combo(self) -> BasePage:
        """
        Use Cmd/Ctrl + Shift + R to hard reload the page and overide cache.
        """
        if self.sys_platform() == "Darwin":
            mod_key = Keys.COMMAND
        else:
            mod_key = Keys.CONTROL
        self.perform_key_combo(mod_key, Keys.SHIFT, "r")
        return self

    def handle_permission_prompt(
        self, button_type="primary", remember_this_decision=False
    ):
        """
        Answer a permission doorhanger (geolocation, camera, microphone, ...) by
        clicking either the 'Allow' or the 'Block' button, and wait for it to close.
        """
        button_selector = f"popup-notification-{button_type}-button"
        self.element_clickable(button_selector)
        if remember_this_decision:
            self.click_on("checkbox-remember-this-decision")
        self.js_click_on(button_selector)
        self.element_not_visible("popup-notification")
        return self

    def handle_geolocation_prompt(
        self, button_type="primary", remember_this_decision=False
    ):
        """
        Handles geolocation prompt by clicking either the 'Allow' or 'Block' button based on the button_type provided
        """
        return self.handle_permission_prompt(button_type, remember_this_decision)

    def open_searchmode_switcher_settings(self):
        """Open search settings from searchmode switcher in awesome bar"""
        self.click_on("searchmode-switcher")
        self.element_visible("search-mode-switcher-prefs")
        self.js_click_on("search-mode-switcher-prefs")
        self.switch_to_new_tab()
        return self

    @BasePage.context_chrome
    def select_element_in_nav(self, element: str) -> BasePage:
        self.get_element(element).click()
        return self

    @BasePage.context_chrome
    def open_forget_panel(self) -> BasePage:
        """Open the Forget Panel by clicking the Forget button in the toolbar."""
        self.get_element("forget-button").click()
        return self

    @BasePage.context_chrome
    def legacy_search_engine_matches(self, engine: str):
        """Test the displayed engine name from the legacy search bar."""
        self.element_attribute_contains("searchmode-switcher", "data-l10n-args", engine)

    # Bookmark

    @BasePage.context_chrome
    def add_bookmark_via_star_icon(self) -> BasePage:
        """
        Bookmark a site via star button and click save on the bookmark panel
        """
        self.click_on("star-button")
        self.panel_ui.js_click_on("save-bookmark-button")
        return self

    @BasePage.context_chrome
    def verify_star_button_is_blue(self) -> BasePage:
        """
        Verifies that the star button is blue (indicating a bookmarked page)
        """
        self.element_visible("blue-star-button")
        return self

    @BasePage.context_chrome
    def bookmark_page_in_other_bookmarks(self) -> BasePage:
        """
        Bookmark the current page in the Other Bookmarks folder via the star icon in the address bar.
        """
        self.click_on("star-button")
        self.panel_ui.click_on("bookmarks-type-dropdown")
        self.panel_ui.click_on("bookmarks-type-dropdown-other")
        self.panel_ui.js_click_on("save-bookmark-button")
        return self

    @BasePage.context_chrome
    def add_bookmark_via_toolbar_other_bookmark_context_menu(
        self, bookmark_data: Bookmark, ba: BrowserActions, save: bool = True
    ) -> BasePage:
        """
        Add a bookmark via the toolbar's Other Bookmarks context menu.

        Arguments:
        bookmark_data : A Bookmark object containing the bookmark details to be added (name, url, tags, keyword)
        ba : BrowserActions utility
        """
        iframe = self.get_element("bookmark-iframe")
        ba.switch_to_iframe_context(iframe)
        # fill name
        self.actions.send_keys(bookmark_data.name).perform()
        self.actions.send_keys(Keys.TAB).perform()
        # fill url
        self.actions.send_keys(bookmark_data.url + Keys.TAB).perform()
        # fill tags
        self.actions.send_keys(bookmark_data.tags).perform()
        self.actions.send_keys(Keys.TAB).perform()
        self.actions.send_keys(Keys.TAB).perform()
        # fill keywords
        self.actions.send_keys(bookmark_data.keyword).perform()
        # only save if requested
        if save:
            self.actions.send_keys(Keys.ENTER).perform()
        return self

    @BasePage.context_chrome
    def toggle_bookmarks_toolbar_with_key_combo(self) -> BasePage:
        """
        Use Cmd/Ctrl + B to open the Print Preview, wait for load
        """
        if self.sys_platform() == "Darwin":
            mod_key = Keys.COMMAND
        else:
            mod_key = Keys.CONTROL
        self.perform_key_combo(mod_key, Keys.SHIFT, "b")
        return self

    @BasePage.context_chrome
    def confirm_bookmark_exists(self, match_string: str) -> BasePage:
        """
        For a given string, return self if it exists in the label of a bookmark, else assert False.
        """

        bookmarks = self.get_elements("bookmark-in-bar")
        logging.info(f"Found {len(bookmarks)} bookmarks.")
        for el in bookmarks:
            logging.info(el.get_attribute("label"))

        matches_short_string = any(
            [match_string in el.get_attribute("label") for el in bookmarks]
        )
        matches_long_string = any(
            [el.get_attribute("label") in match_string for el in bookmarks]
        )
        assert matches_short_string or matches_long_string
        return self

    @BasePage.context_chrome
    def _open_other_bookmarks_popup(self) -> BasePage:
        """
        Open the Other Bookmarks folder popup from the toolbar.
        """

        # The folder button ignores clicks for a moment after it first appears
        def _popup_opened(_):
            if self.fetch("other-bookmarks-popup").get_property("state") == "closed":
                self.click_on("other-bookmarks-toolbar")
            return self.fetch("other-bookmarks-popup").get_property("state") == "open"

        self.expect(_popup_opened)
        return self

    @BasePage.context_chrome
    def open_add_bookmark_via_toolbar_other_bookmarks_context_menu(self) -> BasePage:
        """
        Open the context menu for Other Bookmarks in the toolbar and select Add Bookmark option.
        """
        self._open_other_bookmarks_popup()
        self.context_click("other-bookmarks-popup")
        self.context_menu.click_on("context-menu-add-bookmark")
        self.context_menu.hide_popup_by_child_node("context-menu-add-bookmark")
        self.hide_popup("OtherBookmarksPopup")
        return self

    @BasePage.context_chrome
    def delete_bookmark_from_other_bookmarks_via_context_menu(
        self, bookmark_name: str
    ) -> BasePage:
        """
        Deletes a bookmark from Other Bookmarks via context menu.

        Argument:
        bookmark_name: The display name of the bookmark to delete
        """
        self._open_other_bookmarks_popup()
        self.panel_ui.context_click("other-bookmarks-by-title", labels=[bookmark_name])
        self.context_menu.click_and_hide_menu("context-menu-delete-page")
        return self

    @BasePage.context_chrome
    def delete_panel_menu_item_by_title(self, item_title: str) -> BasePage:
        """
        Delete a panel menu item (bookmark or history entry) via context menu.

        This method works for both bookmarks and history items in the panel menu (hamburger menu),
        as Firefox uses the same UI structure for both. The caller should ensure the appropriate
        panel menu is open (e.g., History menu or Bookmarks menu) before calling this method.

        Argument:
            item_title: The display name/title of the item to delete (works for both bookmarks and history entries)
        """
        self.panel_ui.context_click("panel-menu-item-by-title", labels=[item_title])
        self.context_menu.click_and_hide_menu("context-menu-delete-page")
        self.panel_ui.element_not_visible("panel-main-view")
        return self

    @BasePage.context_chrome
    def verify_bookmark_exists_in_toolbar_other_bookmarks_folder(
        self, bookmark_name: str
    ) -> BasePage:
        """
        Verify bookmark exists in Other Bookmarks folder from toolbar

        Argument:
        bookmark_name : The exact name/title of the bookmark to search for in the Other Bookmarks folder.
        """
        self._open_other_bookmarks_popup()
        self.panel_ui.element_visible(
            "other-bookmarks-by-title", labels=[bookmark_name]
        )
        return self

    @BasePage.context_chrome
    def verify_bookmark_exists_in_bookmarks_toolbar(
        self, bookmark_name: str
    ) -> BasePage:
        """
        Verify bookmark exists in the bookmarks toolbar
        """
        self.panel_ui.element_visible(
            "panel-menu-item-by-title", labels=[bookmark_name]
        )
        return self

    @BasePage.context_chrome
    def verify_bookmark_does_not_exist_in_toolbar_other_bookmarks_folder(
        self, bookmark_name: str
    ) -> BasePage:
        """
        Verify bookmark does not exist in Other Bookmarks folder from toolbar

        Argument:
        bookmark_name : The exact name/title of the bookmark to search for in the Other Bookmarks folder.
        """
        self._open_other_bookmarks_popup()
        self.panel_ui.element_not_visible(
            "other-bookmarks-by-title", labels=[bookmark_name]
        )
        return self

    @BasePage.context_chrome
    def verify_bookmark_does_not_exist_in_bookmarks_toolbar(
        self, bookmark_name: str
    ) -> BasePage:
        """Verify bookmark does not exist in the bookmarks toolbar"""
        self.panel_ui.element_not_visible(
            "panel-menu-item-by-title", labels=[bookmark_name]
        )
        return self

    @BasePage.context_chrome
    def edit_bookmark_via_star_button(
        self, new_name: str, location: str, save_bookmark: True
    ) -> BasePage:
        """
        Edit bookmark details by opening the edit bookmark panel via the star button

        Arguments:
        new_name : The new name/title to assign to the bookmark
        location : The folder location where the bookmark should be saved
        action_complete:
        """
        self.click_on("star-button")
        # Wait a moment for the panel edit field to gain focus then delete the contents,
        # otherwise new_name text can be appended to the original name instead of replacing it
        time.sleep(0.5)
        self.panel_ui.get_element("edit-bookmark-panel").send_keys(
            Keys.DELETE + new_name
        )
        if location == "Other Bookmarks":
            self.panel_ui.click_on("bookmark-location")
            self.panel_ui.click_on("other-bookmarks")
        elif location == "Bookmarks Toolbar":
            self.panel_ui.click_on("bookmark-location")
            self.panel_ui.click_on("bookmarks-toolbar")
        if not save_bookmark:
            return self
        else:
            self.panel_ui.js_click_on("save-bookmark-button")
            return self

    @BasePage.context_chrome
    def toggle_show_editor_when_saving(self) -> BasePage:
        """
        Toggle the show editor checkbox
        """
        self.click_on("star-button")
        self.panel_ui.click_on("show-editor-when-saving-checkbox")
        self.panel_ui.js_click_on("save-bookmark-button")
        return self

    @BasePage.context_chrome
    def verify_edit_bookmark_panel_not_visible_after_navigation(self) -> BasePage:
        """
        Navigate to new URL and verify that edit bookmark panel is not visible when clicking star
        Uses the exact same pattern as the working test
        """
        self.click_on("star-button")
        self.panel_ui.element_not_visible("show-editor-when-saving-checkbox")
        return self

    @BasePage.context_chrome
    def open_bookmark_from_toolbar(self, bookmark_title: str) -> BasePage:
        """
        Clicks a bookmark on the bookmark toolbar to open it in the current tab

        Argument:
            bookmark_title: The title of the bookmark to open
        """
        self.panel_ui.element_clickable(
            "panel-menu-item-by-title", labels=[bookmark_title]
        )
        self.panel_ui.click_on("panel-menu-item-by-title", labels=[bookmark_title])
        return self

    @BasePage.context_chrome
    def open_bookmark_in_new_tab_via_context_menu(
        self, bookmark_title: str
    ) -> BasePage:
        """
        Right-click bookmark and opens it in a new tab via context menu

        Argument:
            bookmark_title: The title of the bookmark to open
        """
        # Right-click the bookmark and open it in new tabe via context menu item
        self.panel_ui.element_clickable(
            "panel-menu-item-by-title", labels=[bookmark_title]
        )
        self.panel_ui.context_click("panel-menu-item-by-title", labels=[bookmark_title])
        self.context_menu.click_on("context-menu-toolbar-open-in-new-tab")

        return self

    @BasePage.context_chrome
    def open_bookmark_in_new_window_via_context_menu(
        self, bookmark_title: str
    ) -> BasePage:
        """
        Right-click bookmark and opens it in a new window via context menu

        Argument:
            bookmark_title: The title of the bookmark to open
        """
        self.panel_ui.element_clickable(
            "panel-menu-item-by-title", labels=[bookmark_title]
        )
        self.panel_ui.context_click("panel-menu-item-by-title", labels=[bookmark_title])
        self.context_menu.click_on("context-menu-toolbar-open-in-new-window")
        return self

    @BasePage.context_chrome
    def open_bookmark_in_new_private_window_via_context_menu(
        self, bookmark_title: str
    ) -> BasePage:
        """
        Right-clicks bookmark and opens it in a new private window via context menu

        Argument:
            bookmark_title: The title of the bookmark to open
        """
        self.panel_ui.element_clickable(
            "panel-menu-item-by-title", labels=[bookmark_title]
        )
        self.panel_ui.context_click("panel-menu-item-by-title", labels=[bookmark_title])
        self.context_menu.click_on("context-menu-toolbar-open-in-new-private-window")
        return self

    @BasePage.context_chrome
    def open_all_bookmarks_via_context_menu(self) -> BasePage:
        """
        Right-clicks on bookmarks toolbar and opens all bookmarks via context menu
        """
        self.context_click("bookmarks-toolbar")
        self.context_menu.click_on("context-menu-toolbar-open-all-bookmarks")
        return self

    @BasePage.context_chrome
    def expect_bookmarks_toolbar_visibility(self, expected: bool) -> None:
        """
        Assert the visibility state of the Bookmarks Toolbar.

        Argument:
        expected (bool):
            If True, asserts that the toolbar is visible (collapsed="false").
            If False, asserts that the toolbar is hidden (collapsed="true")
        """

        expected_value = "false" if expected else "true"
        self.element_attribute_contains(
            self.bookmarks_toolbar, "collapsed", expected_value
        )

    #
    def set_site_autoplay_permission(
        self,
        settings: Literal["allow-audio-video", "block-audio-video", "allow-audio-only"],
    ) -> BasePage:
        """
        Open the Site audio-video permission panel and set a specific autoplay setting.

        Arguments:
            settings: "allow-audio-video" → Allow Audio and Video, "block-audio-video" → Block Audio and Video,
            "allow-audio-only" → Allow Audio but block Video
        """
        self.click_on("autoplay-icon-blocked")

        if settings == "allow-audio-video":
            self.element_clickable("permission-popup-audio-blocked")
            self.click_on("permission-popup-audio-blocked")
            self.click_and_hide_menu("allow-audio-video-menuitem")

        elif settings == "block-audio-video":
            self.element_clickable("permission-popup-audio-video-allowed")
            self.click_and_hide_menu("block-audio-video-menuitem")

        elif settings == "allow-audio-only":
            self.element_clickable("permission-popup-audio-video-allowed")
            self.click_and_hide_menu("allow-audio-only-menuitem")
        return self

    def verify_autoplay_state(self, expected: Literal["allow", "block"]) -> None:
        """Verify the current state of the autoplay permission panel and icon.
        Arguments:
            expected: "allow" → Allow Audio and Video, "block" → Block Audio and Video
        """
        if expected == "allow":
            self.element_visible("permission-popup-audio-video-allowed")
            self.element_not_visible("autoplay-icon-blocked")
        else:
            self.element_visible("permission-popup-audio-video-blocked")
            self.element_visible("autoplay-icon-blocked")

    @BasePage.context_chrome
    def expect_autoplay_blocked_icon(self, visible: bool = True) -> BasePage:
        """
        Wait for the autoplay blocked icon in the URL bar to be visible/hidden.
        Argument:
            visible: True to expect icon visible, False to expect hidden
        """
        self.element_visible("autoplay-blocked-icon", labels=[str(visible).lower()])
        return self

    @BasePage.context_chrome
    def get_status_panel_url(self) -> str:
        """
        Gets the URL displayed in the status panel at the bottom left of the browser.
        """
        self.element_visible("status-panel-label")
        status_label = self.get_element("status-panel-label")
        url = status_label.get_attribute("value")
        return url

    def verify_status_panel_url(self, expected_url: str):
        """
        Verify that the browser status panel (browser's bottom-left) contains the expected URL.
        Argument:
            expected_url: The expected URL substring to be found in the status panel
        """
        actual_url = self.get_status_panel_url()
        assert expected_url in actual_url, (
            f"Expected '{expected_url}' in status panel URL, got '{actual_url}'"
        )

    @BasePage.context_content
    def verify_domain(self, expected_domain: str) -> None:
        """
        Verify that the current URL's domain matches the expected domain using urlparse.
        This explicitly checks the domain (netloc) rather than just a substring match.
        Uses content context to get the actual page URL.

        Argument:
            expected_domain: The expected domain (e.g., "wikipedia.org", "google.com")
        """

        def _domain_matches(_):
            parsed = urlparse(self.driver.current_url)
            return expected_domain in parsed.netloc

        self.custom_wait(timeout=15).until(_domain_matches)
        parsed_url = urlparse(self.driver.current_url)
        assert expected_domain in parsed_url.netloc, (
            f"Expected '{expected_domain}' domain, got '{parsed_url.netloc}'"
        )

    @BasePage.context_chrome
    def verify_https_hidden_in_address_bar(self) -> None:
        """
        Wait until the HTTPS prefix is hidden in the address bar display.
        """
        self.wait.until(
            lambda d: (
                "https" not in self.get_element("awesome-bar").get_attribute("value")
            )
        )

    @BasePage.context_chrome
    def verify_address_bar_value_prefix(self, prefix: str) -> None:
        """
        Wait until the value in the address bar starts with the given prefix.

        Args:
            prefix (str): Expected starting string (e.g., "https://").
        """
        self.wait.until(
            lambda d: (
                self.get_element("awesome-bar")
                .get_attribute("value")
                .startswith(prefix)
            )
        )

    @BasePage.context_chrome
    def verify_searchbar_engine_is_focused(self, engine: str) -> None:
        """
        Verify that the given search engine button is focused (has 'selected' attribute)
        using the dynamic 'searchbar-search-engine' locator.
        """
        engine_locator = self.elements["selected_searchbar-search-engine"][
            "selectorData"
        ].format(engine=engine)
        self.wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, engine_locator)),
            message=f"Expected '{engine}' search engine to be focused (selected), but it was not found or visible.",
        )

    @BasePage.context_chrome
    def wait_for_searchbar_suggestions(self) -> None:
        """Wait until the search suggestions dropdown is visible."""
        locator = self.elements["searchbar-suggestions"]["selectorData"]
        self.wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, locator)),
            message="Search suggestions did not appear in time.",
        )

    @BasePage.context_chrome
    def verify_engine_visibility_in_searchbar_suggestion(
        self,
        term: str,
        engine_name: str,
        expected_state: Literal["visible", "not_visible"],
    ):
        """
        Type into the search bar and verify if a search engine suggestion is shown or not.
        Arguments:
            term: Search term to type in the search bar.
            engine_name: The search engine to check (e.g., "DuckDuckGo").
            expected_state: Expected visibility state of the engine ("visible" or "not_visible")
        """
        self.type_in_search_bar(term)
        if expected_state == "visible":
            self.element_visible("searchbar-search-engine", labels=[engine_name])
        else:
            self.element_not_visible("searchbar-search-engine", labels=[engine_name])

    @BasePage.context_chrome
    def add_search_bar_to_toolbar(self) -> BasePage:
        """
        Add the search bar to the toolbar via customize mode.
        """

        self.panel_ui.open_panel_menu()
        self.panel_ui.navigate_to_customize_toolbar()
        self.customize.add_widget_to_toolbar("search-bar")
        return self

    @BasePage.context_chrome
    def add_search_bar_via_customizable_ui(self) -> BasePage:
        """
        Add the search bar to the toolbar without opening customize mode.
        """
        # Faster than going through Customize mode.
        self.driver.execute_script(
            "CustomizableUI.addWidgetToArea('search-container', CustomizableUI.AREA_NAVBAR);"
        )
        return self

    def verify_searchbar_suggestion_is_highlighted(self):
        """Verify that a suggestion item is highlighted in the search bar popup.

        Uses a dedicated selector (div.urlbarView-row[selected]) rather than checking
        the 'selected' attribute on the generic row selector, because fetch() returns
        the first matching element — which may not be the highlighted one.
        """
        self.element_visible("searchbar-highlighted-suggestion")

    @BasePage.context_chrome
    def press_down_until_focused(
        self, name: str, labels: list[str] | None = None, max_presses: int = 20
    ) -> BasePage:
        """Press Down until the named element has focus."""
        # Short wait per press so slow machines don't skip past the item.
        short_wait = self.custom_wait(timeout=1)
        original = self.driver.timeouts.implicit_wait
        self.driver.implicitly_wait(0)
        try:
            for _ in range(max_presses):
                try:
                    short_wait.until(lambda _: self.get_elements(name, labels=labels))
                    break
                except TimeoutException:
                    self.perform_key_combo(Keys.DOWN)
        finally:
            self.driver.implicitly_wait(original)
        self.element_visible(name, labels=labels)
        return self

    @BasePage.context_chrome
    def click_exit_button_searchmode(self) -> None:
        """
        Click the 'Exit' button in the search mode.
        Waits until the button is visible and clickable before performing the click.
        """
        # Wait until the element is visible and clickable
        self.element_visible("exit-button-searchmode")

        # Click the button
        self.click_on("exit-button-searchmode")

    @BasePage.context_chrome
    def type_and_verify(
        self,
        input_text: str,
        expected_text: str,
        timeout: float = 5.0,
        click: bool = True,  # If True: click match; else: return index
    ) -> int | bool:
        """
        Types into the awesome bar, waits for a suggestion containing `expected_text`.

        If `click=True` (default):
            - Click the matching element and return True
            - Raises if not found (test fails)

        If `click=False`:
            - Return the 0-based index of the matching element
            - Raises if not found (test fails)
        """

        # Reset + type
        self.clear_awesome_bar()
        self.type_in_awesome_bar(input_text)

        def find_match(driver):
            suggestions = self.get_all_children("results-dropdown")

            for index, s in enumerate(suggestions):
                try:
                    if expected_text in s.text:
                        return (s, index)
                except StaleElementReferenceException:
                    continue

            return False  # keep polling

        # No try/except here — failure = real failure
        element, index = self.custom_wait(timeout=timeout).until(find_match)

        if click:
            element.click()
            return True

        return index

    @BasePage.context_chrome
    def verify_no_autofill_adaptive_elements(self) -> BasePage:
        """Verify that no adaptive history autofill elements are present."""
        autofill_elements = self.get_elements("search-result-autofill-adaptive-element")
        if autofill_elements:
            logging.warning(
                f"Unexpected adaptive autofill elements found: {[el.text for el in autofill_elements]}"
            )
        assert len(autofill_elements) == 0, (
            "Adaptive history autofill suggestion was not removed after deletion."
        )
        return self

    @BasePage.context_chrome
    def expect_container_label(self, label_expected: str):
        """
        Verify the container label for user context (container tabs).
        Argument:
            label_expected: The expected label text for the user context container.
        """
        actual_label = self.get_element("tab-container-label").text
        assert actual_label == label_expected

    @BasePage.context_chrome
    def click_back_button(self) -> None:
        """
        Click the 'Back' button.
        Waits until the button is visible and clickable before performing the click.
        """
        # Wait until the element is visible and clickable
        self.expect(lambda _: self.get_element("back-button").is_displayed())

        # Click the button
        self.get_element("back-button").click()

    @BasePage.context_chrome
    def click_forward_button(self) -> None:
        """
        Click the 'Forward' button.
        Waits until the button is clickable, it is disabled without forward history.
        """
        self.element_clickable("forward-button")
        self.get_element("forward-button").click()

    @BasePage.context_chrome
    def get_library_recently_closed_urls(self, history_open: bool = False):
        """
        Navigate through Library > History > Recently Closed Tabs and extract URLs. This navigates a chain of nested
        XUL panel submenus. Each submenu transition updates a 'visible' attribute on the target panelview,
        but the DOM elements persist (they're just marked offscreen). We must wait for the correct panel state and
        exclude offscreen duplicates when querying.
        Argument:
            history_open: If True, assumes Library > History is already open.
        """
        if not history_open:
            self.open_library_history_submenu()

        # Click "Recently Closed Tabs" to open the third-level submenu.
        self._click_with_fallbacks(
            lambda: self.get_element("toolbar-history-recently-closed-tabs"),
            name="Recently closed tabs button",
        )

        # Wait for the recentlyClosedTabs panel to become visible.
        # Firefox sets visible='true' on the active panelview; previous panels stay in DOM but are marked offscreen.
        self.wait.until(
            lambda d: d.find_elements(
                By.XPATH,
                self.XPATH_LIBRARY_RECENTLY_CLOSED_TABS_VIEW_VISIBLE,
            )
        )

        # Extract closed tab items - each has a targetURI attribute with the page URL
        items = self.wait.until(
            lambda d: self.get_elements("library-recently-closed-tabs-items")
        )
        urls = {
            uri for item in items if (uri := self._get_target_uri(item)) is not None
        }

        # Close the panel chain (two ESC presses to exit nested submenus)
        self.actions.send_keys(Keys.ESCAPE).send_keys(Keys.ESCAPE).perform()
        return urls

    @BasePage.context_chrome
    def open_library_history_submenu(self) -> BasePage:
        """
        Open the Library > History submenu from the toolbar.

        The Library button (when added to toolbar) opens a widget panel that uses
        Firefox's PanelMultiView system. Clicking "History" navigates to a subview
        (PanelUI-history) within the same panel container.

        XUL panel elements don't always respond to standard Selenium clicks due to
        how Firefox handles focus and event dispatch in chrome UI. We use fallback
        click methods and wait for specific panel states rather than simple visibility.
        """
        # Open the Library panel - this creates/shows the panel container
        self.click_on("library-button")

        # Wait for any panel to be marked open (panelopen='true' is set on the panel element)
        self.wait.until(lambda d: d.find_elements(By.XPATH, self.XPATH_PANEL_OPEN))

        # Navigate to History subview within the Library panel
        self.element_clickable("library-history-submenu-button")
        self._click_with_fallbacks(
            lambda: self.get_element("library-history-submenu-button"),
            name="Library history submenu",
        )

        # Wait for the History panel content to be available (not just visible, but not offscreen).
        # Firefox keeps previous panel content in DOM but marks ancestors with 'offscreen' class.
        self.wait.until(
            lambda d: d.find_elements(
                By.XPATH,
                self.XPATH_RECENTLY_CLOSED_TABS_NOT_OFFSCREEN,
            )
        )
        self.element_visible("toolbar-history-recently-closed-tabs")
        return self

    def _click_with_fallbacks(
        self, get_el: Callable[[], WebElement], *, name: str = "element"
    ):
        """
        Attempt to click an element using multiple strategies.
        XUL toolbar buttons in Firefox chrome UI don't always respond to standard
        click events due to focus handling and event dispatch differences. This tries:
          1. ActionChains move + click (works when element needs focus first)
          2. Direct element.click() (standard approach)
          3. Send ENTER key (keyboard activation fallback)
        Argumnets:
            get_el: Callable that returns the WebElement to click (called fresh each
                    attempt in case of stale element issues).
            name: Human-readable name for error messages.
        """
        last_exc = None
        attempts = ("actionchains", "direct_click", "enter_key")
        for attempt in attempts:
            try:
                el = get_el()
                if attempt == "actionchains":
                    ActionChains(self.driver).move_to_element(el).click().perform()
                elif attempt == "direct_click":
                    el.click()
                else:
                    el.send_keys(Keys.ENTER)
                return
            except (InvalidSessionIdException, NoSuchWindowException):
                raise
            except WebDriverException as exc:
                last_exc = exc
        raise last_exc or RuntimeError(f"Failed to click {name}")

    def _get_target_uri(self, el: WebElement):
        """
        Extract the targetURI attribute from a closed tab list item.

        Tries standard attribute access first, falls back to regex on outerHTML
        if the attribute isn't directly accessible (can happen with XUL elements).
        """
        uri = el.get_attribute("targetURI") or el.get_attribute("targeturi")
        if uri:
            return uri
        html = el.get_attribute("outerHTML") or ""
        match = self._TARGET_URI_RE.search(html)
        return match.group(1) if match else None

    @BasePage.context_chrome
    def perform_download_context_action(self, action_name: str) -> BasePage:
        """
        From the downloads panel, right-click the latest download and perform a context menu action.

        :param action_name: The key for the context menu action, e.g.,
            "context-menu-delete" or "context-menu-always-open-similar-files"
        """
        downloads_button = self.get_download_button()
        downloads_button.click()

        # Locate the latest download item
        download_item = self.get_element("download-panel-item")

        # Right-click and select the desired action
        self.context_click(download_item)
        self.context_menu.get_element(action_name).click()
        self.context_menu.hide_popup_by_child_node(action_name)

        return self

    @BasePage.context_chrome
    def open_downloaded_file(self) -> None:
        """
        Opens the most recently downloaded file from the Downloads panel.
        """
        # Wait until the element is visible and clickable
        self.expect(
            lambda _: self.get_element("download-target-element").is_displayed()
        )

        # Click the button
        self.get_element("download-target-element").click()

    @BasePage.context_chrome
    def open_download_panel(self):
        """
        Open the download panel.
        """
        self.click_on("downloads-button")
        return self

    @BasePage.context_chrome
    def is_download_button_visible(self) -> bool:
        """
        Returns True if the Downloads button is visible, False otherwise.
        """
        try:
            return self.get_element("downloads-button").is_displayed()
        except Exception:
            # Element not found or not accessible
            return False

    @BasePage.context_chrome
    def record_requests(self, prefix: str) -> BasePage:
        """Start recording the URLs of HTTP requests that start with `prefix`, forgetting earlier ones."""
        # The observer sees each request as Firefox sends it, before any server redirect.
        self.driver.execute_script(
            """
            const [prefix] = arguments;
            if (!window.starfoxRequests) {
              window.starfoxRequests = { prefix, urls: [] };
              Services.obs.addObserver(
                subject => {
                  const url = subject.QueryInterface(Ci.nsIChannel).URI.spec;
                  if (url.startsWith(window.starfoxRequests.prefix)) {
                    window.starfoxRequests.urls.push(url);
                  }
                },
                "http-on-modify-request"
              );
            }
            window.starfoxRequests.prefix = prefix;
            window.starfoxRequests.urls = [];
            """,
            prefix,
        )
        return self

    @BasePage.context_chrome
    def wait_for_requests(self, until_prefix: str = "") -> list[str]:
        """Wait until a request starting with `until_prefix` is recorded and return all recorded URLs."""

        def _recorded(_) -> list[str]:
            urls = self.driver.execute_script(
                "return window.starfoxRequests ? window.starfoxRequests.urls : [];"
            )
            return urls if any(u.startswith(until_prefix) for u in urls) else []

        return self.wait.until(
            _recorded, message=f"No request starting with {until_prefix} was recorded"
        )

    def verify_search_client_code(
        self, term: str, expected: str, search_prefix: str
    ) -> BasePage:
        """Check the first request to `search_prefix`, before any redirect, carries `client=<expected>`."""
        requests = self.wait_for_requests(until_prefix=search_prefix)
        # First URL only; server redirects may rewrite `client`.
        sent = next(url for url in requests if url.startswith(search_prefix))
        client = parse_qs(urlparse(sent).query).get("client")
        # The message shows what the engine builds, to tell a wrong code from a wrong request.
        assert client == [expected], (
            f"Expected client={expected} in {sent}. "
            f"The search engine builds {self.get_search_submission(term)}. "
            f"Requests, in order: {requests}"
        )
        return self

    @BasePage.context_chrome
    def get_search_submission(self, term: str) -> str:
        """Return the URL the default search engine builds for `term`."""
        return self.driver.execute_async_script(
            """
            const [term, done] = arguments;
            const { SearchService } = ChromeUtils.importESModule(
              "moz-src:///toolkit/components/search/SearchService.sys.mjs"
            );
            SearchService.getDefault().then(e => done(e.getSubmission(term).uri.spec)).catch(() => done(""));
            """,
            term,
        )

    @BasePage.context_chrome
    def end_private_session(self) -> BasePage:
        """Click 'End Private Session' toolbar button then confirm with 'Delete session data'."""
        self.click_on("end-private-session-button")
        self.element_clickable("delete-session-data-button")
        self.actions.move_to_element(
            self.get_element("delete-session-data-button")
        ).click().perform()
        return self

    @BasePage.context_chrome
    def add_folder_via_context_menu(self) -> BasePage:
        """
        Right-clicks on bookmarks toolbar and add folder via context menu
        """
        self.context_click("bookmarks-toolbar-context")
        self.context_menu.click_and_hide_menu("context-menu-toolbar-add-folder")
        return self

    def edit_bookmark_or_folder_via_context_menu_via_toolbar(
        self, item_type: str
    ) -> "BasePage":
        """
        Right-clicks on a bookmark or bookmark folder from toolbar and edits it via context menu.

        Args:
            item_type (str): Either "bookmark" or "folder".
        """
        element_map = {
            "bookmark": "bookmark-in-toolbar",
            "folder": "bookmark-folder-in-toolbar",
        }

        if item_type not in element_map:
            raise ValueError(
                f"Invalid item_type: {item_type}. Must be 'bookmark' or 'folder'."
            )

        self.context_click(element_map[item_type])
        self.context_menu.click_and_hide_menu("context-menu-edit-bookmark")
        return self

    @BasePage.context_chrome
    def verify_bookmark_not_in_bookmarks_toolbar(self, bookmark_name: str) -> BasePage:
        """
        Verify bookmark does NOT exist in the bookmarks toolbar
        """
        self.panel_ui.element_not_visible(
            "panel-menu-item-by-title", labels=[bookmark_name]
        )
        return self

    @BasePage.context_chrome
    def select_bookmark_toolbar_context_menu_option(self, item_type: str) -> BasePage:
        """
        Right-clicks on the bookmarks toolbar and adds an item via context menu.

        :param item_type: Type of item to add ("bookmark" or "folder")
        """
        self.context_click("bookmarks-toolbar-context")

        menu_items = {
            "bookmark": "context-menu-toolbar-add-bookmark",
            "folder": "context-menu-toolbar-add-folder",
        }

        if item_type not in menu_items:
            raise ValueError(f"Unsupported item_type: {item_type}")

        self.context_menu.click_and_hide_menu(menu_items[item_type])
        return self

    @BasePage.context_chrome
    def paste_in_awesome_bar(self) -> Page:
        """Paste clipboard content into the awesome bar"""
        self.click_on("awesome-bar")
        return self.paste()

    @BasePage.context_chrome
    def wait_for_notification_popup_open(self) -> BasePage:
        """Wait for the notification popup panel to finish opening (animation complete).

        The panel sets panelopen='true' only after its opening animation finishes, so
        this is more reliable than element_visible/element_clickable on buttons inside
        the popup, which can pass while the panel is still animating.
        """
        self.expect(
            lambda _: self.get_element(
                "password-notification-popup-panel"
            ).get_attribute("panelopen")
        )
        return self

    @BasePage.context_chrome
    def toggle_vertical_tabs(self) -> BasePage:
        """Toggle vertical tabs via the toolbar context menu."""
        self.context_click("toolbar-blank-space")
        self.context_menu.click_and_hide_menu("context-menu-vertical-tabs")
        return self
