from pathlib import Path

import pytest
import requests
from auto_fxui.browser_object import ContextMenu
from auto_fxui.page_object import AboutAddons, AboutPrefs, AmoLanguages
from selenium.webdriver import Firefox
from selenium.webdriver.common.by import By


@pytest.fixture()
def about_prefs_category():
    # The Preferred language dropdown lives in Settings > Languages.
    return "languages"


@pytest.fixture()
def test_case():
    return "3987579"


@pytest.fixture()
def add_to_prefs_list():
    """Add to list of prefs to set"""
    return [
        ("browser.settings-redesign.enabled", True),
        ("intl.multilingual.enabled", True),
        ("intl.multilingual.downloadEnabled", True),
        ("intl.multilingual.liveReload", True),
    ]


# Row to install, locale code, and part of its Browser language heading.
INSTALL_ROW = "LanguageTools-table-row LanguageTools-lang-it"
INSTALL_LANGUAGE = "it"
INSTALL_HEADING = "Lingua"

# Row to save as a file, and the name to save it under.
DOWNLOAD_ROW = "LanguageTools-table-row LanguageTools-lang-de"
DOWNLOAD_LANGUAGE = "de"
DOWNLOAD_NAME = "deutsch-language-pack.xpi"
DOWNLOAD_REGEX = r"deutsch-language-pack\.xpi"

# AMO has no Nightly language packs, so Nightly uses its own from the archive.
# They work on any platform, and there's no Windows Nightly folder for them.
NIGHTLY_ORIGIN = "https://archive.mozilla.org"
NIGHTLY_XPI_FOLDER = f"{NIGHTLY_ORIGIN}/pub/firefox/nightly/latest-mozilla-central-l10n/linux-x86_64/xpi/"
NIGHTLY_XPI_NAME = "firefox-{version}.{locale}.langpack.xpi"


@pytest.fixture()
def delete_files_regex_string():
    return DOWNLOAD_REGEX


def nightly_xpi_url(version: str, locale: str) -> str:
    """Return the archive URL of Nightly's language pack for locale."""
    return NIGHTLY_XPI_FOLDER + NIGHTLY_XPI_NAME.format(version=version, locale=locale)


def nightly_xpi_link(version: str, locale: str) -> tuple:
    """Return the locator of Nightly's language pack link on the archive folder page."""
    xpi_name = NIGHTLY_XPI_NAME.format(version=version, locale=locale)
    return (By.CSS_SELECTOR, f"a[href$='/{xpi_name}']")


@pytest.fixture()
def require_language_packs(driver: Firefox, browser_name: str):
    """Skip unless both language packs exist: on the archive for Nightly, on AMO otherwise."""
    amo_languages = AmoLanguages(driver)
    version = driver.capabilities["browserVersion"]
    for locale in (INSTALL_LANGUAGE, DOWNLOAD_LANGUAGE):
        if browser_name == "Nightly":
            url = nightly_xpi_url(version, locale)
            # The archive only keeps the newest Nightly's language packs
            if requests.head(url, timeout=30).status_code == 404:
                pytest.skip(f"No Nightly language pack for {version}: {url}")
        elif not amo_languages.has_language_pack(locale):
            pytest.skip(f"AMO has no {locale!r} language pack for {version}")


def allow_installs_from(driver: Firefox, origin: str):
    """Let origin install add-ons without the 'Firefox prevented this site' prompt."""
    with driver.context(driver.CONTEXT_CHROME):
        driver.execute_script(
            """
            const principal =
              Services.scriptSecurityManager.createContentPrincipalFromOrigin(arguments[0]);
            Services.perms.addFromPrincipal(principal, "install", Services.perms.ALLOW_ACTION);
            """,
            origin,
        )


@pytest.mark.usefixtures("require_language_packs")
def test_language_packs_can_be_downloaded_from_about_addons(
    driver: Firefox,
    about_prefs: AboutPrefs,
    browser_name: str,
    downloads_folder: str,
    delete_files,
):
    """
    C3987579 - Language packs can be downloaded from about:addons.
    """
    # Instantiate objects
    amo_languages = AmoLanguages(driver)
    about_addons = AboutAddons(driver)
    context_menu = ContextMenu(driver)

    is_nightly = browser_name == "Nightly"
    version = driver.capabilities["browserVersion"]

    # Install a language pack, with Add to Firefox on AMO.
    if is_nightly:
        allow_installs_from(driver, NIGHTLY_ORIGIN)
        driver.get(NIGHTLY_XPI_FOLDER)
        amo_languages.click_on(nightly_xpi_link(version, INSTALL_LANGUAGE))
    else:
        amo_languages.open()
        amo_languages.wait_for_language_page_to_load()
        amo_languages.find_language_row_and_navigate(INSTALL_ROW)
        amo_languages.click_on("language-addons-subpage-add-to-firefox")
    amo_languages.confirm_addon_install_popup()

    # The language pack shows up in about:addons.
    about_addons.open()
    about_addons.choose_sidebar_option("locale")
    assert len(about_addons.get_language_addon_list()) == 1

    # Find the link to a different language pack.
    if is_nightly:
        driver.get(NIGHTLY_XPI_FOLDER)
        download_link = nightly_xpi_link(version, DOWNLOAD_LANGUAGE)
    else:
        amo_languages.open()
        amo_languages.wait_for_language_page_to_load()
        amo_languages.find_language_row_and_navigate(DOWNLOAD_ROW)
        amo_languages.click_on("language-addons-subpage-version-history")
        download_link = "language-addons-subpage-download-file"

    # Clicking the link starts an install, so save it with the context menu.
    saved_xpi = Path(downloads_folder) / DOWNLOAD_NAME
    amo_languages.install_mock_file_picker(str(saved_xpi))
    try:
        amo_languages.scroll_to_element(download_link)
        amo_languages.context_click(download_link)
        context_menu.click_and_hide_menu("context-menu-save-link")
        amo_languages.wait_for_mock_file_picker()
    finally:
        amo_languages.cleanup_mock_file_picker()
    # Firefox makes an empty file first, so wait for it to fill up.
    amo_languages.expect(lambda _: saved_xpi.exists() and saved_xpi.stat().st_size > 0)

    # Switch to the installed language from the Preferred language dropdown.
    about_prefs.open()
    about_prefs.set_alternative_language(INSTALL_LANGUAGE, wait_for_ui=True)
    about_prefs.element_attribute_contains(
        "browser-language-heading", "label", INSTALL_HEADING
    )
    about_prefs.element_visible("browser-language-fallback")
