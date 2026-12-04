# Smart Window Mock Server

Smart Window chat tests never talk to the real LLM service (MLPA). Firefox sends its chat
and web search requests to a local mock server, which answers with responses recorded
earlier. Tests get the same replies on every run, need no account, and take seconds.

```
test → BOMs (SmartBar, SmartWindowChat, TabBar) → Firefox
Firefox ──(endpoint prefs)──► MockServer ──► replay: data/recordings/... JSON
                                       └──► record / live: stage MLPA, with your token
```

Everything Firefox does with a reply is still real: running tools, showing cards, grouping
tabs, rendering. Only the model's replies come from the recording.

## Get started

Run the existing chat tests. No token or setup is needed:

```bash
pytest tests/smart_window/test_c4120489_continue_conversation_in_sidebar.py
pytest tests/smart_window/test_c4438277_group_related_tabs.py
```

pytest starts the mock server itself (the `mock_server_session` fixture), one per parallel
worker on a random port, and stops it at the end. There is nothing to start by hand, in CI or
locally.

## Modes

`--mock-mode` picks how the mock server answers. Leave it out and you get `replay`.

| Mode | What it does | Use it for |
|---|---|---|
| `replay` (default) | Serves the test's recording | Everyday runs, the pre-commit hook, CI |
| `record` | Forwards to stage MLPA and saves the responses as the recording | A new chat test, or when replay asks you to |
| `live` | Forwards to stage MLPA without saving | Checking that a recording still matches the real service |

Only tests that use the mock server read the flag. Every other test ignores it.

## Write a chat test

1. **Pick the TestRail case and the chat.** Use the sidebar when the case is in the AI Chat
   Sidebar section, otherwise the full-page chat (the Home page). Run both, with a
   `parametrize`, only where behaviour is known to differ between them.
2. **Write the test.** One file per case, named `test_c<ID>_<description>.py`:

   ```python
   import pytest

   from modules.browser_object import SmartBar, SmartWindowChat
   from modules.mock_server import MockServer

   PROMPT = "In one plain sentence with no formatting, what is a group of otters called?"


   @pytest.fixture()
   def test_case():
       return "4120489"


   def test_continue_conversation_in_sidebar(
       smart_window_chat: SmartWindowChat, mock_server: MockServer, driver
   ):
       SmartBar(driver).open_smart_bar()  # or open_full_page_chat()

       chat = smart_window_chat
       chat.send(PROMPT)

       assert chat.get_last_reply() == mock_server.chat_reply_text(PROMPT)
   ```

   - `smart_window_chat` gives you the `SmartWindowChat` BOM with Smart Window active, a
     stand-in FxA token, and the mock server loaded with this test's recording.
   - `chat.send(text)` sends from the Smart Bar and returns once the assistant has finished
     answering, tool calls included. Call it again for a follow-up.
   - `chat.send_typed()` sends what's already in the Smart Bar instead, such as an @ mention.
   - `get_last_reply()` and `get_messages()` read what the chat shows;
     `mock_server.chat_reply_text(prompt)` is what the server sent.
   - `mock_server.chat_models(prompt)` is the model each request for `prompt` went to.
   - Ask for plain sentences when you compare reply text, since the chat renders markdown.
3. **Record it** (see below). Without a recording, replay fails and tells you the command.
4. **Review the recording's diff**, then add the test to `manifests/key.yaml` and commit the
   test and its recording together.

## Record a test

**Sign in once.** Recording needs your prod Mozilla account (stage MLPA only accepts prod
accounts). Run this once; it asks for your email, password and the code FxA emails you:

```bash
uv run python -m scripts.fxa_login
```

It saves a refresh token, limited to Smart Window, in your OS keychain (Keychain, Windows
Credential Manager or Secret Service). Your password is never saved. Each record or live run
then gets its own token. Set `CI_WAF_TOKEN_PROD` (the prod `fxa-ci` token, not the stage
`CI_WAF_TOKEN`) first, or FxA may block the sign-in.

