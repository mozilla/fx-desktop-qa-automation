from datetime import datetime

import pytest
from auto_fxui.page_object import AboutLogins
from selenium.webdriver import Firefox

# Shared password used on both breached and vulnerable accounts.
SHARED_PASSWORD = "SharedPass123!"

BREACHED_ORIGIN = "http://artvalue.com"
BREACHED_USERNAME = "breached_user"
# Before artvalue.com's breach date, so Firefox flags the login as breached.
BREACHED_DATE = datetime(2010, 1, 1)

VULNERABLE_ORIGIN = "https://example.com"
VULNERABLE_USERNAME = "vulnerable_user"
VULNERABLE_MESSAGE = (
    "This password has been used on another account that was likely in a data "
    "breach. Reusing credentials puts all your accounts at risk. Change this password."
)

EXISTING_LOGINS = [
    ("https://example.org", "user1", "password1"),
    ("https://example.net", "user2", "password2"),
]


@pytest.fixture()
def test_case():
    return "2241516"


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("signon.management.page.breach-alerts.enabled", True),
        ("signon.management.page.vulnerable-passwords.enabled", True),
    ]


def test_vulnerable_password_banner_display_for_vulnerable_account(driver: Firefox):
    """
    C2241516 - The Vulnerable Password banner shows the right alert for a login
    that reuses a breached site's password.
    """
    # Instantiate objects
    about_logins = AboutLogins(driver)

    # Setup existing logins
    for origin, username, password in EXISTING_LOGINS:
        about_logins.save_login(origin, username, password)

    # Save breached login
    about_logins.save_login(
        BREACHED_ORIGIN,
        BREACHED_USERNAME,
        SHARED_PASSWORD,
        password_changed=BREACHED_DATE,
    )

    # Save vulnerable login
    about_logins.save_login(VULNERABLE_ORIGIN, VULNERABLE_USERNAME, SHARED_PASSWORD)

    about_logins.open()

    # wait until the vulnerable login is displayed
    about_logins.element_attribute_contains(
        "login-list-item-by-username",
        "class",
        "vulnerable",
        labels=[VULNERABLE_USERNAME],
    )
    about_logins.select_login(VULNERABLE_USERNAME)

    # Verify the banner, its key icon and title
    about_logins.element_visible("vulnerable-password-alert")
    about_logins.element_visible("vulnerable-alert-icon")
    about_logins.element_attribute_contains(
        "vulnerable-alert-icon", "src", "vulnerable-password.svg"
    )
    about_logins.element_has_text("vulnerable-alert-title", "Vulnerable Password")

    # Verify the Learn more link
    about_logins.element_visible("vulnerable-alert-learn-more")
    about_logins.element_has_text("vulnerable-alert-learn-more", "Learn more")

    # Verify the message and the link to the vulnerable login's site
    about_logins.element_has_text("vulnerable-alert-text", VULNERABLE_MESSAGE)
    about_logins.element_has_text("vulnerable-alert-link", f"Go to {VULNERABLE_ORIGIN}")
    about_logins.element_attribute_contains(
        "vulnerable-alert-link", "href", VULNERABLE_ORIGIN
    )
    link = about_logins.get_element("vulnerable-alert-link")
    assert "underline" in link.value_of_css_property("text-decoration-line")
