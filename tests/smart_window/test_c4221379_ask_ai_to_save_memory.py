"""
C4221379 - Verify that the user can ask the AI to save memories
Asked to remember something, the assistant saves it as a memory, which is
listed on Manage memories and shown as used by a later reply.
"""

import pytest
from auto_fxui.browser_object import SmartBar, SmartWindow, SmartWindowChat
from auto_fxui.classes.recording import Recording, chat_reply, tool_call
from auto_fxui.page_object import AboutPrefs
from selenium.webdriver import Firefox

REMEMBER = "Remember that I like movies and video games."
MEMORY = "Likes movies and video games"
PLAN = "Can you suggest a plan for my weekend?"
PLAN_REPLY = "How about a movie night on Saturday and a gaming session on Sunday?"


@pytest.fixture()
def test_case():
    return "4221379"


def test_ask_ai_to_save_memory(
    driver: Firefox,
    smart_window_chat: SmartWindowChat,
    active_smart_window: SmartWindow,
    built_replies: Recording,
):
    """
    C4221379 - Verify that the user can ask the AI to save memories
    """
    built_replies.add(
        tool_call(
            REMEMBER,
            "add_memory",
            {"memorySummary": MEMORY, "containsPersonallyIdentifiableInfo": False},
        )
    )
    built_replies.add(
        chat_reply(REMEMBER, "Got it, I'll remember that.", tool_results=1)
    )
    chat = smart_window_chat

    SmartBar(driver).open_full_page_chat()
    chat.send(REMEMBER)
    stored = active_smart_window.get_stored_memories()
    assert [m["summary"] for m in stored] == [MEMORY]

    # A reply marks the memories it used with their ids. The earlier
    # add_memory result still counts as one tool round in this conversation.
    cited = f"{PLAN_REPLY} §existing_memory: {stored[0]['id']}§"
    built_replies.add(chat_reply(PLAN, cited, tool_results=1))
    chat.send(PLAN)
    assert chat.get_last_reply() == PLAN_REPLY
    chat.open_applied_memories()
    assert chat.get_applied_memories() == [MEMORY]

    # Settings has to open in the chat's tab, the one in front.
    active_smart_window.switch_to_new_tab()
    about_prefs = AboutPrefs(driver, category="ai")
    about_prefs.open_manage_memories()
    about_prefs.expect(lambda _: about_prefs.get_saved_memories() == [MEMORY])