- Signing in again replaces the saved token and revokes the old one.
- `uv run python -m scripts.fxa_login --logout` revokes it and removes it from the keychain.
- `MOZ_FXA_BEARER_TOKEN`, if set, is used instead (an access token you got some other way).
- `MOZ_FXA_REFRESH_TOKEN`, if set, is used instead of the keychain (for CI).

**Record:**

```bash
pytest tests/smart_window/test_c<ID>_<description>.py --mock-mode=record
```

**Review the diff before committing.** Look at the `request` entries, any `tool_calls`, and
the reply `content`. Fields that change on every call (ids, timestamps, token counts) and the
proxy's `provider_specific_fields` are left out of saved recordings, so the diff shows only
real changes.
Tool call ids stay, because Firefox needs them.

## When to re-record

You don't need to track this yourself. Replay tells you. The pre-commit hook runs the tests
you commit in replay, and a chat test with no matching recording fails with the fix:

```
This test has no recording yet (data/recordings/smart_window/test_x.json doesn't exist).
Record it, after signing in once with uv run python -m scripts.fxa_login (see SMART_WINDOW_MOCK_SERVER.md):
  pytest "tests/smart_window/test_x.py::test_…" --mock-mode=record
```

That happens for a new test, a changed prompt, or Firefox sending a chat or search request the
recording doesn't have. Changing page objects, selectors or test steps doesn't need a
re-record: the recording holds the model's replies, not Firefox's behaviour.

The hook also fails, before starting Firefox, when a chat test you commit has no recording
file, even one marked `unstable` or `headed`. Tests that build their replies (below) don't need
one. When you commit shared mock-server code (`mock_server.py`, `recording.py`, the Smart
Window page objects or the suite's `conftest.py`), the hook runs every chat test.

## Tab management tests

Tab actions (group, close and so on) are chat tests whose replies are tool calls. See
`tests/smart_window/test_c4438277_group_related_tabs.py`.

- Describe the scenario with `TabGroupingScenario` (`modules/classes/tab_grouping_scenario.py`):
  the instruction, the pages to open as tabs, and the pages expected in the group.
- Pages are small HTML files in `data/smart_window_pages/`. The `tab_pages` fixture serves them
  and turns file names into URLs; open them with
  `TabBar.open_urls_in_tabs(..., open_first_in_current_tab=True)`. They're kept out of
  `data/pages/` because some tests copy every file in that folder.
- After `chat.send(...)`:
  - `mock_server.tool_calls("manage_tabs")` is what the model asked Firefox to do;
  - `chat.confirm_tab_action_if_asked()` clicks Confirm if the model asked first;
  - `TabBar.expect_tabs_grouped(...)` waits until Firefox has grouped the tabs the model asked
    for, and fails if it doesn't;
  - `scenario.check_grouping(...)` then checks the model chose the right tabs.

The model only sees each tab's title and a URL token built from the host and path (for example
`LOCALHOST_LASAGNA_HTML_1`), not the page content, unless it calls `get_page_content`.

## Record or build?

Instead of recording, a test can write the model's replies in code with the builders in
`modules/classes/recording.py`: `chat_reply()`, `tool_call()`, `search_results()` and
`background_reply()`.

- **Record** when the case says "the model does X". You test Firefox against real model
  behaviour.
- **Build** when the case says "when the model returns Y, Firefox does Z": invalid tool calls,
  no-match errors, a long reply, fixed search results. A real model won't produce those on
  demand.

To build, take the `built_replies` fixture and `.add()` the replies before sending. A test
that uses it replays only what it builds, in every `--mock-mode`, and needs no recording file.
A request it didn't build fails the test. See
`tests/smart_window/test_c4433196_unsupported_tab_action_is_rejected.py`:

