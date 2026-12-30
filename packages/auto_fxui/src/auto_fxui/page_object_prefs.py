import json
import logging
from time import sleep
from typing import List, Literal

from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver import ActionChains, Firefox
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.select import Select

from .browser_object import Navigation
from .classes.autofill_base import AutofillAddressBase
from .classes.credit_card import CreditCardBase
from .components.dropdown import Dropdown
from .page_base import BasePage
from .util import Utilities

# Language models are tens of MB each, so the download can be slow.
DOWNLOAD_LANGUAGE_TIMEOUT = 120

HttpsOnlyMode = Literal["all", "private", "disabled"]
DohMode = Literal["default", "custom"]


# The Smart Window AI model whose pref only commits once it is configured.
CUSTOM_MODEL = "smart-window-model-custom"


class AboutPrefs(BasePage):
    """
    Page Object Model for about:preferences

    Attributes
    ----------
    driver: selenium.webdriver.Firefox
        WebDriver object under test
    """

    URL_TEMPLATE = "about:preferences#{category}"
    OPTIONS_MAX = 12
    iframe = None

    def __init__(self, driver: Firefox, **kwargs):
        super().__init__(driver, **kwargs)
        self.driver = driver

    # Number of tabs to reach the country tab
    TABS_TO_COUNTRY = 6
    TABS_TO_SAVE_CC = 5
    ZOOM_LEVELS = [
        30,
        50,
        67,
        80,
        90,
        100,
        110,
        120,
        133,
        150,
        170,
        200,
        240,
        300,
        400,
        500,
    ]

    HTTPS_ONLY_RADIO_IDS = {
        "all": "httpsonly-radio-enabled",
        "private": "httpsonly-radio-enabled-pbm",
        "disabled": "httpsonly-radio-disabled",
    }

    DOH_RADIO_IDS = {
        "default": "doh-radio-default",
        "custom": "doh-radio-custom",
    }

    # Function Organization
    # Search and Settings

    def select_search_suggestions_in_address_bar(self, value: bool = True) -> BasePage:
        """
        Selects the search suggestions in the Address Bar checkbox according to the value given.
        """
        checkbox = self.get_element("show-suggestions")
        checked = bool(checkbox.get_attribute("checked"))
        if value != checked:
            checkbox.click()

        self.expect(
            lambda _: (
                bool(self.get_element("show-suggestions").get_attribute("checked"))
                == value
            )
        )

        # Firefox builds expose the separate Address Bar checkbox under
        # different element IDs; the manifest supports both variants.
        if value:
            awesome_bar_checkbox = self.get_element("show-suggestions-awesomebar")
            if not awesome_bar_checkbox.get_attribute("checked"):
                awesome_bar_checkbox.click()
            self.expect(
                lambda _: bool(
                    self.get_element("show-suggestions-awesomebar").get_attribute(
                        "checked"
                    )
                )
            )
        return self

    def search_engine_dropdown(self) -> Dropdown:
        """Returns the Dropdown region for search engine prefs"""
        return Dropdown(self, root=self.get_element("search-engine-dropdown-root"))

    def private_search_engine_dropdown(self) -> Dropdown:
        """Returns the Dropdown region for private default search engine prefs."""
        return Dropdown(self, root=self.get_element("private-engine-dropdown-root"))

    def select_default_search_engine_by_key(self, option: str) -> BasePage:
        """Open the Default Search Engine dropdown directly and use keys to choose"""
        for i in range(self.OPTIONS_MAX):
            self.click_on("default-engine-dropdown")
            for _ in range(i):
                self.actions.send_keys(Keys.DOWN)
            self.actions.send_keys(Keys.ENTER).perform()
            if self._selected_default_engine() == option:
                break
        assert self._selected_default_engine() == option, (
            f"Could not select default search engine {option!r}"
        )
        return self

    def _selected_default_engine(self) -> str:
        """Return the selected default-engine label.

        The label lives in a shadow root that can lag behind the ENTER keypress
        on slower platforms, so wait for the button to exist before reading it
        rather than dereferencing a possibly-None element.
        """
        button = self.wait.until(lambda _: self.get_element("select-wrapper-button"))
        return button.text

    def get_default_engine_dropdown_options(self) -> list[str]:
        """Open the Default search engine dropdown, return option labels, close it.

        In the Settings redesign the dropdown is a moz-select whose options are
        panel-items inside its shadow root, so they can only be reached through
        the shadow DOM.
        """
        root = self.get_element("search-engine-dropdown-root")
        root.click()
        # Get the option list out of the moz-select shadow root.
        panel = self.wait.until(
            lambda _: self.driver.execute_script(
                "return arguments[0].shadowRoot.querySelector('panel-list')", root
            )
        )

        def options_named(_):
            try:
                options = panel.find_elements(By.TAG_NAME, "panel-item")
                return bool(options) and all(
                    option.get_attribute("textContent").strip() for option in options
                )
            except StaleElementReferenceException:
                # The list re-renders while it fills in; retry on the next poll.
                return False

        # The options are named once the search service is ready, so wait them out.
        self.wait.until(options_named)
        labels = [
            option.get_attribute("textContent").strip()
            for option in panel.find_elements(By.TAG_NAME, "panel-item")
            if option.is_displayed()
        ]
        self.actions.send_keys(Keys.ESCAPE).perform()
        return labels

    def get_enabled_search_engines(self) -> list[str]:
        """Return the names of the enabled engines in the Search shortcuts list.

        The rows appear before their labels and toggles are filled in, so wait
        until every row is named rather than reading a half-built list.
        """

        def engines_named(_):
            try:
                rows = self.get_elements("search-shortcuts-engine")
                return bool(rows) and all(row.get_attribute("label") for row in rows)
            except StaleElementReferenceException:
                # The list re-renders while it fills in; retry on the next poll.
                return False

        self.wait.until(engines_named)
        return [
            engine.get_attribute("label")
            for engine in self.get_elements("search-shortcuts-enabled-engine")
        ]

    def add_search_engine(self, name: str, url: str, keyword: str) -> BasePage:
        """Add an engine through the Add Search Engine dialog.

        The dialog opens in a subdialog iframe, so switch into it, fill the
        form, and switch back out. The Add Engine button stays disabled until
        the URL passes validation, so wait for it.
        """
        self.click_on("add-search-engine-button")
        self.get_and_switch_iframe()
        self.get_element("add-engine-name-input").send_keys(name)
        self.get_element("add-engine-url-input").send_keys(url)
        self.get_element("add-engine-keyword-input").send_keys(keyword)
        self.expect(
            lambda _: (
                self.get_element("add-engine-accept-button").get_attribute("disabled")
                is None
            )
        )
        self.click_on("add-engine-accept-button")
        self.switch_to_default_frame()
        return self

    def edit_search_engine_keyword(self, engine_id: str, keyword: str) -> BasePage:
        """Add a keyword to an engine through its Edit Search Engine dialog.

        The dialog opens in a subdialog iframe, so switch into it, fill the
        keyword, and switch back out.
        """
        self.click_on("edit-search-engine-button", labels=[engine_id])
        self.get_and_switch_iframe()
        self.get_element("add-engine-keyword-input").send_keys(keyword)
        self.click_on("add-engine-accept-button")
        self.switch_to_default_frame()
        return self

    def find_in_settings(self, term: str) -> BasePage:
        """Search via the Find in Settings bar, return self."""
        search_input = self.get_element("find-in-settings-input")
        search_input.clear()
        search_input.send_keys(term)
        return self

    def enable_private_window_suggestions(self):
        """Enable 'Show search suggestions in Private Windows' if not already checked."""

        checkbox = self.get_element("search-suggestion-in-private-windows")
        if checkbox.get_attribute("checked") != "true":
            checkbox.click()
        return self

    @BasePage.context_content
    def remove_search_engine(self, engine_name: str) -> BasePage:
        """Delete a custom search engine and wait for its settings row to disappear."""
        self.scroll_to_element("search-shortcuts-engine-row", labels=[engine_name])
        self.element_visible("remove-search-engine-button", labels=[engine_name])
        self.click_on("remove-search-engine-button", labels=[engine_name])
        self.get_alert().accept()
        self.element_does_not_exist("search-shortcuts-engine-row", labels=[engine_name])
        return self

    @BasePage.context_chrome
    def restore_default_search_engines(self) -> BasePage:
        """
        Restore the default search engines in the 'Search Shortcuts' list in about:preferences.
        """
        self.element_visible("restore-default-search-engines-button")
        self.click_on("restore-default-search-engines-button")
        return self

    @BasePage.context_content
    def verify_clipboard_suggestion_enabled(self) -> None:
        checkbox = self.get_element("clipboard-suggestion-checkbox")
        is_checked = checkbox.get_attribute("checked") in ("true", "checked", "")
        assert is_checked, "Expected clipboardSuggestion checkbox to be checked"

    def set_alternative_language(
        self, lang_code: str, wait_for_ui: bool = False
    ) -> BasePage:
        """Sets the browser language via the Preferred language moz-select.

        The available-languages list is hydrated asynchronously — Firefox
        appends the installable locales fetched from a remote source after the
        pane opens — so the target option may be missing the instant we look.
        Wait for it before selecting. Firefox applies the locale live once the
        dropdown value changes.

        Args:
            lang_code: The language code to set (e.g. 'pt-BR', 'it')
            wait_for_ui: If True, waits for the about:preferences page title
                         to change before returning. The title change is used
                         as a proxy signal that Firefox has fully applied the
                         new locale to the chrome UI. This relies on the target
                         language having a different preferences page title than
                         the current one — if two languages share the same title,
                         this wait will time out with a generic TimeoutException.
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == lang_code
                for opt in self.get_element(
                    "browser-language-preferred-select"
                ).find_elements(By.TAG_NAME, "option")
            )
        )

        # Capture title before language change to detect when locale is applied
        current_title = self.driver.title if wait_for_ui else None

        Select(self.get_element("browser-language-preferred-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("browser-language-preferred", "value", lang_code)

        if wait_for_ui:
            # Wait for the page title to change as a signal that the locale
            # has been fully applied to the chrome UI. Uses custom_wait with
            # a longer timeout to give Firefox time to apply the locale change.
            self.custom_wait(timeout=15).until(
                lambda _: self.driver.title != current_title
            )
        return self

    def get_installed_browser_languages(self) -> List[str]:
        """Returns the locale codes already downloaded, in Preferred language order.

        The dropdown lists the installed locales first, then an <hr>, then the
        locales that are still only available to download. The <hr> is the only
        marker splitting the two, and the download-only half is fetched
        asynchronously, so wait for it instead of reading a half-built list.
        """
        self.wait.until(
            lambda _: self.get_element(
                "browser-language-preferred-select"
            ).find_elements(By.TAG_NAME, "hr")
        )
        codes = []
        for option in self.get_element(
            "browser-language-preferred-select"
        ).find_elements(By.CSS_SELECTOR, "option, hr"):
            if option.tag_name == "hr":
                break
            codes.append(option.get_attribute("value"))
        return codes

    def get_fallback_language_options(self) -> List[str]:
        """Returns the locale codes offered by the Fallback language dropdown.

        The dropdown lists every downloaded locale, but hides the one already
        picked as the Preferred language, so skip the hidden options.
        """
        return [
            option.get_attribute("value")
            for option in self.get_element(
                "browser-language-fallback-select"
            ).find_elements(By.TAG_NAME, "option")
            if not option.get_attribute("hidden")
        ]

    def set_fallback_language(self, lang_code: str) -> BasePage:
        """Sets the Fallback language via the moz-select on the Languages pane.

        Args:
            lang_code: The language code to set (e.g. 'de')
        """
        # The fallback options are filled in asynchronously, so wait for ours.
        self.wait.until(lambda _: lang_code in self.get_fallback_language_options())
        Select(self.get_element("browser-language-fallback-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("browser-language-fallback", "value", lang_code)
        return self

    def add_website_language(self, lang_code: str) -> BasePage:
        """Adds a language to the Website language card on the Languages pane.

        The Add language dropdown fills its options asynchronously, so wait for
        the target option to show up before selecting it.

        Args:
            lang_code: The language code to add (e.g. 'fr', 'es')
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == lang_code
                for opt in self.get_element(
                    "website-language-picker-select"
                ).find_elements(By.TAG_NAME, "option")
            )
        )
        Select(self.get_element("website-language-picker-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("website-language-picker", "value", lang_code)
        self.click_on("website-language-add-button")
        return self

    def get_website_language_order(self) -> List[str]:
        """Returns the locale codes on the Website language card, in list order."""
        return [
            button.get_attribute("locale")
            for button in self.get_elements("website-language-remove-buttons")
        ]

    def move_website_language(
        self, lang_code: str, direction: Literal["up", "down"]
    ) -> BasePage:
        """Moves a language up or down on the Website language card.

        The list is a reorderable moz-box-group: Ctrl+Shift+ArrowUp/ArrowDown is
        the Move Up / Move Down action, and the row itself has to be focused for
        the group to pick the keypress up.

        Args:
            lang_code: The language code to move (e.g. 'fr')
            direction: 'up' or 'down'
        """
        self.click_on("website-language-item", labels=[lang_code])
        arrow = Keys.ARROW_UP if direction == "up" else Keys.ARROW_DOWN
        self.actions.key_down(Keys.CONTROL).key_down(Keys.SHIFT).send_keys(
            arrow
        ).key_up(Keys.SHIFT).key_up(Keys.CONTROL).perform()
        return self

    def remove_website_language(self, lang_code: str) -> BasePage:
        """Deletes a language from the Website language card.

        Args:
            lang_code: The language code to delete (e.g. 'fr')
        """
        self.click_on("website-language-remove-button", labels=[lang_code])
        return self

    def open_more_translation_settings(self) -> BasePage:
        """Opens the Translations sub-pane from the Languages pane.

        The moz-box-button host is not clickable, so use a JS click.
        """
        self.js_click_on("translations-more-settings-button")
        return self

    def add_always_translate_language(self, lang_code: str) -> BasePage:
        """Adds a language to the 'Always translate these languages' list.

        The dropdown fills in asynchronously, so wait for the option first.

        Args:
            lang_code: The language code to add (e.g. 'es')
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == lang_code
                for opt in self.get_element(
                    "always-translate-picker-select"
                ).find_elements(By.TAG_NAME, "option")
            )
        )
        Select(self.get_element("always-translate-picker-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("always-translate-picker", "value", lang_code)
        self.click_on("always-translate-add-button")
        return self

    def remove_always_translate_language(self, lang_code: str) -> BasePage:
        """Deletes a language from the 'Always translate these languages' list.

        Args:
            lang_code: The language code to delete (e.g. 'es')
        """
        self.click_on("always-translate-remove-button", labels=[lang_code])
        return self

    def add_never_translate_language(self, lang_code: str) -> BasePage:
        """Adds a language to the 'Never translate these languages' list.

        The dropdown fills in asynchronously, so wait for the option first.

        Args:
            lang_code: The language code to add (e.g. 'es')
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == lang_code
                for opt in self.get_element(
                    "never-translate-picker-select"
                ).find_elements(By.TAG_NAME, "option")
            )
        )
        Select(self.get_element("never-translate-picker-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("never-translate-picker", "value", lang_code)
        self.click_on("never-translate-add-button")
        return self

    def remove_never_translate_language(self, lang_code: str) -> BasePage:
        """Deletes a language from the 'Never translate these languages' list.

        Args:
            lang_code: The language code to delete (e.g. 'es')
        """
        self.click_on("never-translate-remove-button", labels=[lang_code])
        return self

    def remove_never_translate_site(self, origin: str) -> BasePage:
        """Deletes a site from the 'Never translate these sites' list.

        Args:
            origin: The site origin to delete (e.g. 'http://localhost:8000')
        """
        self.click_on("never-translate-site-remove-button", labels=[origin])
        return self

    def download_translation_language(self, lang_code: str) -> BasePage:
        """Downloads a language in the 'Speed up translation' section.

        The dropdown fills in asynchronously, so wait for the option first.

        Args:
            lang_code: The language code to download (e.g. 'es')
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == lang_code
                for opt in self.get_element(
                    "download-language-picker-select"
                ).find_elements(By.TAG_NAME, "option")
            )
        )
        Select(self.get_element("download-language-picker-select")).select_by_value(
            lang_code
        )
        self.element_attribute_is("download-language-picker", "value", lang_code)
        self.click_on("download-language-button")
        return self

    def wait_for_language_download(self, lang_code: str) -> BasePage:
        """Waits until a language finishes downloading.

        The row carries a progress description until the download is done.
        Use get_dom_attribute, since get_attribute reads the JS property and
        always returns an empty string here. The row is rebuilt on every
        progress update, so stale elements are expected while polling.

        Args:
            lang_code: The language code being downloaded (e.g. 'es')
        """
        self.custom_wait(
            timeout=DOWNLOAD_LANGUAGE_TIMEOUT,
            ignored_exceptions=(NoSuchElementException, StaleElementReferenceException),
        ).until(
            lambda _: (
                self.get_element(
                    "download-language-item", labels=[lang_code]
                ).get_dom_attribute("description")
                is None
            )
        )
        return self

    def open_doh_advanced(self) -> BasePage:
        """Open the DoH Advanced settings sub-pane.

        The button toggles — call once per test.
        """
        self.click_on("doh-advanced-button")
        return self

    def select_doh_protection_level(self, level: DohMode) -> BasePage:
        """Select a DNS over HTTPS mode. Requires `open_doh_advanced` first."""
        option_id = self.DOH_RADIO_IDS[level]
        self.element_clickable(option_id)
        self.click_on(f"{option_id}-input")
        self.element_attribute_contains(option_id, "checked", "")
        return self

    def set_doh_fallback_warning(self, checked: bool) -> BasePage:
        """Check or uncheck "Always warn me if secure DNS isn't available".

        Requires `select_doh_protection_level("custom")` first, which reveals
        this checkbox.

        Arguments:
            checked: True to check the box, False to uncheck it.
        """
        checkbox = self.get_element("doh-fallback-checkbox-input")
        if checkbox.is_selected() != checked:
            checkbox.click()
        return self

    def select_doh_provider(self, provider_value: str) -> BasePage:
        """Select a DoH provider from the Custom-mode provider menu.

        Requires `select_doh_protection_level("custom")` first. The provider
        list is hydrated asynchronously from remote settings, so wait until
        the target option is present before selecting.
        """
        self.wait.until(
            lambda _: any(
                opt.get_attribute("value") == provider_value
                for opt in self.get_element("doh-provider-select-inner").find_elements(
                    By.TAG_NAME, "option"
                )
            )
        )
        Select(self.get_element("doh-provider-select-inner")).select_by_value(
            provider_value
        )
        self.element_attribute_is("doh-provider-select", "value", provider_value)
        return self

    def set_custom_doh_provider(self, provider_url: str) -> BasePage:
        """Type a custom DoH provider URL into the Custom-mode input field.

        The field is pre-populated with the default provider URL, so clear it
        before entering the custom value. Requires the provider menu set to the
        "Custom" option first (`select_doh_provider("custom")`), which reveals
        the field.
        """
        self.element_visible("doh-custom-provider-input")
        custom_input = self.get_element("doh-custom-provider-input")
        custom_input.clear()
        custom_input.send_keys(provider_url)
        # Tab out to unfocus the field and commit the value to the pref
        custom_input.send_keys(Keys.TAB)
        return self

    def verify_doh_provider(self, provider_name: str) -> BasePage:
        """Wait until the DoH status box reports the given provider name."""
        self.custom_wait(timeout=30).until(
            lambda _: (
                provider_name
                in (
                    self.get_element("doh-status-box").get_attribute("data-l10n-args")
                    or ""
                )
            )
        )
        return self

    def verify_doh_providers_displayed(self, provider_names: List[str]) -> BasePage:
        """Verify the Custom-mode provider menu offers exactly the given providers."""
        displayed = []

        def _providers_displayed(_):
            options = self.get_element("doh-provider-select-inner").find_elements(
                By.TAG_NAME, "option"
            )
            displayed[:] = [
                opt.text for opt in options if opt.get_attribute("value") != "custom"
            ]
            return len(displayed) == len(provider_names) and all(
                any(name in text for text in displayed) for name in provider_names
            )

        try:
            self.custom_wait(timeout=10).until(_providers_displayed)
        except TimeoutException:
            # The menu doesn't update when the provider list loads later, so reload to rebuild it
            logging.warning(f"DoH providers not loaded ({displayed}), reloading")
            self.driver.refresh()
            self.open()
            self.open_doh_advanced()
            self.select_doh_protection_level("custom")
            try:
                self.wait.until(_providers_displayed)
            except TimeoutException:
                raise AssertionError(
                    f"Expected DoH providers {provider_names}, got {displayed}"
                )
        return self

    def open_connection_advanced(self) -> BasePage:
        """Open Connection and software security > Advanced settings sub-pane.

        The HTTPS-Only Mode card lives behind this button. Call once per
        test; the sub-pane state persists across window switches.
        """
        self.click_on("connection-advanced-button")
        return self

    def select_https_only_setting(self, mode: HttpsOnlyMode) -> BasePage:
        """Select an HTTPS-Only Mode radio. Requires `open_connection_advanced` first."""
        option_id = self.HTTPS_ONLY_RADIO_IDS[mode]
        self.element_clickable(option_id)
        self.click_on(f"{option_id}-input")
        self.element_attribute_contains(option_id, "checked", "")
        return self

    def click_zoom_text_only(self) -> BasePage:
        """
        Toggles the Zoom Text Only checkbox in about:preferences.
        Uses JS to pierce the moz-checkbox shadow root.
        """
        moz_checkbox = self.get_element("zoom-text-only")
        self.driver.execute_script("arguments[0].click()", moz_checkbox)
        return self

    def set_default_zoom_level(self, zoom_percentage: int) -> BasePage:
        """
        Sets the Default Zoom level in about:preferences.
        Gets the inner <select> from moz-select's shadow root and uses
        Selenium's Select class to choose the target zoom level.
        """
        moz_select = self.get_element("default-zoom-dropdown")
        inner_select = self.driver.execute_script(
            "return arguments[0].shadowRoot.querySelector('select')",
            moz_select,
        )
        Select(inner_select).select_by_value(str(zoom_percentage))
        return self

    @BasePage.context_content
    def select_content_and_action(self, content_type: str, action: str) -> BasePage:
        """
        From the Applications file-handlers list, set the action for a content type.
        """
        menu = self.get_element("actions-menu", labels=[content_type])
        target = next(
            (
                option
                for option in self.get_element(
                    "menu-option", multiple=True, parent_element=menu
                )
                if option.get_attribute("label") == action
            ),
            None,
        )
        if target is None:
            raise ValueError(
                f"Option '{action}' not found in actions menu for {content_type}"
            )
        target_value = target.get_attribute("value")
        if target_value is None:
            raise ValueError(
                f"Option '{action}' has no value attribute in actions menu for {content_type}"
            )
        # The moz-select opens a NATIVE OS dropdown, not a DOM popup: its
        # moz-option children are zero-size data nodes (not the rendered list),
        # so Selenium cannot click an option (ElementNotInteractableException).
        self.driver.execute_script(
            "arguments[0].value = arguments[1];"
            "arguments[0].dispatchEvent(new Event('input', { bubbles: true }));"
            "arguments[0].dispatchEvent(new Event('change', { bubbles: true }));",
            menu,
            target_value,
        )
        # Verify the selection with Selenium: the moz-select reflects the value.
        self.wait.until(lambda _: menu.get_attribute("value") == target_value)
        return self

    # ---- Enhanced Tracking Protection (Settings redesign, about:preferences#etp) -----------------

    # Per-category toggles on the ETP Customize page (moz-toggle elements)
    ETP_TOGGLE_OPTIONS = {
        "tracking-checkbox": "etp-custom-tracking-toggle",
        "cookies-checkbox": "etp-custom-cookies-toggle",
        "cryptominers-checkbox": "etp-custom-cryptomining-toggle",
        "known-fingerprints-checkbox": "etp-custom-known-fingerprinting-toggle",
        "suspected-fingerprints-checkbox": "etp-custom-suspect-fingerprinting-toggle",
    }
    # Context dropdowns: option keyword -> (inner <select> element name, value)
    ETP_CONTEXT_OPTIONS = {
        "tracking-in-all-windows": ("etp-custom-tracking-context-select", "all"),
        "suspected-fingerprints-in-all-windows": (
            "etp-custom-suspect-fingerprinting-context-select",
            "all",
        ),
        "suspected-fingerprints-only-in-private-windows": (
            "etp-custom-suspect-fingerprinting-context-select",
            "pbmOnly",
        ),
    }
    # Cookie behavior dropdown: option keyword -> (inner <select> element name, value)
    ETP_COOKIE_OPTIONS = {
        "cookies-isolate-social-media-option": (
            "etp-custom-cookie-behavior-select",
            "5",
        ),
    }

    ETP_LEVEL_RADIOS = {
        "standard": "etp-level-standard",
        "strict": "etp-level-strict",
        "custom": "etp-level-custom",
    }
    # The "Fix ... site issues" checkboxes exist twice, once under the Strict level on
    # the ETP subpage and once on the Customize subpage, with separate ids.
    ETP_EXCEPTION_CHECKBOXES = {
        "etp": {
            "major": "etp-major-issues-checkbox",
            "minor": "etp-minor-issues-checkbox",
        },
        "etpCustomize": {
            "major": "etp-customize-major-issues-checkbox",
            "minor": "etp-customize-minor-issues-checkbox",
        },
    }

    def open_etp_settings(self) -> BasePage:
        """
        From about:preferences#privacy, open the ETP settings subpage
        (about:preferences#etp) via the "Advanced" button.
        """
        self.click_on("etp-advanced-button")
        self.element_visible("etp-level-custom")
        return self

    def set_etp_level(self, level: str) -> BasePage:
        """
        Select an Enhanced Tracking Protection level on about:preferences#etp.

        level: one of "standard", "strict", "custom".
        """
        if level not in self.ETP_LEVEL_RADIOS:
            raise ValueError(f"Unknown ETP level: {level!r}")
        # Native click lands on dead space for "custom" and is silently dropped,
        # leaving the pref unchanged, so click the moz-radio host directly.
        self.js_click_on(self.ETP_LEVEL_RADIOS[level])
        return self

    def select_etp_level(self, level: str) -> BasePage:
        """
        From about:preferences#privacy, open the ETP settings subpage and select
        an Enhanced Tracking Protection level. level: standard|strict|custom.
        """
        self.open_etp_settings()
        self.set_etp_level(level)
        return self

    def verify_etp_level(self, level: str) -> BasePage:
        """
        Assert which Enhanced Tracking Protection level is selected on
        about:preferences#etp. level: standard|strict|custom.

        Must be called from about:preferences#etp (see ``open_etp_settings``).
        """
        if level not in self.ETP_LEVEL_RADIOS:
            raise ValueError(f"Unknown ETP level: {level!r}")

        def _level_is_checked(_):
            radio = self.get_element(self.ETP_LEVEL_RADIOS[level])
            return bool(
                self.driver.execute_script("return !!arguments[0].checked;", radio)
            )

        self.expect(_level_is_checked)
        return self

    def verify_etp_exception_checkbox(
        self, exception: str, checked: bool = True, pane: str = "etp"
    ) -> BasePage:
        """
        Assert the checked state of a "Fix ... site issues" checkbox.
        exception: one of "major", "minor". pane: one of "etp", "etpCustomize".

        The moz-checkbox holds its state on the host's ``checked`` property, which is
        not mirrored onto an attribute, so it has to be read over JS.
        """
        if pane not in self.ETP_EXCEPTION_CHECKBOXES:
            raise ValueError(f"Unknown ETP pane: {pane!r}")
        if exception not in self.ETP_EXCEPTION_CHECKBOXES[pane]:
            raise ValueError(f"Unknown ETP exception checkbox: {exception!r}")
        element_name = self.ETP_EXCEPTION_CHECKBOXES[pane][exception]

        def _checkbox_state_matches(_):
            checkbox = self.get_element(element_name)
            return (
                bool(
                    self.driver.execute_script(
                        "return !!arguments[0].checked;", checkbox
                    )
                )
                == checked
            )

        self.expect(_checkbox_state_matches)
        return self

    def verify_etp_custom_toggle(self, option: str, pressed: bool = True) -> BasePage:
        """
        Assert the on/off state of a category moz-toggle on about:preferences#etpCustomize.
        option: a keyword from ``ETP_TOGGLE_OPTIONS``, e.g. "cookies-checkbox".

        The moz-toggle holds its state on the host's ``pressed`` property, which is
        not mirrored onto an attribute, so it has to be read over JS.
        """
        if option not in self.ETP_TOGGLE_OPTIONS:
            raise ValueError(f"Unknown ETP toggle option: {option!r}")
        element_name = self.ETP_TOGGLE_OPTIONS[option]

        def _toggle_state_matches(_):
            toggle = self.get_element(element_name)
            return (
                bool(
                    self.driver.execute_script("return !!arguments[0].pressed;", toggle)
                )
                == pressed
            )

        self.expect(_toggle_state_matches)
        return self

    def get_etp_custom_dropdown_options(self, element_name: str) -> List[str]:
        """
        Return the labels of the selectable options in one of the ETP Customize
        dropdowns. Options that Firefox keeps hidden behind a pref are left out.

        element_name: the inner <select>, e.g. "etp-custom-cookie-behavior-select".
        """
        select = Select(self.get_element(element_name))
        return [
            option.text
            for option in select.options
            if not option.get_attribute("hidden")
        ]

    def open_etp_customize(self) -> BasePage:
        """
        From the Custom ETP level on about:preferences#etp, open the Customize
        subpage (about:preferences#etpCustomize) where the per-category controls live.
        """
        self.click_on("etp-customize-button")
        self.element_visible("etp-custom-tracking-toggle")
        return self

    def _set_etp_toggle(self, element_name: str, enabled: bool) -> None:
        """Set a moz-toggle on the ETP Customize page to the desired on/off state."""
        toggle = self.get_element(element_name)
        is_on = bool(
            self.driver.execute_script("return !!arguments[0].pressed;", toggle)
        )
        if is_on != enabled:
            self.driver.execute_script(
                "arguments[0].shadowRoot.querySelector('button, input').click();",
                toggle,
            )
            self.wait.until(
                lambda _: (
                    bool(
                        self.driver.execute_script(
                            "return !!arguments[0].pressed;", toggle
                        )
                    )
                    == enabled
                )
            )

    def select_trackers_to_block(self, *options):
        """
        Configure Custom ETP blocking on about:preferences (Settings redesign).

        Navigates Privacy -> Advanced -> Custom -> Customize, turns every category
        toggle off, then enables only the requested options. The option keywords are
        kept stable across the old/new UI:
          toggles:  tracking-checkbox, cookies-checkbox, cryptominers-checkbox,
                    known-fingerprints-checkbox, suspected-fingerprints-checkbox
          contexts: tracking-in-all-windows, suspected-fingerprints-in-all-windows,
                    suspected-fingerprints-only-in-private-windows
          cookies:  cookies-isolate-social-media-option
        """
        self.select_etp_level("custom")
        self.open_etp_customize()

        # Reset: turn every category toggle off before enabling the requested ones.
        for element_name in self.ETP_TOGGLE_OPTIONS.values():
            self._set_etp_toggle(element_name, False)

        for option in options:
            if option in self.ETP_TOGGLE_OPTIONS:
                self._set_etp_toggle(self.ETP_TOGGLE_OPTIONS[option], True)
            elif option in self.ETP_CONTEXT_OPTIONS:
                element_name, value = self.ETP_CONTEXT_OPTIONS[option]
                Select(self.get_element(element_name)).select_by_value(value)
            elif option in self.ETP_COOKIE_OPTIONS:
                element_name, value = self.ETP_COOKIE_OPTIONS[option]
                # The cookie-behavior dropdown is disabled until cookie blocking
                # is enabled, so turn the toggle on before setting the value.
                self._set_etp_toggle("etp-custom-cookies-toggle", True)
                Select(self.get_element(element_name)).select_by_value(value)
            else:
                raise ValueError(f"Unknown tracker option: {option!r}")

        sleep(0.25)
        return self

    def set_history_option(self, option: str):
        """
        Set the history option in about:preferences.

        Firefox now renders the history setting as a moz-radio-group rather than
        a menulist. The legacy option keys are now mapped to the matching
        moz-radio data-l10n-id and selected by click.
        """
        history_option_l10n_ids = {
            "remember": "history-remember-option-all2",
            "dontremember": "history-remember-option-never2",
            "custom": "history-remember-option-custom2",
        }
        if option not in history_option_l10n_ids:
            raise ValueError(f"Unknown history option: {option!r}")
        history_radio = self.get_element(
            "history-option-radio", labels=[history_option_l10n_ids[option]]
        )
        history_radio.click()
        return self

    # ---- Payment and Address Management ---------------------------------------------------------
    def verify_cc_json(
        self, cc_info_json: dict, credit_card_fill_obj: CreditCardBase
    ) -> BasePage:
        """
        Does the assertions that ensure all the extracted information (the cc_info_json) is the same
        as the generated fake credit_card_fill_obj data.

        ...

        Attributes
        ----------
        cc_info_json: dict
            JSON representation of the extracted information from a web page
        credit_card_fill_obj: CreditCardBase
            The object that contains all the generated information
        """
        assert cc_info_json["cardNumber"][-4:] == credit_card_fill_obj.card_number[-4:]
        _, year = cc_info_json["expDate"].split("/")
        # Compare two digit year to four-digit
        assert int(year) == int(credit_card_fill_obj.expiration_year) + 2000
        return self

    def verify_cc_edit_saved_payments_profile(
        self, credit_card_fill_obj: CreditCardBase
    ):
        """
        Verify saved payment profile data is the same as generated fake credit_card_fill_obj data.
        Make sure cvv is not displayed.

        Arguments:
            credit_card_fill_obj: CreditCardBase
                The object that contains all the generated information
        """
        self.switch_to_edit_saved_payments_popup_iframe()
        form_container = self.get_element("form-container")
        input_elements = form_container.find_elements(By.TAG_NAME, "input")
        expected_cc_data = [
            int(val) if val.isnumeric() else val
            for val in credit_card_fill_obj.__dict__.values()
        ]
        expected_cvv = int(credit_card_fill_obj.cvv)
        for element in input_elements:
            field_name = element.get_attribute("id")
            if field_name.startswith("cc"):
                field_value = element.get_attribute("value")
                if field_value.isnumeric():
                    field_value = int(field_value)
                assert field_value in expected_cc_data, (
                    f"{(field_name, field_value)} not found in generated data."
                )
                assert field_value != expected_cvv, "CVV is displayed."
        select_elements = form_container.find_elements(By.TAG_NAME, "select")
        for element in select_elements:
            field_name = element.get_attribute("id")
            if field_name.startswith("cc"):
                val = Select(element)
                # Only get the last two digits
                field_value = val.first_selected_option.get_attribute("value")[-2:]
                if field_value.isnumeric():
                    field_value = int(field_value)
                assert field_value in expected_cc_data, (
                    f"{(field_name, field_value)} not found in generated data."
                )
                assert field_value != expected_cvv, "CVV is displayed."
        return self

    def click_edit_on_dialog_element(self):
        """
        Click on edit button on dialog panel
        """
        edit_button = self.get_element(
            "panel-popup-button", labels=["autofill-manage-edit-button"]
        )
        self.expect(EC.element_to_be_clickable(edit_button))
        edit_button.click()
        return self

    def click_add_on_dialog_element(self):
        """
        Click on add button on dialog panel
        """
        add_button = self.get_element(
            "panel-popup-button", labels=["autofill-manage-add-button"]
        )
        self.expect(EC.element_to_be_clickable(add_button))
        add_button.click()
        return self

    def open_and_switch_to_saved_payments_popup(self) -> BasePage:
        """
        Reveal the Saved Payment Methods management list.

        Firefox 154 renders this list inline in about:preferences#privacy (default
        frame) instead of in a dialog iframe, so click its moz-box-button to expand
        the list and stay in the default frame — there is no frame to switch into.
        The button's interactable target is a <button> in its shadow DOM whose host
        has no clickable rect, so use a JS click.
        """
        self.js_click_on("saved-payments-button")
        return self

    def _moz_field_inner(self, host: WebElement) -> WebElement:
        """
        Return the editable inner node of an about:preferences form field.

        Firefox 154 wraps the Saved Payment Methods and Saved Addresses dialog fields
        in ``moz-input-text``, ``moz-textarea`` and ``moz-select`` custom elements whose
        real ``<input>``/``<textarea>``/``<select>`` lives in the shadow DOM (Marionette
        cannot serialize a ShadowRoot, so reach the inner node with ``execute_script``).
        Falls back to the host for plain form fields.
        """
        inner = self.driver.execute_script(
            "return arguments[0].shadowRoot"
            " ? arguments[0].shadowRoot.querySelector('input, select, textarea')"
            " : arguments[0];",
            host,
        )
        if inner is None:
            raise RuntimeError(
                "No inner <input>/<select>/<textarea> found in the shadow root of "
                f"{host.get_attribute('id') or host.tag_name!r}"
            )
        return inner

    def _select_moz_option(self, select_el: WebElement, value: str) -> None:
        """Select an ``<option>`` inside a ``moz-select`` shadow DOM by value, or by
        normalized visible text as a fallback.

        The moz-select option values are region codes (e.g. ``WV``) while sample data
        may carry the full name (``West Virginia``). ``Select.select_by_visible_text``
        can't be used here because it queries by XPath, which does not descend into the
        shadow ``<select>``.

        Match in a single pass over the options and re-select by the matched value.
        Do NOT probe with ``select_by_value(value)`` first: when the value is absent
        (the usual full-name-vs-code case) its underlying ``find_elements`` blocks for
        the entire implicit-wait timeout (10s locally, 30s in CI) before returning
        empty. Iterating ``select.options`` returns a non-empty list immediately, so
        the only ``select_by_value`` we issue is one we know will hit.
        """
        select = Select(select_el)
        target = value.strip().casefold()
        for option in select.options:
            opt_value = option.get_attribute("value")
            opt_text = (option.get_attribute("textContent") or "").strip()
            if opt_value == value or opt_text.casefold() == target:
                select.select_by_value(opt_value)
                return
        raise NoSuchElementException(
            f"No <option> matching value or visible text {value!r}"
        )

    def _set_cc_panel_field(self, field_id: str, value: str | int) -> None:
        """
        Set a single field in the Saved Payment Methods dialog by element id,
        handling both ``moz-input-text`` (inner input) and ``moz-select`` (inner select).
        """
        inner = self._moz_field_inner(self.find_element(By.ID, field_id))
        if inner.tag_name.lower() == "select":
            Select(inner).select_by_value(str(value))
        else:
            inner.clear()
            inner.send_keys(str(value))

    def fill_and_save_cc_panel_information(
        self, credit_card_fill_information: CreditCardBase
    ):
        """
        Takes the sample cc object and fills it into the popup panel in the about:prefs section
        under saved payment methods.

        Arguments:
            credit_card_fill_information: The object containing all the sample data
        """
        self._set_cc_panel_field("cc-number", credit_card_fill_information.card_number)
        self._set_cc_panel_field("cc-name", credit_card_fill_information.name)
        self._set_cc_panel_field(
            "cc-exp-month", int(credit_card_fill_information.expiration_month)
        )
        self._set_cc_panel_field(
            "cc-exp-year", f"20{credit_card_fill_information.expiration_year}"
        )
        self.get_element("save-button").click()

    def add_entry_to_saved_payments(self, cc_data: CreditCardBase):
        """
        Takes the sample AutofillAddressBase object and adds an entry to the saved addresses list.
        Switches the appropriate frames to accommodate the operation.
        Exits after adding entry

        Arguments:
            cc_data: The object containing all the sample data
        """
        # TODO: update tests in tests/form_autofill to follow this pattern
        self.click_on("add-payment")
        self.switch_to_iframe(1)
        self.fill_and_save_cc_panel_information(cc_data)
        self.switch_to_default_frame()
        return self

    def close_dialog_box(self):
        """Close dialog box for saved addresses or payments."""
        self.element_clickable("panel-popup-button", labels=["close-button"])
        self.click_on("panel-popup-button", labels=["close-button"])
        if self.get_element(
            "panel-popup-button", labels=["close-button"]
        ).is_displayed():
            self.click_on("panel-popup-button", labels=["close-button"])
        return self

    def update_cc_field_panel(self, field_name: str, value: str | int) -> BasePage:
        """
        Updates a field in the credit card popup panel in about:prefs
        Change value of the field_name given
        """

        fields = {
            "card_number": "cc-number",
            "expiration_month": "cc-exp-month",
            "expiration_year": "cc-exp-year",
            "name": "cc-name",
        }
        self.switch_to_iframe_context(self.get_element("browser-popup"))
        if field_name not in fields.keys():
            raise ValueError(
                f"{field_name} is not a valid field name for the cc dialog form."
            )
        # Firefox 154 turned these fields into moz-input-text / moz-select custom
        # elements; operate on the inner input/select node in the shadow DOM.
        inner = self._moz_field_inner(self.find_element(By.ID, fields[field_name]))
        if inner.tag_name.lower() == "select":
            select = Select(inner)
            if field_name == "expiration_year":
                year = int(value)
                if year < 100:  # new exp years are all 4-digit
                    year += 2000
                select.select_by_value(str(year))
            else:  # expiration_month, option values are "1".."12"
                select.select_by_value(str(int(value)))
        else:
            inner.clear()
            inner.send_keys(str(value))
        self.get_element("save-button").click()
        return self

    def open_and_switch_to_saved_addresses_popup(self) -> BasePage:
        """
        Reveal the Saved Addresses management list.

        Firefox 154 renders this list inline in about:preferences#privacy (default
        frame) instead of in a dialog iframe, so click its moz-box-button to expand
        the list and stay in the default frame — there is no frame to switch into.
        The button's interactable target is a <button> in its shadow DOM whose host
        has no clickable rect, so use a JS click.
        """
        self.js_click_on("saved-addresses-button")
        return self

    def add_entry_to_saved_addresses(self, address_data: AutofillAddressBase):
        """
        Takes the sample AutofillAddressBase object and adds an entry to the saved addresses list.
        Switches the appropriate frames to accommodate the operation.
        Exits after adding entry

        Arguments:
            address_data: The object containing all the sample data
        """

        self.click_on("add-address")
        self.switch_to_iframe(1)
        self.fill_and_save_address_panel_information(address_data)
        self.switch_to_default_frame()
        return self

    def select_saved_address_entry(self, idx=0):
        """
        Select one of the entries in the saved addresses list.
        """
        self.switch_to_saved_addresses_popup_iframe()
        select_el = Select(self.get_element("address-saved-options"))
        self.double_click(select_el.options[idx])
        return self

    def _get_tile_type(self, tile_type: str, idx=0) -> WebElement:
        """Get data-l10n-args from a saved tile"""
        self.element_visible(f"saved-{tile_type}-entry")
        return self.get_elements(f"saved-{tile_type}-entry")[idx]

    def get_data_from_saved_address(self, idx=0) -> dict:
        """Get data-l10n-args from the saved address card"""
        tile = self._get_tile_type("address", idx)
        json_out = {"name": tile.get_attribute("label")}
        json_out["address"] = tile.get_attribute("description")
        return json_out

    # Field ids of the Saved Addresses add/edit dialog form.
    _ADDRESS_EDIT_FIELD_IDS = (
        "name",
        "organization",
        "street-address",
        "address-level2",
        "address-level1",
        "postal-code",
        "tel",
        "email",
    )

    def _read_saved_entry_edit_fields(
        self, edit_ref: str, field_ids, idx: int = 0
    ) -> dict:
        """Open a saved entry's edit dialog and read its form field values.

        Firefox 154 renders these edit forms in an about:preferences subdialog iframe
        that appears a beat after the (moz-button, no clickable rect) edit control is
        JS-clicked; several ``dialogFrame`` iframes coexist, so switch by locating the
        one that actually contains the form (identified by the first field id) rather
        than by a fixed index. Returns the moz-input/moz-select/moz-textarea values
        keyed by field id.
        """
        probe_field_id = field_ids[0]
        edit_buttons = self.get_elements(edit_ref)
        self.driver.execute_script("arguments[0].click();", edit_buttons[idx])

        def _entered_edit_frame(_):
            self.switch_to_default_frame()
            for frame in self.get_elements("browser-popup"):
                try:
                    self.driver.switch_to.frame(frame)
                except WebDriverException:
                    self.switch_to_default_frame()
                    continue
                if self.driver.execute_script(
                    "return !!document.getElementById(arguments[0]);", probe_field_id
                ):
                    return True
                self.switch_to_default_frame()
            return False

        self.wait.until(_entered_edit_frame)
        values = {}
        for field_id in field_ids:
            try:
                inner = self._moz_field_inner(self.find_element(By.ID, field_id))
                values[field_id] = inner.get_attribute("value")
            except (NoSuchElementException, RuntimeError):
                values[field_id] = None
        self.switch_to_default_frame()
        return values

    def get_stored_address_values(self, idx=0) -> dict:
        """Read a saved address's field values from its edit dialog.

        Firefox 154's saved-address tile shows only a name + address summary, so
        fields such as organization, tel and email are not on the tile and must be
        read from the edit view. Assumes the Saved Addresses management list is
        already revealed (see :meth:`open_and_switch_to_saved_addresses_popup`).
        """
        return self._read_saved_entry_edit_fields(
            "edit-address", self._ADDRESS_EDIT_FIELD_IDS, idx
        )

    # Field ids of the Saved Payment Methods add/edit dialog form.
    _PAYMENT_EDIT_FIELD_IDS = ("cc-number", "cc-name", "cc-exp-month", "cc-exp-year")

    def get_stored_payment_values(self, idx=0) -> dict:
        """Read a saved payment's field values from its edit dialog.

        Firefox 154's saved-payment tile shows only a masked card number and expiry
        (no cardholder name), so the name and the full card number must be read from
        the edit view. Assumes the Saved Payment Methods management list is already
        revealed (see :meth:`open_and_switch_to_saved_payments_popup`).
        """
        return self._read_saved_entry_edit_fields(
            "edit-payment", self._PAYMENT_EDIT_FIELD_IDS, idx
        )

    def get_data_from_saved_payment(self, idx=0) -> dict:
        """Get data-l10n-args from the saved payment card"""
        tile = self._get_tile_type("payment", idx)
        json_out = {"cardNumber": tile.get_attribute("label")}
        exp_date = tile.get_attribute("description")
        json_out["expDate"] = exp_date
        json_out["expMonth"], json_out["expYear"] = exp_date.split("/")
        return json_out

    def _edit_tile(self, tile_type: str, idx=0):
        """Open the edit view of payment or address"""
        tiles = self.get_elements(f"edit-{tile_type}")
        tiles[idx].click()

    def edit_address(self, idx=0):
        """Click the edit button on a given address"""
        self._edit_tile("address", idx)

    def edit_payment(self, idx=0):
        """Click the edit button on a given payment"""
        self._edit_tile("payment", idx)

    def _get_autofill_profiles(self, tile_type: str) -> List[WebElement]:
        """Gets any type of autofill profile, do not use against n=0"""
        self.element_visible(f"saved-{tile_type}-entry")
        return self.get_elements(f"saved-{tile_type}-entry")

    def get_all_saved_cc_profiles(self) -> List[WebElement]:
        """Gets the saved credit card profiles in the cc panel"""
        return self._get_autofill_profiles("payment")

    def get_all_saved_address_profiles(self) -> List[WebElement]:
        """Gets the saved credit card profiles in the cc panel"""
        return self._get_autofill_profiles("address")

    def _confirm_n_profiles(self, tile_type: str, n: int) -> BasePage:
        """Confirm that _n_ profiles of a type exist, where n>0"""
        self.expect(lambda _: len(self._get_autofill_profiles(tile_type)) == n)
        return self

    def confirm_n_addresses(self, n: int) -> BasePage:
        """Confirm that _n_ addresses exist where n>0"""
        return self._confirm_n_profiles("address", n)

    def confirm_n_payments(self, n: int) -> BasePage:
        """Confirm that _n_ payments exist where n>0"""
        return self._confirm_n_profiles("payment", n)

    def extract_address_data_from_saved_addresses_entry(
        self, util: Utilities, region: str = "US"
    ) -> AutofillAddressBase:
        """
        Extracts the data from the saved addresses entry to a AutofillAddressBase object.

        Arguments:
            util: Utility instance
            region: country code in use
        """
        self.switch_to_edit_saved_addresses_popup_iframe()
        fields = {
            "name": "",
            "organization": "",
            "street-address": "",
            "address-level2": "",
            "address-level1": "",
            "postal-code": "",
            "tel": "",
            "country": "",
            "email": "",
        }

        for key in fields.keys():
            el = self.find_element(By.ID, key)
            if el.tag_name == "select":
                fields[key] = Select(el).first_selected_option.text
            else:
                fields[key] = el.get_attribute("value")

        return AutofillAddressBase(
            name=fields.get("name"),
            given_name=fields.get("name", "").split()[0],
            family_name=fields.get("name", "").split()[1],
            organization=fields.get("organization"),
            street_address=fields.get("street-address"),
            address_level_2=fields.get("address-level2"),
            address_level_1=fields.get("address-level1"),
            postal_code=fields.get("postal-code"),
            country=fields.get("country"),
            country_code=region,
            email=fields.get("email"),
            telephone=util.normalize_regional_phone_numbers(fields.get("tel"), region),
        )

    # UI Navigation and Iframe Handling
    def switch_to_edit_saved_payments_popup_iframe(self) -> BasePage:
        """
        Switch to form iframe to edit saved payments.
        """
        self.switch_to_default_frame()
        self.switch_to_iframe_context(self.get_element("browser-popup"))
        return self

    def _dismiss_open_prefs_dialog(self) -> None:
        """
        Close any prefs sub-dialog already showing in the popup iframe.

        The ``browser-popup`` (``.dialogFrame``) element exists even when no
        dialog is open; a dialog that is actually visible has a positive x
        offset. This is a fragile heuristic, kept in one place so the
        popup-dialog helpers don't diverge.
        """
        if self.get_iframe().location["x"] > 0:
            self.click_on("close-dialog")

    def press_button_get_popup_dialog_iframe(self, button_label: str) -> WebElement:
        """
        Returns the iframe object for the dialog panel in the popup after pressing some button that
        triggers a popup
        """
        self._dismiss_open_prefs_dialog()
        self.click_on("prefs-button", labels=[button_label])
        iframe = self.get_element("browser-popup")
        return iframe

    def switch_to_clear_data_dialog(self) -> BasePage:
        """
        Press the clear site data button and switch into the dialog panel's iframe.

        The .dialogFrame element exists before the dialog loads, so switch from the top
        and retry until the dialog's own content is reachable.
        """
        self.scroll_to_element("clear-site-data-button")
        self.click_on("clear-site-data-button")

        def _switched_into_loaded_dialog(_) -> bool:
            self.switch_to_default_frame()
            for frame in self.get_elements("browser-popup"):
                try:
                    self.switch_to_iframe_context(frame)
                    if self.get_elements("cookies-data-checkbox"):
                        return True
                except WebDriverException:
                    pass
                self.switch_to_default_frame()
            return False

        # Don't pay the implicit wait on every miss
        original = self.driver.timeouts.implicit_wait
        self.driver.implicitly_wait(0)
        try:
            self.wait.until(_switched_into_loaded_dialog)
        finally:
            self.driver.implicitly_wait(original)
        return self

    def switch_to_saved_addresses_popup_iframe(self) -> BasePage:
        """
        switch to save addresses popup frame.
        """
        self.switch_to_default_frame()
        self.switch_to_iframe(1)
        return self

    def switch_to_saved_payments_popup_iframe(self) -> BasePage:
        """
        switch to save payments popup frame.
        """
        self.switch_to_default_frame()
        self.switch_to_iframe(1)
        return self

    def switch_to_edit_saved_addresses_popup_iframe(self) -> BasePage:
        """
        Switch to form iframe to edit saved addresses.
        """
        self.switch_to_default_frame()
        self.switch_to_iframe(2)
        return self

    def get_iframe(self) -> WebElement:
        """
        Gets the webelement for the iframe that commonly appears in about:preferences
        """
        return self.get_element("browser-popup")

    def get_and_switch_iframe(self):
        """
        Gets the webelement for the iframe that commonly appears in about:preferences and switches
        to it.
        """
        iframe = self.get_iframe()
        self.switch_to_iframe_context(iframe)
        return self

    def get_password_exceptions_popup_iframe(self) -> WebElement:
        """
        Returns the iframe object for the Password Exceptions dialog panel in the popup.
        """
        # Click on the "Password Exceptions" button
        self.get_element("logins-exceptions").click()
        # Get the iframe element for the popup
        iframe = self.get_element("browser-popup")
        return iframe

    # Data Extraction and Processing
    def set_country_autofill_panel(self, country: str) -> BasePage:
        """Sets the country value in the autofill view.

        Firefox 154 turned the country field into a ``moz-select`` custom element,
        so operate on the inner ``<select>`` in its shadow DOM.
        """
        inner = self._moz_field_inner(self.find_element(By.ID, "country"))
        Select(inner).select_by_value(country)
        return self

    def fill_and_save_address_panel_information(
        self, address_data: AutofillAddressBase
    ) -> BasePage:
        """
        Takes the sample AutofillAddressBase object and fills it into the popup panel in the
        about:prefs section
        under saved addresses methods.

        Arguments:
            address_data: The object containing all the sample data
        """
        fields = {
            "name": address_data.name,
            "organization": address_data.organization,
            "street-address": address_data.street_address,
            "address-level2": address_data.address_level_2,
            "address-level1": address_data.address_level_1,
            "postal-code": address_data.postal_code,
            "tel": address_data.telephone,
            "email": address_data.email,
        }

        self.set_country_autofill_panel(address_data.country_code)
        form_element = self.get_element("form-container")
        children = [
            x.get_attribute("id")
            for x in form_element.find_elements(By.CSS_SELECTOR, "*")
        ]

        # Firefox 154 wraps these fields in moz-input-text / moz-textarea / moz-select
        # custom elements; write to the inner node in the shadow DOM (falls back to the
        # host for plain inputs). address-level1 (state) is now a moz-select, handled by
        # _select_moz_option (value or visible-text match).
        for key, val in fields.items():
            if key in children:
                inner = self._moz_field_inner(form_element.find_element(By.ID, key))
                if inner.tag_name.lower() == "select":
                    self._select_moz_option(inner, str(val))
                else:
                    inner.send_keys(val)
        self.get_element("save-button").click()
        return self

    def get_cookie_site_data_value(self) -> int | None:
        """
        With the 'Clear browsing data and cookies' popup open,
        returns the <memory used> value of the option for 'Cookies and site data (<memory used>)'.
        The <memory used> value for no cookies is '0 bytes', otherwise values are
        '### MB', or '### KB'
        """
        cookies_checkbox = self.get_element("cookies-data-checkbox")
        self.element_has_attribute(cookies_checkbox, "data-l10n-args")
        cookies_object = cookies_checkbox.get_attribute("data-l10n-args")
        # dictionary holding the cookies amount and unit
        # {amount: "1234", unit: "MB"}
        cookies_amount = json.loads(cookies_object)
        return int(cookies_amount.get("amount"))

    def get_manage_data_site_element(self, site: str) -> WebElement:
        """
        Returns the WebElement for the given site in the manage site data popup
        """
        element = self.get_element("manage-cookies-site", labels=[site])
        return element

    def remove_cookie_site_data(self, cookie_site: str = "", all_sites: bool = False):
        """
        Removes a given site from the manage site data popup
        If all_sites is True, removes all sites from the manage site data popup and check that
        "cookies-manage-data-sitelist" only has one row.
        """
        sites = self.get_elements("children-host-elements")
        if all_sites:
            self.click_on("remove-all-button")
            self.element_exists("cookies-manage-data-sitelist")
            self.element_does_not_exist("children-host-elements")
        else:
            cookie_item = self.get_manage_data_site_element(cookie_site)
            cookie_item.click()
            self.click_on("remove-selected-cookie-button")
            if len(sites) > 1:
                new_sites = self.get_elements("children-host-elements")
                self.expect(lambda _: len(new_sites) == len(sites) - 1)
            else:
                self.element_does_not_exist("children-host-elements")

    def open_autoplay_modal(self) -> BasePage:
        """
        Opens the Autoplay settings modal dialog from the about:preferences#permissionsData page.
        """
        self.open()
        self.element_visible("autoplay-settings-button")
        self.click_on("autoplay-settings-button")
        self.driver.switch_to.frame(self.get_iframe())
        self.click_on("autoplay-settings")
        return self

    def set_autoplay_setting_in_preferences(
        self,
        settings: Literal["allow-audio-video", "block-audio-video", "allow-audio-only"],
    ) -> BasePage:
        """
        Open the Autoplay settings panel and choose a setting for all sites.
        Arguments:
            settings: "allow-audio-video" → Allow Audio and Video, "block-audio-video" →
            Block Audio and Video, "allow-audio-only" → Allow Audio but block Video
        """
        self.open_autoplay_modal()
        self.click_on(settings)
        self.click_on("autoplay-save-changes")
        return self

    # Utility Functions
    def import_bookmarks(self, browser_name: str, platform) -> BasePage:
        """
        Press the import browser data button
        """
        MAX_TRIES = 16

        self.click_on("import-browser-data")
        sleep(2)
        tries = 0

        # Keep cycling through the options until you get it
        # Using keys for most of this because clicking elements is flaky for some reason
        while (
            browser_name.lower()
            not in self.get_element("browser-profile-selector").text.lower()
            and tries < MAX_TRIES
        ):
            self.actions.send_keys(" ").perform()
            for _ in range(tries):
                self.actions.send_keys(Keys.DOWN).perform()
            self.actions.send_keys(" ").perform()
            sleep(1)
            tries += 1

        self.click_on("migration-import-button")
        sleep(1)

        # On Windows, Tab to and use the Skip button
        if platform.lower().startswith("win"):
            for _ in range(2):
                self.actions.send_keys(Keys.TAB).perform()
            self.actions.send_keys(Keys.RETURN).perform()

        # There are two messages that indicate a successful migration
        self.wait.until(
            lambda _: (
                self.get_element("migration-progress-header").text
                in ["Data imported successfully", "Data import complete"]
            )
        )
        self.actions.send_keys(" ").perform()
        return self

    def click_popup_panel_button(self, field: str) -> BasePage:
        """Clicks the popup panel button for the specified field"""
        if self.iframe:
            with self.driver.switch_to.frame(self.iframe):
                self.get_element("panel-popup-button", labels=[field]).click()
        else:
            self.get_element("panel-popup-button", labels=[field]).click()
        return self

    @BasePage.context_content
    def get_app_name_for_mime_type(self, mime_type: str) -> str:
        """
        Return the application name associated with a given MIME type in about:preferences.
        Argument:
            mime_type: the MIME type to look up (e.g., "application/msword").
        """
        # Locate the row for the given MIME type
        mime_type_item = self.get_element("mime-type-item", labels=[mime_type])

        # Find the description element that contains application info
        action_description = self.get_element(
            "mime-type-item-description", parent_element=mime_type_item
        )

        # Parse the JSON data-l10n-args attribute and extract app name
        mime_type_data = json.loads(action_description.get_attribute("data-l10n-args"))
        return mime_type_data["app-name"]

    @BasePage.context_content
    def set_pdf_handling_to_always_ask(self) -> BasePage:
        """
        Set PDF content type handling to "Always ask" in the Applications list.

        Since the Firefox Settings redesign (bug 2043378, ~152/153) the
        Applications handlers moved to about:preferences#downloads and each row's
        action control is a moz-select with moz-option children (no native
        <select>, so Selenium's Select() does not apply). Select the "Always ask"
        option by its stable l10n id and fire change so preferences persists it.
        """
        menu = self.wait.until(lambda _: self.get_element("pdf-actions-menu"))
        self.driver.execute_script(
            """
            const sel = arguments[0];
            const opt = [...sel.querySelectorAll('moz-option')].find(
                o => o.getAttribute('data-l10n-id') === 'applications-always-ask'
            );
            if (!opt) throw new Error('"Always ask" moz-option not found');
            sel.value = opt.getAttribute('value');
            sel.dispatchEvent(new Event('input', { bubbles: true }));
            sel.dispatchEvent(new Event('change', { bubbles: true }));
            """,
            menu,
        )
        # Confirm the control settled on the "Always ask" value before leaving.
        self.wait.until(
            lambda _: self.driver.execute_script(
                "const s = arguments[0];"
                "const o = [...s.querySelectorAll('moz-option')].find("
                "  e => e.getAttribute('data-l10n-id') === 'applications-always-ask');"
                "return o && s.value === o.getAttribute('value');",
                self.get_element("pdf-actions-menu"),
            )
        )
        return self

    @BasePage.context_chrome
    def handle_unknown_content_dialog(self) -> BasePage:
        """
        Wait for the unknown content type dialog to appear and close it with Escape.
        """
        self.wait.until(lambda _: len(self.driver.window_handles) > 1)
        self.driver.switch_to.window(self.driver.window_handles[-1])
        self.wait.until(lambda _: self.get_element("unknown-content-type-dialog"))

        # Close the dialog with Escape
        dialog = self.get_element("unknown-content-type-dialog")
        dialog.send_keys(Keys.ESCAPE)
        return self

    def open_manage_cookies_data_dialog(self) -> BasePage:
        """
        Open the 'Clear data for specific sites' dialog safely.

        Waits for the 'Clear data for..' button to be clickable, clicks it to open
        the dialog, and switches the driver context to the dialog's iframe. After
        calling this method, subsequent element interactions will be within the
        dialog's iframe context.

        Note: This method assumes the about:preferences page is already open.
        Call self.open() first if needed.
        """
        self.element_clickable("prefs-button", labels=["Clear data for specific sites"])
        manage_data_popup = self.press_button_get_popup_dialog_iframe(
            "Clear data for specific sites"
        )
        self.switch_to_iframe_context(manage_data_popup)
        return self

    def uncheck_history_suggestion(self):
        """
        Uncheck the 'historySuggestion' checkbox if it's currently checked.
        """
        checkbox = self.get_element("history-suggestion")
        if checkbox.is_selected():
            checkbox.click()

    def verify_element_is_interactable(
        self, locator: str, text_value: str = None
    ) -> BasePage:
        """Verify that the element with the given locator is interactable."""
        element = self.get_element(locator)
        if element.is_displayed():
            self.scroll_to_element(locator)
            self.element_clickable(locator)
            if text_value:
                self.element_has_text(locator, text_value)
        return self

    def open_clear_cookie_site_and_get_data(self) -> int:
        """
        Open about:preferences#privacy and read the cookies and site data value.
        """
        self.open()
        self.switch_to_clear_data_dialog()
        val = self.get_cookie_site_data_value()
        self.switch_to_default_frame()
        self.close_dialog_box()
        return val

    def open_clear_cookie_site_and_clear_data(self):
        """
        Open about:preferences#privacy and clear cookies and site data.
        """
        self.open()
        self.switch_to_clear_data_dialog()
        self.click_on("clear-data-accept-button")
        self.switch_to_default_frame()

    def wait_for_default_search_engine(self, engine_name: str) -> BasePage:
        """Wait until the UI reflects the selected default search engine."""
        self.wait.until(
            lambda _: self.element_has_text("select-wrapper-button", engine_name)
        )
        return self

    def open_primary_password_popup(self, browser_actions):
        """
        Opens the 'Change Primary Password' popup by checking the checkbox
        and switches to the iframe context.
        """
        self.click_on("use-primary-password")
        popup = self.get_element("browser-popup")
        browser_actions.switch_to_iframe_context(popup)
        return self

    def set_primary_password(self, password):
        """
        Sets a new primary password.
        """
        self.get_element("primary-password-input-field").send_keys(password)
        self.get_element("primary-password-reenter-input-field").send_keys(password)
        self.click_on("submit-password")
        return self

    def accept_alert_and_verify_text(self, expected_text: str):
        """
        Verifies alert text and accepts it.
        """
        alert = self.get_alert()
        assert expected_text in alert.text
        alert.accept()
        return self

    def create_primary_password(self, password: str, alert_text: str, ba):
        """Creates a Primary Password, confirms alert"""
        self.open()
        self.open_primary_password_popup(ba)
        self.set_primary_password(password)
        self.accept_alert_and_verify_text(alert_text)
        return self

    def change_primary_password(
        self, current_password: str, new_password: str, alert_text: str, ba
    ):
        """Changes an existing Primary Password and confirms alert"""
        self.open()
        self.open_change_primary_password_popup(ba)
        self.get_element("current-primary-password").send_keys(current_password)
        self.set_primary_password(new_password)
        self.accept_alert_and_verify_text(alert_text)
        return self

    def open_change_primary_password_popup(self, browser_actions):
        """Opens the Change Primary Password popup and switches to the iframe context"""
        self.click_on("change-primary-password")
        popup = self.get_element("browser-popup")
        browser_actions.switch_to_iframe_context(popup)
        return self

    def select_new_tabs_firefox_home(self) -> BasePage:
        """Selects Firefox Home from the new tabs homepage dropdown"""
        self.js_click_on("homepage-new-tabs-dropdown")
        self.js_click_on("homepage-new-tabs-firefox-home-option")
        return self

    def open_manage_exceptions_dialog(self) -> BasePage:
        """
        Open the ETP "Manage Exceptions" dialog and switch into its popup iframe.

        Must be called from about:preferences#etp (see ``open_etp_settings``).
        After calling this method, subsequent element interactions happen within
        the dialog's iframe context. Call ``self.switch_to_default_frame()``
        afterward to return to the main page.
        """
        self._dismiss_open_prefs_dialog()
        self.js_click_on("manage-exceptions-button")
        self.switch_to_iframe_context(self.get_element("browser-popup"))
        return self

    def remove_all_exceptions_and_save(self) -> BasePage:
        """
        From inside the ETP "Manage Exceptions" dialog iframe, remove every
        exception entry and save the changes. Returns to the default frame.
        """
        self.click_on("remove-all-websites-button")
        self.click_on("exceptions-save-changes-button")
        self.switch_to_default_frame()
        return self

    def open_doh_exceptions_dialog(self) -> BasePage:
        """
        Open the "Website Exceptions for DNS over HTTPS" dialog and switch
        into its popup iframe.
        """
        self._dismiss_open_prefs_dialog()
        self.js_click_on("doh-exceptions-button")
        self.switch_to_iframe_context(self.get_element("browser-popup"))
        return self

    def add_doh_exception(self, domain: str) -> BasePage:
        """
        From inside the DoH exceptions dialog iframe, add a website as an
        exception and save the changes. Returns to the default frame.

        Args:
            domain: website domain to add to the exceptions list
        """
        self.element_visible("doh-exceptions-url-input")
        self.get_element("doh-exceptions-url-input").send_keys(domain)
        self.click_on("doh-exceptions-add-button")
        self.click_on("doh-exceptions-save-changes-button")
        self.switch_to_default_frame()
        return self

    def remove_one_doh_exception(self) -> BasePage:
        """
        From inside the DoH exceptions dialog iframe, remove one website
        exception from the list and save the changes. Returns to the
        default frame.
        """
        self.any_element_visible("children-host-elements")
        self.get_elements("children-host-elements")[0].click()
        self.click_on("doh-exceptions-remove-button")
        self.click_on("doh-exceptions-save-changes-button")
        self.switch_to_default_frame()
        return self

    def remove_all_doh_exceptions(self) -> BasePage:
        """
        From inside the DoH exceptions dialog iframe, remove every website
        exception and save the changes. Returns to the default frame.
        """
        self.element_visible("doh-exceptions-remove-all-button")
        self.click_on("doh-exceptions-remove-all-button")
        self.click_on("doh-exceptions-save-changes-button")
        self.switch_to_default_frame()
        return self

    # ── AI Controls ──────────────────────────────────────────────────────

    def toggle_ai_killswitch_click(self) -> BasePage:
        """
        Click the AI killswitch toggle. When transitioning from unblocked to
        blocked, a confirmation dialog appears; click its "Block" button to
        confirm. The dialog is not shown when re-enabling AI.
        """
        confirm_required = (
            self.get_element("ai-controls-toggle").get_attribute("aria-pressed")
            == "false"
        )
        self.click_on("ai-controls-toggle")
        if confirm_required:
            self.element_visible("ai-controls-disable-dialog-button")
            buttons = self.get_elements("ai-controls-disable-dialog-button")
            block = [el for el in buttons if el.get_attribute("label") == "Block"][0]
            block.click()
        return self

    def expect_ai_killswitch_state(self, pressed=False) -> BasePage:
        """
        Wait for AI killswitch to match expected state
        """
        self.element_attribute_is(
            "ai-controls-toggle", "aria-pressed", str(pressed).lower()
        )
        return self

    def expect_ai_selects_state(self, disabled=False) -> BasePage:
        """
        Wait for AI feature selects to match expected state
        """
        for key in [
            "ai-control-translations-select",
            "ai-control-sidebar-chatbot-select",
        ]:
            if disabled:
                self.element_has_attribute(key, "disabled")
            else:
                self.element_attribute_is_not(key, "disabled", "")
        return self

    def verify_ai_controls_core_elements_visible(self) -> BasePage:
        """
        Verify that the three always-present AI Controls elements are visible
        (the killswitch toggle, the translations select, and the chatbot select).
        """
        self.element_visible("ai-controls-toggle")
        self.element_visible("ai-control-translations-select")
        self.element_visible("ai-control-sidebar-chatbot-select")
        return self

    def navigate_to_ai_controls(self, verify: bool = True) -> BasePage:
        """
        Navigate to the AI Controls preference page.

        Arguments:
            verify: If True (default), assert the three core elements are
                    visible after navigation. Pass False when enterprise
                    policies hide those controls.
        """
        self.driver.get("about:preferences#ai")
        if verify:
            self.verify_ai_controls_core_elements_visible()
        return self

    def get_ai_feature_states(self) -> dict[str, str]:
        """Return the state of each AI feature shown on the page, by select id."""
        return self.driver.execute_script(
            """
            return Object.fromEntries(
              [...document.querySelectorAll(arguments[0])]
                .filter(el => el.checkVisibility())
                .map(el => [el.id, el.value])
            );
            """,
            self.css_selector("ai-control-feature-selects"),
        )

    def get_ai_killswitch_state(self) -> bool:
        """
        Get the current state of the AI killswitch toggle.

        Returns:
            bool: True if AI features are blocked, False otherwise.
        """
        # The toggle reports its state through the aria-pressed attribute (the
        # same signal expect_ai_killswitch_state waits on); "true" means blocked.
        return (
            self.get_element("ai-controls-toggle").get_attribute("aria-pressed")
            == "true"
        )

    def set_ai_blocking(self, block: bool) -> BasePage:
        """
        Set the global AI blocking (killswitch) toggle in AI Controls.

        Note: this writes the pref directly and does NOT run the UI toggle's
        side effects (e.g. flipping extensions.ml.enabled). Use
        toggle_ai_killswitch_click when those side effects must be exercised
        (see C3341331).

        Arguments:
            block: True to block AI enhancements, False to allow them.
        """
        if block != self.get_ai_killswitch_state():
            self.driver.execute_script(
                "Services.prefs.setStringPref('browser.ai.control.default', arguments[0]);",
                "blocked" if block else "available",
            )
            self.expect(lambda _: self.get_ai_killswitch_state() == block)
        return self

    def get_ai_translations_state(self) -> str:
        """
        Get the current state of the AI Translations feature.

        Returns:
            str: Current state ("available" or "blocked")
        """
        return self.get_element("ai-control-translations-select").get_attribute("value")

    def set_ai_translations(self, state: str) -> BasePage:
        """
        Set the AI Translations feature state.

        Note: ai-control-translations-select is a `moz-select` custom element
        (not a native <select>), so selenium.webdriver.support.ui.Select does
        not apply and there is no plain-Selenium equivalent for value-setting.
        We assign .value and dispatch input/change events the way the moz-select
        internals do to trigger the same pref-write path a user click would.

        Arguments:
            state: "available" or "blocked"
        """
        select_elem = self.get_element("ai-control-translations-select")
        self.driver.execute_script(
            """
            const el = arguments[0];
            el.value = arguments[1];
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            """,
            select_elem,
            state,
        )
        # Confirm the moz-select actually wrote through to the backing pref —
        # asserting .value alone would be tautological since we just set it.
        self.expect(
            lambda _: (
                self.driver.execute_script(
                    "return Services.prefs.getStringPref('browser.ai.control.translations', '');"
                )
                == state
            )
        )
        return self

    def get_ai_smart_window_state(self) -> str:
        """
        Get the current state of the Smart Window AI feature.

        Returns:
            str: Current state ("available", "enabled" or "blocked")
        """
        return self.get_element("ai-control-smart-window-select").get_attribute("value")

    def expect_ai_smart_window_state(self, state: str) -> BasePage:
        """
        Wait until the Smart Window select reports `state`.
        """
        self.expect(lambda _: self.get_ai_smart_window_state() == state)
        return self

    def set_ai_smart_window(self, state: str) -> BasePage:
        """
        Set the Smart Window feature state from AI Controls.

        Uses the same value-assign-plus-events approach as
        set_ai_translations, because ai-control-smart-window-select is also a
        `moz-select` custom element rather than a native <select>.

        Arguments:
            state: "available", "enabled" or "blocked"
        """
        select_elem = self.get_element("ai-control-smart-window-select")
        self.driver.execute_script(
            """
            const el = arguments[0];
            el.value = arguments[1];
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            """,
            select_elem,
            state,
        )
        # Confirm the moz-select wrote through to the backing pref rather than
        # just holding the value we assigned.
        self.expect(
            lambda _: (
                self.driver.execute_script(
                    "return Services.prefs.getStringPref('browser.ai.control.smartWindow', '');"
                )
                == state
            )
        )
        return self

    def navigate_to_smart_window_settings(self, verify: bool = True) -> BasePage:
        """
        Navigate to the Personalize Smart Window subpage.

        The model controls also exist on #ai but are hidden there, so callers
        must assert visibility rather than existence.
        """
        self.driver.get("about:preferences#personalizeSmartWindow")
        if verify:
            self.element_visible("smart-window-model-group")
        return self

    def get_smart_window_memory_settings(self) -> dict[str, bool]:
        """Return whether Smart Window learns from "chats" and from "browsing"."""
        return {
            "chats": self.get_element(
                "smart-window-learn-from-chats-checkbox"
            ).get_property("checked"),
            "browsing": self.get_element(
                "smart-window-learn-from-browsing-checkbox"
            ).get_property("checked"),
        }

    def open_manage_memories(self) -> BasePage:
        """Go to Manage memories from the Personalize Smart Window page and wait for it."""
        self.navigate_to_smart_window_settings(verify=False)
        self.click_on("smart-window-manage-memories-button")
        self.element_visible("smart-window-memory-items")
        return self

    def get_saved_memories(self) -> list[str]:
        """Return the summary of each memory listed on Manage memories."""
        return [
            item.get_property("label")
            for item in self.get_elements("smart-window-memory-items")
        ]

    def get_smart_window_models(self) -> list[dict]:
        """Describe every AI model offered, in page order."""
        return [
            {
                "l10n": option.get_attribute("data-l10n-id"),
                "value": option.get_attribute("value"),
                "label": option.get_attribute("label"),
                "description": option.get_attribute("description"),
                "checked": option.get_property("checked"),
            }
            for option in self.get_elements("smart-window-model-options")
        ]

    def get_smart_window_model(self) -> str | None:
        """
        Return the selected model's l10n id, or None if not exactly one is
        checked. Returns rather than asserts: this runs inside expect()'s
        wait, which only retries on NoSuchElementException.
        """
        selected = [m for m in self.get_smart_window_models() if m["checked"]]
        return selected[0]["l10n"] if len(selected) == 1 else None

    def get_smart_window_model_choice(self) -> str:
        """Return the model choice id stored in the backing pref."""
        return self.driver.execute_script(
            "return Services.prefs.getStringPref("
            "'browser.smartwindow.firstrun.modelChoice', '');"
        )

    def expect_smart_window_model(self, l10n_id: str) -> BasePage:
        """Wait until `l10n_id` is the selected AI model."""
        self.expect(lambda _: self.get_smart_window_model() == l10n_id)
        return self

    def set_smart_window_model(self, l10n_id: str) -> BasePage:
        """
        Select an AI model by l10n id, e.g. "smart-window-model-gemini".

        Clicks the radio's top-left, not its centre: the centre lands on the
        description text where a click does nothing.
        """
        option = self.get_element("smart-window-model-option", labels=[l10n_id])
        value = option.get_attribute("value")
        self.driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});", option
        )
        width, height = option.size["width"], option.size["height"]
        ActionChains(self.driver).move_to_element_with_offset(
            option, -(width // 2) + 12, -(height // 2) + 12
        ).click().perform()
        self.expect_smart_window_model(l10n_id)

        # Custom leaves the pref on the previous model until one is configured.
        if l10n_id != CUSTOM_MODEL:
            self.expect(
                lambda _: (
                    self.driver.execute_script(
                        "return Services.prefs.getStringPref("
                        "'browser.smartwindow.firstrun.modelChoice', '');"
                    )
                    == value
                )
            )
        return self

    def cancel_ai_killswitch_click(self) -> BasePage:
        """
        Click the AI killswitch toggle and dismiss the confirmation dialog with
        its "Cancel" button, leaving AI unblocked. Mirrors
        toggle_ai_killswitch_click but exercises the cancel path of the
        "Block all AI enhancements?" prompt.
        """
        self.click_on("ai-controls-toggle")
        self.element_visible("ai-controls-disable-dialog-button")
        buttons = self.get_elements("ai-controls-disable-dialog-button")
        cancel = [el for el in buttons if el.get_attribute("label") == "Cancel"]
        assert cancel, "Cancel button not found in block-AI confirmation dialog"
        cancel[0].click()
        return self

    def has_extensions_ml_api(self) -> bool:
        """Return whether this build still has the WebExtensions ML API and its extensions.ml.enabled pref."""
        # Firefox 164 removed the API and its pref (bug 2030520); a missing pref has type 0, PREF_INVALID.
        return bool(
            self.driver.execute_script(
                "return Services.prefs.getPrefType('extensions.ml.enabled') !== 0;"
            )
        )

    def get_extensions_ml_enabled(self) -> bool:
        """
        Read the extensions.ml.enabled pref, which the AI killswitch flips off
        while blocking. Returns True when the WebExtensions ML API is enabled.
        """
        return bool(
            self.driver.execute_script(
                "return Services.prefs.getBoolPref('extensions.ml.enabled', false);"
            )
        )


class AboutAddons(BasePage):
    """
    The POM for the about:addons page

    Attributes
    ----------
    driver: selenium.webdriver.Firefox
        WebDriver object under test
    """

    URL_TEMPLATE = "about:addons"

    def choose_sidebar_option(self, option: str):
        """
        Clicks the corresponding sidebar option from the about:addons page.
        """
        self.element_clickable("sidebar-options", labels=[option])
        self.click_on("sidebar-options", labels=[option])

    def get_language_addon_list(self):
        """Gets the cards from the about:addons page"""
        addon_list_parent = self.get_element("languages-addon-list")
        return self.get_element(
            "languages-addon-list-card", multiple=True, parent_element=addon_list_parent
        )

    def remove_language_addon(self, lang_code: str) -> BasePage:
        """Deletes an installed language pack from the Languages view.

        Args:
            lang_code: The language code to delete (e.g. 'fr')
        """
        addon_id = f"langpack-{lang_code}@firefox.mozilla.org"
        self.click_on("addon-card-more-options-button", labels=[addon_id])
        self.element_clickable("addon-card-remove-menu-item", labels=[addon_id])
        self.click_on("addon-card-remove-menu-item", labels=[addon_id])
        # Removing a language pack asks for confirmation in a native prompt.
        self.get_alert().accept()
        # Wait for the card to leave the page before removing the next one.
        self.element_does_not_exist("addon-card-more-options-button", labels=[addon_id])
        return self

    def get_theme_background_color(self, nav: Navigation) -> str:
        """
        Return the current background color of the main window's theme area.
        """
        with self.driver.context(self.driver.CONTEXT_CHROME):
            navigation_component = nav.get_element("navigation-background-component")
            return navigation_component.value_of_css_property("background-color")

    def activate_theme(
        self, nav: Navigation, theme_name: str, intended_color: str, perform_assert=True
    ):
        """
        Clicks the theme card and presses enable. Then verifies that the theme is the correct color.

        Attributes
        ----------
        nav: Navigation
            The navigation object
        theme_name: str
            The name of the theme to press
        intended_color: str
            The RGB string that is the intended color of the element
        """
        theme_card = self.get_element("theme-card", labels=[theme_name])
        self.driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});", theme_card
        )
        # Force JS click to bypass Marionette's strict interactability check,
        # which frequently fails on moz-card elements in about:addons.
        self.driver.execute_script("arguments[0].click();", theme_card)

        enable_btn = self.get_element("enable-theme")
        # The button reads "Disable" when the theme is already active, as Dark is on DevEdition
        if enable_btn.get_attribute("innerText") != "Disable":
            # Force JS click here as well to prevent the next step from failing.
            self.driver.execute_script("arguments[0].click();", enable_btn)

        self.expect(
            EC.text_to_be_present_in_element_attribute(
                self.get_selector("enable-theme"), "innerText", "Disable"
            )
        )

        background_color = self.get_theme_background_color(nav)
        if perform_assert:
            assert background_color == intended_color
        else:
            return background_color

    def click_find_more_themes(self) -> BasePage:
        """Clicks the control that opens the AMO themes page in a new tab.

        Under browser.nova.enabled, the default from Fx157 on, CSS hides the
        footer button and the promo card's Explore themes button takes over.
        Older builds show the footer button, so click whichever one this build
        actually displays.
        """

        def displayed_button(_):
            for name in ("find-more-themes-promo-button", "find-more-themes-button"):
                for button in self.get_elements(name):
                    if button.is_displayed():
                        return button
            return False

        self.wait.until(displayed_button).click()
        return self

    def is_devedition(self):
        active_theme_el = self.driver.find_element(
            By.CSS_SELECTOR, ".card.addon[active] h3.addon-name"
        )
        active_theme_name = active_theme_el.text.lower()
        return "dark" in active_theme_name or "developer edition" in active_theme_name

    def enabled_theme_matches(self, expected_theme: str) -> bool:
        """
        Check the enabled theme name against any string.
        """

        enabled_theme = self.get_element("enabled-theme-title").get_attribute(
            "innerText"
        )
        return enabled_theme == expected_theme

    def check_theme_has_changed(self, original_theme: str) -> BasePage:
        """Wait until a different theme is shown as enabled."""
        original_theme = original_theme.strip()
        assert original_theme, "The starting enabled-theme title was empty"

        def enabled_theme_changed(_driver) -> bool:
            try:
                current_theme = (
                    self.get_element("enabled-theme-title").get_attribute("innerText")
                    or ""
                ).strip()
                return bool(current_theme) and current_theme != original_theme
            except (NoSuchElementException, StaleElementReferenceException):
                return False

        self.custom_wait(timeout=30).until(
            enabled_theme_changed,
            message=f"Enabled theme did not change from {original_theme!r}",
        )
        return self
