import hashlib
import io
import json
import zipfile
from urllib.parse import quote

import pytest
import requests
from auto_fxui.locale_setup import check_nightly_langpack_status, nightly_langpack_url
from auto_fxui.page_object import AboutPrefs
from selenium.webdriver import Firefox


@pytest.fixture()
def test_case():
    return "1549409"


LANGUAGES = [("it", "Lingua")]


@pytest.fixture()
def nightly_langpacks(driver: Firefox, browser_name: str):
    """On Nightly, point Firefox at its own language packs, since AMO only has Beta and Release ones."""
    if browser_name != "Nightly":
        return
    results = []
    for locale, _ in LANGUAGES:
        url = nightly_langpack_url(driver, locale)
        response = requests.get(url, timeout=60)
        check_nightly_langpack_status(response)
        sha256 = hashlib.sha256(response.content).hexdigest()
        # Firefox won't install a language pack listed without its ID and version
        with zipfile.ZipFile(io.BytesIO(response.content)) as xpi:
            manifest = json.loads(xpi.read("manifest.json"))
        results.append(
            {
                "guid": manifest["browser_specific_settings"]["gecko"]["id"],
                "target_locale": locale,
                "current_compatible_version": {
                    "version": manifest["version"],
                    "files": [
                        {"platform": "all", "url": url, "hash": f"sha256:{sha256}"}
                    ],
                },
            }
        )
    listing = quote(json.dumps({"results": results}))
    with driver.context(driver.CONTEXT_CHROME):
        # Replace AMO's language pack listing with the one built above, as a
        # data: URL, so about:preferences offers and installs Nightly's packs
        driver.execute_script(
            "Services.prefs.setStringPref('extensions.getAddons.langpacks.url', arguments[0]);",
            f"data:application/json,{listing}",
        )


@pytest.mark.usefixtures("nightly_langpacks")
@pytest.mark.parametrize("shortform, localized_text", LANGUAGES)
def test_language_pack_install_about_preferences(
    driver: Firefox, shortform: str, localized_text: str
):
    """
    C1549409: language packs can be installed from about:preferences and firefox is correctly localized
    """
    # Instantiate objects
    about_prefs = AboutPrefs(driver, category="paneLanguages")

    about_prefs.open()
    about_prefs.set_alternative_language(shortform)

    about_prefs.open()
    about_prefs.element_attribute_contains(
        "browser-language-heading", "label", localized_text
    )
