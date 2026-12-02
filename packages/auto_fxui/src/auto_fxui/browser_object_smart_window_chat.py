import re

from .browser_object_smart_bar import SmartBar
from .browser_object_smart_window import AI_WINDOW_MODULE, CHAT_DOCUMENT_JS
from .page_base import BasePage

# MESSAGE_ROLE.USER and MESSAGE_ROLE.TOOL in the conversation model.
USER_ROLE = 0
TOOL_ROLE = 3

# uiTypes of the cards the assistant shows when it asks before grouping or
# closing tabs, and of the card that shows an action's result (it replaces
# the first once the user confirms).
TAB_GROUP_CONFIRMATION = "tab-group-confirmation"
TAB_CLOSE_CONFIRMATION = "website-confirmation"
TAB_ACTION_CONFIRMATIONS = (TAB_GROUP_CONFIRMATION, TAB_CLOSE_CONFIRMATION)
ACTION_RESULT = "ai-action-result"

# How the model names a tab in tool calls: §url_token: LOCALHOST_LASAGNA_HTML_1§
URL_TOKEN_RE = re.compile(r"§url_token:\s*([A-Z0-9_]+_\d+)§")

# Tool calls make a turn several LLM round trips; record and live modes wait
# on the real service for each.
TURN_TIMEOUT = 120


# The messages render in <browser id="aichat-browser">, a remote
# about:aichatcontent page: chrome JS can't read its DOM and Selenium can't
# switch to it. A one-off frame script runs the code there and posts the
# result back. Resolves to {value: null} if the chat page isn't there yet.
_RUN_IN_CHAT = r"""
const [body, args] = arguments;
const done = arguments[arguments.length - 1];
const aw = aiWindow();
const chat = aw && aw.shadowRoot &&
  aw.shadowRoot.querySelector("#aichat-browser");
if (!chat || !chat.messageManager) {
  done({ value: null });
  return;
}
const mm = chat.messageManager;
const name = "starfox:chat-script:" + Math.random();
mm.addMessageListener(name, function listener(msg) {
  mm.removeMessageListener(name, listener);
  done(msg.data);
});
const frameScript = `
  (async () => {
    try {
      const args = ${JSON.stringify(args)};
      const value = await (async () => { ${body} })();
      sendAsyncMessage(${JSON.stringify(name)}, { value });
    } catch (e) {
      sendAsyncMessage(${JSON.stringify(name)}, { error: String(e) });
    }
  })();
`;
mm.loadFrameScript(
  "data:application/javascript;charset=utf-8," + encodeURIComponent(frameScript),
  false
);
"""

_CARD_JS = """
function confirmationCard() {
  const chat = content.document.querySelector(sel["chat-content"]);
  return chat && chat.shadowRoot &&
    chat.shadowRoot.querySelector(sel["tab-confirmation-card"]);
}
"""