```python
built_replies.add(tool_call(PROMPT, "get_open_tabs", {}))
built_replies.add(
    tool_call(PROMPT, "manage_tabs", {"action": "explode_tabs", ...}, tool_results=1)
)
```

- Set `tool_results` to the number of tool results Firefox has already sent back that turn.
- To name a tab in a tool call, use its URL token as the model writes it
  (`§url_token: LOCALHOST_LASAGNA_HTML_1§`). Build a `get_open_tabs` call first, so Firefox
  knows the token.
- A `manage_tabs` call Firefox carries out ends the turn: Firefox doesn't ask the model for a
  reply afterwards, so don't build one. One it rejects (an unknown action, say) goes back to the
  model, so build the model's answer as the next round (see
  `test_c4433196_unsupported_tab_action_is_rejected.py`).
- `SmartWindowChat.get_tool_results(name)` returns what Firefox sent back to the model for a
  tool.
- A reply marks the memories it used with `§existing_memory: <id>§`, which Firefox removes from
  the text and lists under "Memories used". Read the ids with
  `SmartWindow.get_stored_memories()` (see `test_c4221379_ask_ai_to_save_memory.py`). Every
  tool result earlier in the conversation counts toward a later prompt's `tool_results`.
- A reply that lists `search_browsing_history` results as markdown links (`- [title](url)`)
  shows them as a history grid; read it with `SmartWindowChat.get_history_results()`. Add the
  history first with `SmartWindow.add_history()` (see
  `test_c4120439_search_history_with_assistant.py`).

All three have been tried in Firefox. A web search is three rounds: a `tool_call()` to
`search_the_web` with a `query`, `search_results()` for that query (Firefox keeps at most three
results, each with at least 25 characters of `text`), then the `chat_reply()` with
`tool_results=1`. The `web_search_sources` fixture builds all three and returns the sources, which
Firefox shows under the reply (see the `test_c42559*` web source tests).

### Background replies

Features other than the chat (memories, monitors, the AI tab, Smart Form Fill, title generation)
send non-streamed requests that carry a `purpose` header. `background_reply(purpose, content,
schema=None)` builds the answer; `content` is text, or a dict sent as JSON for features that ask
for structured output.

| Feature | `purpose` |
|---|---|
| Memories | `memory-generation` |
| Monitor | `monitor` |
| AI tab | `aitab` |
| Smart Form Fill | `smart-form-fill` |
| Chat title | `title-generation` |
| Conversation starters | `convo-starters-sidebar` |

A reply with no `schema` answers every request of its purpose. Smart Form Fill sends three
(`SmartFormFillFieldClassification`, `SmartFormFillRelevantTabs`, `SmartFormFillFormValues`), and
monitors and memories send more than one too. Set `schema` to the name Firefox gives the
response format to answer one of them; the mock server reads it from the request's
`response_format`. A schema-specific reply wins over a plain one. Firefox doesn't fail on a
background request nobody answered (it gets a 503), so a missing reply shows up as a feature
that did nothing, not as a test error.

## How it works

- **Prefs.** The suite's `prefs_list` (`tests/smart_window/conftest.py`) sets, for every Smart
  Window test, `browser.smartwindow.endpoint` and `browser.smartwindow.searchQuery.endpointURL`
  to the mock server, and `browser.ml.enable`, without which Firefox sends no LLM requests.
  Other suites are unaffected.
- **Sign-in.** `SmartWindow.stub_fxa_token()` replaces Firefox's FxA token with a stand-in, the
  same trick Firefox's own tests use. In record and live modes the mock server swaps in your
  real token on the way out.
- **Matching.** Each request is reduced to a short summary. Chat messages (streamed requests
  with purpose `chat`) match on prompt and tool round, searches on their query, and everything
  else is a background request (title generation, conversation starters...), matched on its
  purpose, and on its `response_format` schema name where a recorded or built reply has one.
