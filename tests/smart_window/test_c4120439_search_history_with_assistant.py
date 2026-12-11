"""
C4120439 - Verify that the user can search in history using the Assistant chat
Asked for yesterday's pages about shoes, the assistant searches history and
lists them; Firefox shows them as a grid with icons, and one can be opened.
"""

from datetime import date, datetime, time, timedelta

import pytest
from auto_fxui.browser_object import SmartBar, SmartWindow, SmartWindowChat
from auto_fxui.classes.recording import Recording, chat_reply, tool_call
from selenium.webdriver import Firefox

PROMPT = "Find the pages related to shoes from yesterday."
YESTERDAYS_SHOES = {
    "running_shoes.html": "The best running shoes of the year",
    "trail_shoes.html": "Trail shoes buying guide",
}


@pytest.fixture()
def test_case():
    return "4120439"


def test_search_history_with_assistant(
    driver: Firefox,
    smart_window_chat: SmartWindowChat,
    active_smart_window: SmartWindow,
    built_replies: Recording,
    tab_pages,
):
    """
    C4120439 - Verify that the user can search in history using the Assistant chat
    """
    yesterday = date.today() - timedelta(days=1)
    shoes = dict(zip(tab_pages(list(YESTERDAYS_SHOES)), YESTERDAYS_SHOES.values()))
    [lasagna] = tab_pages(["lasagna.html"])
    [older_shoes] = tab_pages(["shoe_sale.html"])
    active_smart_window.add_history(
        {**shoes, lasagna: "Lasagna"}, datetime.combine(yesterday, time(12))
    )
    active_smart_window.add_history(
        {older_shoes: "Shoe sale: half price sneakers"},
        datetime.combine(yesterday - timedelta(days=2), time(12)),
    )

    built_replies.add(
        tool_call(
            PROMPT,
            "search_browsing_history",
            {
                "searchTerm": "shoes",
                "startTs": f"{yesterday}T00:00:00",
                "endTs": f"{yesterday}T23:59:59",
            },
        )
    )
    listing = "\n".join(f"- [{title}]({url})" for url, title in shoes.items())
    built_replies.add(
        chat_reply(
            PROMPT, f"Here are yesterday's shoe pages:\n\n{listing}", tool_results=1
        )
    )
    chat = smart_window_chat

    SmartBar(driver).open_full_page_chat()
    chat.send(PROMPT)

    # Firefox, not the reply, picks the pages: only yesterday's shoe pages match.
    [found] = chat.get_tool_results("search_browsing_history")
    assert sorted(r["url"] for r in found["results"]) == sorted(shoes)

    results = chat.get_history_results()
    assert {r["url"]: r["title"] for r in results} == shoes
    assert all(r["icon"] for r in results), f"A result has no icon: {results}"

    page = results[0]["url"]
    chat.open_history_result(page)
    # Firefox opens chat links in a tab of their own, which it brings to the front.
    active_smart_window.expect(
        lambda _: active_smart_window.get_selected_tab_url() == page
    )