class SmartWindowChat(BasePage):
    """
    Browser Object Model for the Smart Window's AI chat conversation.

    Open the chat first (SmartBar.open_smart_bar() or open_full_page_chat()),
    then talk with send(), which returns once the assistant has answered.
    """

    URL_TEMPLATE = "about:blank"

    @BasePage.context_chrome
    def _ai_window_script(self, body: str, *args):
        return self.driver.execute_script(
            CHAT_DOCUMENT_JS + self.js_selectors() + body, *args
        )

    @BasePage.context_chrome
    def _chat_script(self, body: str, *args):
        """
        Run `body`, the inside of an async function, in the chat page and
        return its result (None if the page hasn't loaded). There `content`
        is the page's window, `args` has the extra arguments and `sel` has this
        model's selectors.
        """
        result = self.driver.execute_async_script(
            CHAT_DOCUMENT_JS + _RUN_IN_CHAT, self.js_selectors() + body, list(args)
        )
        if "error" in result:
            raise AssertionError(f"Script in the chat page failed: {result['error']}")
        return result["value"]

    # ── Sending ──────────────────────────────────────────────────────────

    def send(self, text: str) -> BasePage:
        """
        Send `text` from the Smart Bar and wait until the assistant has
        answered it, tool calls included.

        For a test that has to act while the assistant is still answering,
        use SmartBar.submit_chat() and expect_turn_complete() instead.
        """
        turn = self.get_sent_count() + 1
        SmartBar(self.driver).submit_chat(text)
        self.expect_turn_complete(turn)
        return self

    def send_typed(self) -> BasePage:
        """Send what's already in the Smart Bar, mentions included, and wait for the answer."""
        smart_bar = SmartBar(self.driver)
        if smart_bar.get_action() != "chat":
            raise AssertionError(
                f"The Smart Bar would {smart_bar.get_action()!r}, not send to chat"
            )
        turn = self.get_sent_count() + 1
        smart_bar.submit()
        # Firefox clears the Smart Bar once the message is sent; this fails fast if Enter was lost.
        smart_bar.expect_smart_bar_text("")
        self.expect_turn_complete(turn)
        return self

    def get_sent_count(self) -> int:
        """Return how many messages the user has sent in this conversation."""
        return self._ai_window_script(
            "const aw = aiWindow();"
            "const c = aw && aw.conversation;"
            "return c ? c.messages.filter(m => m.role === arguments[0]).length : 0;",
            USER_ROLE,
        )

    # ── Turn state ───────────────────────────────────────────────────────

    def is_turn_complete(self, turn: int = 1) -> bool:
        """
        Report whether `turn` messages have been sent and the assistant has
        finished answering the last, tool calls included. Counting messages
        keeps a follow-up's wait from passing on the earlier turn.
        """
        return bool(
            self._ai_window_script(
                "const aw = aiWindow();"
                "const c = aw && aw.conversation;"
                "return !!c && !aw.isGenerating &&"
                "  c.messages.filter(m => m.role === arguments[0]).length >= arguments[1];",
                USER_ROLE,
                turn,
            )
        )

    def expect_turn_complete(self, turn: int = 1) -> BasePage:
        """
        Wait until the assistant has finished answering message number
        `turn` of the conversation.
        """
        self.custom_wait(timeout=TURN_TIMEOUT).until(
            lambda _: self.is_turn_complete(turn),
            message=f"The assistant never finished turn {turn}",
        )
        return self

    # ── Messages ─────────────────────────────────────────────────────────

    def get_messages(self) -> list[dict]:
        """
        Return the messages shown in the chat, oldest first.

        Returns
        -------
        list[dict]
            Each with role ("user" or "assistant"), text, and complete (False
            while a reply is still streaming in).
        """
        return (
            self._chat_script("""
                const chat = content.document.querySelector("ai-chat-content");
                if (!chat || !chat.shadowRoot) return [];
                return [...chat.shadowRoot.querySelectorAll("ai-chat-message")]
                  .map(m => ({
                    role: m.dataset.messageRole,
                    text: (m.shadowRoot || m).textContent.replace(/\\s+/g, " ").trim(),
                    complete: m.hasAttribute("complete"),
                  }));
            """)
            or []
        )

    def get_last_reply(self) -> str | None:
        """Return the newest assistant message's text, or None if there is none."""
        replies = [m["text"] for m in self.get_messages() if m["role"] == "assistant"]
        return replies[-1] if replies else None

    # ── Applied memories ─────────────────────────────────────────────────

    # The newest reply's "Memories used" button, or undefined when that reply
    # used no memories (Firefox then renders the button without a trigger).
    _APPLIED_MEMORIES_JS = """
        const chat = content.document.querySelector("ai-chat-content");
        const footer = chat && chat.shadowRoot && [...chat.shadowRoot
          .querySelectorAll("assistant-message-footer")].pop();
        const last = footer && footer.shadowRoot &&
          footer.shadowRoot.querySelector("applied-memories-button");
        const button = last && last.shadowRoot &&
          last.shadowRoot.querySelector(".memories-trigger") ? last : undefined;
    """

    def get_applied_memories(self) -> list[str]:
        """Return the memories the newest reply's "Memories used" panel lists."""
        return (
            self._chat_script(
                self._APPLIED_MEMORIES_JS
                + """
                if (!button) return [];
                // The frame script can't see the items' label property directly.
                return [...button.shadowRoot.querySelectorAll(".memories-list-item")]
                  .map(item => item.wrappedJSObject.label);
                """
            )
            or []
        )

    def open_applied_memories(self) -> BasePage:
        """Click the newest reply's "Memories used" button and wait for its panel."""
        self.expect(
            lambda _: self._chat_script(
                self._APPLIED_MEMORIES_JS
                + """
                if (!button) return false;
                const popover = button.shadowRoot.querySelector(".popover");
                if (!popover) return false;
                if (popover.classList.contains("open")) return true;
                button.shadowRoot.querySelector(".memories-trigger").click();
                return false;
                """
            )
        )
        return self

    # ── Tool actions ─────────────────────────────────────────────────────

    def get_tool_ui_types(self) -> list[str]:
        """
        Return the uiType of each tool result shown in the chat, oldest first,
        e.g. "tab-group-confirmation" for a card waiting on the user.
        """
        return self._ai_window_script(
            "const aw = aiWindow();"
            "const c = aw && aw.conversation;"
            "return c ? c.messages.filter(m => m.toolUIData)"
            "  .map(m => m.toolUIData.uiType) : [];"
        )

    def get_tool_results(self, name: str) -> list:
        """
        Return what Firefox sent back to the model for each call to tool
        `name`, oldest first.
        """
        return self._ai_window_script(
            "const aw = aiWindow();"
            "const c = aw && aw.conversation;"
            "return c ? c.messages"
            "  .filter(m => m.role === arguments[0] && m.content?.name === arguments[1])"
            "  .map(m => m.content.body) : [];",
            TOOL_ROLE,
            name,
        )

    def get_last_tool_ui_type(self) -> str | None:
        """Return the newest tool result's uiType, or None if there is none."""
        ui_types = self.get_tool_ui_types()
        return ui_types[-1] if ui_types else None

    def confirm_action(self) -> BasePage:
        """
        Click Confirm on the card the assistant is waiting on, and wait until
        Firefox has acted on it, which replaces the card with its result.
        """
        waiting = self.get_last_tool_ui_type()

        def _confirmed(_) -> bool:
            # Checked before each click, so a click that landed isn't repeated.
            if self.get_last_tool_ui_type() != waiting:
                return True
            # Retried, because a click that lands before the card is ready is
            # dropped.
            self._click_confirm()
            return False

        self.wait.until(
            _confirmed, message=f"Confirm on the {waiting} card never took effect"
        )
        return self

    def _click_confirm(self) -> bool:
        """Click the waiting card's Confirm button, if it's there yet."""
        return self._chat_script("""
            const chat = content.document.querySelector("ai-chat-content");
            const card = chat && chat.shadowRoot &&
              chat.shadowRoot.querySelector("ai-website-confirmation");
            const button = card && card.shadowRoot && card.shadowRoot
              .querySelector("moz-button[type='primary']:not([disabled])");
            if (!button) return false;
            button.click();
            return true;
        """)

    def undo_last_action(self) -> BasePage:
        """Click Undo on the newest action result card."""
        # Retried, because a click before the card is ready is dropped.
        self.wait.until(
            lambda _: self._click_undo(),
            message="The action result card never showed an Undo button",
        )
        return self

    def _click_undo(self) -> bool:
        """Click the newest Undo button on an action's result, if it's there yet."""
        # Undo can be on either card: after closing tabs it is on the confirmation card.
        return self._chat_script("""
            const hits = [];
            (function walk(node, depth) {
              if (!node || depth > 12) return;
              for (const el of node.querySelectorAll("*")) {
                if (el.matches("moz-button.action-confirmation-undo, moz-button.action-result-undo")) {
                  hits.push(el);
                }
                if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
              }
            })(content.document, 0);
            const button = hits[hits.length - 1];
            if (!button) return false;
            button.click();
            return true;
        """)

    def confirm_tab_action_if_asked(self) -> BasePage:
        """
        Confirm the tab grouping or closing if the assistant asked first.
        Asking is the model's choice (manage_tabs' ask_confirmation), so a
        recording can take either path.
        """
        # The card can arrive just after the turn ends, so wait for it first.
        self.expect(
            lambda _: (
                self.get_last_tool_ui_type()
                in (*TAB_ACTION_CONFIRMATIONS, ACTION_RESULT)
            )
        )
        if self.get_last_tool_ui_type() in TAB_ACTION_CONFIRMATIONS:
            self.confirm_action()
        return self

    # ── Saved conversations ──────────────────────────────────────────────

    @BasePage.context_chrome
    def get_saved_conversation_ids(self) -> list[str]:
        """Return the ids of the conversations in the chat store, newest first."""
        return self.driver.execute_async_script(
            f"""
            const done = arguments[arguments.length - 1];
            const {{ AIWindow }} = ChromeUtils.importESModule("{AI_WINDOW_MODULE}");
            AIWindow.chatStore.chatHistoryView(1, 100, "desc")
              .then(rows => done(rows.map(r => r.convId)));
            """
        )

    def expect_saved_conversations(self, count: int) -> BasePage:
        """Wait until the chat store holds `count` conversations."""
        self.expect(lambda _: len(self.get_saved_conversation_ids()) == count)
        return self

    @BasePage.context_chrome
    def set_conversation_age(self, conversation_id: str, days: int) -> BasePage:
        """Make a saved conversation's last update `days` days ago."""
        self.driver.execute_async_script(
            f"""
            const [id, days, done] = arguments;
            const {{ AIWindow }} = ChromeUtils.importESModule("{AI_WINDOW_MODULE}");
            const then = Date.now() - days * 86400000;
            AIWindow.chatStore.connection
              .execute(
                "UPDATE conversation SET updated_date = :then WHERE conv_id = :id",
                {{ then, id }}
              )
              .then(() => done(true));
            """,
            conversation_id,
            days,
        )
        return self

    # ── URL tokens ───────────────────────────────────────────────────────

    def get_url_tokens(self) -> dict[str, str]:
        """Return the conversation's URL tokens, each mapped to its URL."""
        return dict(
            self._ai_window_script(
                "const aw = aiWindow();"
                "return aw && aw.conversation ? [...aw.conversation.tokenToUrl] : [];"
            )
        )

    def resolve_url_tokens(self, items: list[str]) -> list[str]:
        """
        Turn the URL tokens a tool call names tabs by into their URLs. Items
        that aren't known tokens are returned as they are.
        """
        urls = self.get_url_tokens()
        resolved = []
        for item in items:
            match = URL_TOKEN_RE.search(item)
            resolved.append(urls.get(match.group(1), item) if match else item)
        return resolved

    # ── Tab confirmation card ────────────────────────────────────────────

    @staticmethod
    def url_token(page: str) -> str:
        """Return the URL token the model names a tab served from `page` by."""
        return f"§url_token: LOCALHOST_{page.upper().replace('.', '_')}_1§"

    def get_confirmation_tabs(self) -> list[dict]:
        """Return the waiting card's tabs, each with its label and whether it is ticked."""
        return (
            self._chat_script(
                _CARD_JS
                + """
                const card = confirmationCard();
                if (!card || !card.shadowRoot) return [];
                return [...card.shadowRoot.querySelectorAll(sel["tab-confirmation-row"])]
                  .map(row => ({
                    label: row.shadowRoot?.querySelector(sel["tab-confirmation-checkbox"])
                      ?.getAttribute("label") ?? "",
                    checked: row.hasAttribute("checked"),
                  }));
            """
            )
            or []
        )

    def set_confirmation_tab_checked(self, label: str, checked: bool) -> BasePage:
        """Tick or untick the card's tab whose label contains `label`, and wait for the card to show it."""

        def _set(_) -> bool:
            match = [t for t in self.get_confirmation_tabs() if label in t["label"]]
            if not match:
                return False
            if match[0]["checked"] == checked:
                return True
            self._chat_script(
                _CARD_JS
                + """
                const [label] = args;
                const card = confirmationCard();
                if (!card?.shadowRoot) return;
                const row = [...card.shadowRoot.querySelectorAll(sel["tab-confirmation-row"])]
                  .find(r => r.shadowRoot?.querySelector(sel["tab-confirmation-checkbox"])
                    ?.getAttribute("label")?.includes(label));
                row?.shadowRoot?.querySelector(sel["tab-confirmation-checkbox"])
                  ?.shadowRoot?.querySelector(sel["tab-confirmation-checkbox-input"])?.click();
                """,
                label,
            )
            return False

        self.wait.until(_set, message=f"Couldn't set {label!r} checked={checked}")
        return self

    def cancel_confirmation(self) -> BasePage:
        """Click the card's close button, and wait for the card to be replaced."""
        waiting = self.get_last_tool_ui_type()

        def _cancelled(_) -> bool:
            if self.get_last_tool_ui_type() != waiting:
                return True
            self._chat_script(
                _CARD_JS
                + """
                const card = confirmationCard();
                const button = card && card.shadowRoot &&
                  card.shadowRoot.querySelector(sel["tab-confirmation-close-button"]);
                if (button) button.click();
                """
            )
            return False

        self.wait.until(_cancelled, message=f"The {waiting} card was never cancelled")
        return self

    def get_cancelled_label(self) -> str | None:
        """Return the text shown where a cancelled card was, or None if there is none."""
        return self._chat_script("""
            const chat = content.document.querySelector(sel["chat-content"]);
            const label = chat && chat.shadowRoot &&
              chat.shadowRoot.querySelector(sel["cancelled-label"]);
            return label && label.textContent.trim() ? label.textContent.trim() : null;
        """)

    def expect_cancelled(self) -> BasePage:
        """Wait until the chat shows its request-cancelled text."""
        self.wait.until(
            lambda _: self.get_cancelled_label(),
            message="The chat never showed the cancelled text",
        )
        return self