- **Request bodies.** `mock_server.request_bodies(purpose="chat")` returns the full body of each
  request Firefox sent, such as the system prompt's `Locale: en-GB` line. They live only in the
  served list, never in recordings.
- **UK user.** `@pytest.mark.usefixtures("uk_user")` installs the Nightly en-GB language pack,
  pins `browser.search.region` to GB (region detection off) and restarts Firefox. The test must
  override `fxa_env` to `None`. It skips on Beta and Release, and the restart drops anything
  set up earlier, so it runs before `smart_window_chat`. `get_locale_state(driver)` reads the
  app locale and `Region.home`. See `test_uk_user_setup.py`.
- **Missing entries.** A missing chat or search entry fails the test. A missing background entry
  gets a 503 error; Firefox carries on and the test isn't failed.
- **Firefox versions.** CI tests Firefox Beta, while recordings are often made with Nightly.
  Background requests can differ between versions (some Beta features send purpose `chat`
  without streaming); they're answered with a 503 rather than failing the test.
- **Privacy.** Recordings keep only the allow-listed summary and the response. Tokens, chat
  ids, headers, system prompts and page content are never written.
- **Reading the chat.** The conversation renders in a page Selenium can't reach.
  `SmartWindowChat._chat_script()` runs code inside it; new chat actions go through it too.
- **Waiting.** `chat.send()` counts the messages already sent (from Firefox's own
  conversation), sends, then waits until one more has been fully answered.
- **Format.** The file's wrapper (`meta`, `interactions`, `request`, `response`) is ours; the
  responses inside are the OpenAI Chat Completions format, as MLPA sent them.

## Troubleshooting

| Symptom | Cause |
|---|---|
| "No recording … Record it with …" | The recording is missing an entry. Run the command it prints. |
| "built_replies has no reply for: […]" | Firefox sent a request the test didn't build, often a `tool_results` count that's off by one. |
| "MLPA returned errors: [(401, …)]" | MLPA rejected the token. Sign in again, and check `MOZ_FXA_BEARER_TOKEN` isn't set to an old token. |
| "needs a prod Mozilla account" | `record` or `live` without signing in. Run `uv run python -m scripts.fxa_login`. |
| "FxA refused the saved refresh token" | The sign-in was revoked or expired. Run `uv run python -m scripts.fxa_login` again. |
| "No chat reply was served for '…'" | The chat request had no recording; the "No recording" error for the same test has the fix. |
| "The assistant never finished turn N" | No reply arrived in time; usually a failed request. Check the log above it. |
| "Mock server is not answering … title-generation" (INFO) | A background request has no recording. Expected and harmless. |
| model-hub "Forbidden URL" errors in Firefox's output | Automation blocks on-device model downloads. Expected. It's why `submit_chat` picks Ask explicitly. |

## Not covered

- **Auto Tab Grouping (the Organize Tabs panel).** Grouping runs on on-device models that
  automation blocks; only the group naming goes through the LLM.
- **Memories timing.** The 15-minute and 48-hour schedules need control over time, not
  replies.
- **Remote Settings and model-hub** still use the real network. That doesn't affect replay.

## Where things live

| Path | What |
|---|---|
| `modules/mock_server.py` | `MockServer`: replay, forwarding, `chat_reply_text`, `chat_models`, `tool_calls` |
| `modules/classes/recording.py` | `Recording`, matching, builders |
| `modules/browser_object_smart_window_chat.py` | `SmartWindowChat` BOM |
| `modules/browser_object_smart_bar.py` | `SmartBar`: open the chat, `submit_chat` |
| `modules/classes/tab_grouping_scenario.py` | `TabGroupingScenario` |
| `tests/smart_window/conftest.py` | Prefs, `mock_server`, `built_replies`, `smart_window_chat`, `tab_pages` |
| `data/recordings/smart_window/` | Recordings, one per test |
| `data/smart_window_pages/` | Pages opened as tabs |
