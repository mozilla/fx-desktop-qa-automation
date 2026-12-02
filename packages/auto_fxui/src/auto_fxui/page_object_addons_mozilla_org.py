import requests
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
)

from .page_base import BasePage

# PLEASE add all AMO page models to this file


class AmoBase(BasePage):
    """
    Shared base class for AMO page models
    """

    @BasePage.context_chrome
    def confirm_addon_install_popup(self) -> BasePage:
        """Confirms the addon install popup by clicking Add then OK"""
        # Wait for the Add button to be shown, a second install still has the old hidden one
        self.custom_wait(timeout=10).until(
            lambda d: d.execute_script(
                "const b = document.querySelector(\"moz-button[label='Add'].popup-notification-primary-button\"); return b && b.getBoundingClientRect().width > 0"
            )
        )
        # Click it via JavaScript
        self.driver.execute_script(
            "document.querySelector(\"moz-button[label='Add'].popup-notification-primary-button\").shadowRoot.querySelector('button#main-button').click()"
        )

        # Wait for the OK button to be shown, then click it via JavaScript
        self.custom_wait(timeout=10).until(
            lambda d: d.execute_script(
                "const b = document.querySelector(\"moz-button[data-l10n-id='popup-notification-default-button2']\"); return b && b.getBoundingClientRect().width > 0"
            )
        )
        self.driver.execute_script(
            "document.querySelector(\"moz-button[data-l10n-id='popup-notification-default-button2']\").shadowRoot.querySelector('button#main-button').click()"
        )
        return self


class AmoThemes(AmoBase):
    """
    POM for AMO Themes
    """

    URL_TEMPLATE = "https://addons.mozilla.org/en-US/firefox/themes"

    def install_recommended_theme(self) -> BasePage:
        """
        Install the first recommended theme.
        """
        self.get_element("recommended-addon").click()
        self.theme_title = self.get_element("theme-title").get_attribute("innerText")
        self.get_element("install-button").click()
        return self


class AmoLanguages(AmoBase):
    """
    POM for AMO Languages
    """

    URL_TEMPLATE = "https://addons.mozilla.org/en-US/firefox/language-tools/"

    def wait_for_language_page_to_load(self) -> BasePage:
        """
        Waits until the language page is loaded
        """
        self.custom_wait(timeout=20).until(
            lambda _: self.get_element("language-addons-title") is not None
        )
        return self

    def click_dictionary_link(self, code: str) -> BasePage:
        """
        Clicks the dictionary link of the language with the given AMO code
        """

        def click_link(_):
            self.click_on("language-addons-dictionary-link", labels=[code])
            return True

        # The table re-renders after it first appears, so click again if the link goes stale
        self.custom_wait(
            timeout=20, ignored_exceptions=[StaleElementReferenceException]
        ).until(click_link)
        return self

    def find_language_row_and_navigate(self, language_label: str) -> BasePage:
        """
        Finds the row that corresponds with the language_label and clicks into it
        """

        def open_subpage(_):
            if self.get_elements("language-addons-subpage-header"):
                return True
            language_row = self.get_element(
                "language-addons-row", labels=[language_label]
            )
            self.get_element(
                "language-addons-row-link", parent_element=language_row
            ).click()
            return False

        # The table re-renders after it first appears and can swallow a click, so click until the subpage opens
        original_wait = self.driver.timeouts.implicit_wait
        self.driver.implicitly_wait(0)
        try:
            self.custom_wait(
                timeout=30,
                poll_frequency=2,
                ignored_exceptions=[
                    NoSuchElementException,
                    StaleElementReferenceException,
                ],
            ).until(open_subpage)
        finally:
            self.driver.implicitly_wait(original_wait)
        return self

    def has_language_pack(self, locale: str) -> bool:
        """Return whether AMO offers a language pack for locale on the running Firefox version."""
        version = self.driver.capabilities["browserVersion"]
        response = requests.get(
            "https://addons.mozilla.org/api/v5/addons/language-tools/",
            params={"app": "firefox", "type": "language", "appversion": version},
            timeout=30,
        )
        response.raise_for_status()
        return any(
            pack.get("target_locale") == locale for pack in response.json()["results"]
        )
