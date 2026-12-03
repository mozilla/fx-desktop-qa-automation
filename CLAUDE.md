# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**STARfox** — Smoke Test Automation Repository for Firefox Desktop. A Python/Selenium/PyTest suite for smoke testing Firefox desktop builds, including incident smoke testing. Runs on Taskcluster for CI.

## Common Commands

```bash
# First-time setup
./devsetup.sh           # Sets up git hooks; re-run if hooks change

# Runs all tests
pytest

# Run a single test file
pytest tests/tabs/test_open_new_tab.py

# Run with specific options
pytest --run-headless              # Headless mode
pytest --fx-channel=Nightly        # Test against Nightly build (Custom, Firefox, Nightly)
pytest --fx-executable=/path/to/firefox   # Override with explicit path
pytest --lf                        # Re-run last failed tests

# Generate documentation
pdoc --docformat "numpy" modules

# Add a new test to the manifest (also runs on commit via git hook)
python scripts/addtests.py

# Create a new POM or BOM
python scripts/new_model.py [ModelName|model_name] [pom|bom]

# Linting (ruff)
ruff check .
ruff format .
```

## Architecture

### Directory Structure

```
tests/                     # Test files, organized by feature suite
  <suite_name>/
    conftest.py            # Suite-level fixtures (suite_id, prefs_list)
    test_*.py              # Individual test files (one test per file)
packages/auto_fxui/src/auto_fxui/                   # Page/Browser Object Models and utilities
  page_base.py             # BasePage — all POM/BOM classes inherit from this
  page_object.py           # Re-exports all page objects (wildcard imports)
  browser_object.py        # Re-exports all browser objects (wildcard imports)
  page_object_*.py         # Page Object Models (web content context)
  browser_object_*.py      # Browser Object Models (Firefox chrome context)
  data/                    # JSON element manifests (*.components.json)
  classes/                 # Data classes (AutofillAddressBase, CreditCardBase, FxaSession, etc.)
  util.py                  # BrowserActions, PomUtils, Utilities helper classes
manifests/
  key.yaml                 # Single source of truth for test skip/pass status
  testkey.py               # Manifest parsing and test balancing logic
config/                    # pyproject.toml variants for different CI configurations
conftest.py                # Root fixtures: driver, fx_executable, FxA fixtures, etc.
scripts/                   # Utility scripts (new_model.py, addtests.py, etc.)
profiles/                  # Firefox profile zips for tests requiring pre-existing profiles
data/                      # Test data files (secrets, autofill forms, etc.)
```

### The POM/BOM System

All page and browser object models inherit from `BasePage` (`page_base.py` in the auto_fxui package), which itself extends `pypom.Page`. Each POM/BOM class automatically loads its element definitions from a JSON manifest at `<package root>/data/<snake_case_class_name>.components.json`.

**JSON manifest format:**
```json
{
  "element-name": {
    "strategy": "css|id|class|xpath|tag|name|link_text|partial_link_text",
    "selectorData": "#selector",
    "groups": ["requiredForPage", "doNotCache"],
    "shadowParent": "parent-element-name"   // optional, for shadow DOM
  }
}
```

- `requiredForPage`: checked during `page.loaded` property
- `doNotCache`: prevents Selenium object caching for this element
- `shadowParent`: chains through shadow DOM to find the element
- Labels (dynamic selectors): `{placeholder}` in `selectorData` gets replaced via `labels=["value"]`

**Selectors in scripts:** A selector that injected JS (`execute_script`, a frame script) queries goes in the model's JSON manifest like any other element, never in the JS string or a Python constant, so a markup change needs one edit. `js_selectors()` returns a statement defining `sel`, each element's CSS selector by name; start the script with it and query `sel["element-name"]`. `SmartBar._script()`, `SmartWindowChat._chat_script()` and `_ai_window_script()` already do. Elements with labels aren't in `sel`; for those, or to pass one selector as an argument, use `css_selector(name, labels)`. Older scripts still have inline selectors; move the ones you touch.

**Context switching:** Browser chrome uses `CONTEXT_CHROME`; web content uses `CONTEXT_CONTENT`. BOMs declare `"context": "chrome"` at the top of their JSON. Use `@BasePage.context_chrome` / `@BasePage.context_content` decorators for methods that require a specific context.

### Fluent Interface Pattern

POM/BOM methods return `self` (typed as `Page`) to allow chaining. The convention here is to reassign the object rather than chain with `.`:

```python
about_logins = AboutLogins(driver).open()
about_logins.click_add_login_button()
about_logins.create_new_login({"origin": ..., "username": ..., "password": ...})
```

### Fixture Flow

The `driver` fixture in `conftest.py` is `autouse=True` and depends on:
- `prefs_list` — Firefox prefs to set before launch; defined in each suite's `conftest.py`
- `suite_id` — `(testrail_id, suite_name)` tuple; required in each suite's `conftest.py`
- `test_case` — TestRail case ID; defined as a fixture in each test file
- `use_profile` — return a profile zip name from `./profiles/` to use a pre-built profile
- `fxa_env` — return `"stage"`/`"prod"` to point Firefox (autoconfig pref) and PyFxA at that FxA environment; default `None`

### Test Structure

Each test file should contain one test function with a `test_case` fixture returning the TestRail case ID:

```python
@pytest.fixture()
def test_case():
    return "134453"

def test_something_descriptive(driver: Firefox):
    browser = SomeObject(driver)
    # test steps using the fluent interface
```

### Comments and Docstrings

- **A comment is at most two short sentences.** If it needs more, rename something, restructure the code, or put the explanation in the commit message.
- Docstrings: one line on what the function does or returns. Add a numpy `Parameters`/`Returns` section only when names and types don't make the meaning clear.
- Within that cap, still keep a comment well under half the length of the code it describes.
- Explain why only where a reader would otherwise get it wrong, in one sentence. Do explain hard-to-read code: a regex, injected JS, a wait or retry that looks unnecessary.
- Leave out history (what was tried, failure rates) and lists of every case handled; put history in the commit message or PR description.
- `# Instantiate objects` (or a variant such as `# Instantiate object`) above a test's POM/BOM setup is a repo convention, not a comment to remove.

### Manifest / Skip System (`manifests/key.yaml`)

Controls which tests run and on which platforms. Values other than `pass` skip the test:

```yaml
suite_folder_name:
  test_file_without_py:
    result: pass          # or "unstable", "deprecated", "out-of-scope"
    splits:
    - smoke
    - ci
  test_with_subtests:
    subtest_function_name:
      result:
        mac: pass
        win: unstable
        linux: pass
      splits:
      - ci
```

After adding a test, run `python scripts/addtests.py` to register it (this also runs on commit via git hook).

### Importing POMs/BOMs

Import from the aggregate modules, not individual files:

```python
from auto_fxui.page_object import AboutLogins, AboutPrefs, Navigation
from auto_fxui.browser_object import TabBar, Navigation, ContextMenu
```

### Key Fixtures (root conftest.py)

| Fixture | Description |
|---|---|
| `driver` | Firefox WebDriver (autouse) |
| `use_profile` | Override to return profile zip name from `./profiles/` |
| `opt_ci` | `--ci` flag (session-scoped) |
| `opt_headless` | `--run-headless` flag |
| `sys_platform` | `platform.system()` string (session-scoped) |
| `delete_files` | Cleanup fixture for downloaded files |
| `hard_quit` | Return `True` to skip graceful driver.quit() |
| `fxa_env` | Override to return `"stage"`/`"prod"`; sets the FxA autoconfig pref |
| `fxa_waf_bypass` | Autouse; adds the `fxa-ci` header to FxA hosts when `fxa_env` and `CI_WAF_TOKEN` are set |
| `create_fxa` | Verified PyFxA account (`FxaSession`); deleted at teardown |
| `restmail_session` / `get_otp_code` | Throwaway restmail inbox and emailed-code reader, for UI sign-up |
| `opt_mock_mode` | `--mock-mode` flag: `replay` (default), `record` or `live` (session-scoped) |

### FxA and Smart Window

- FxA tests need `CI_WAF_TOKEN` in the environment.
- Sign in via Smart Window: `SmartWindow.open_smart_window_sign_in()`, then either
  - existing account: `FxaHome.inject_session(create_fxa)` + `continue_with_cached_account()`, or
  - new account: `sign_up_sign_in(email)` + `fill_passwordless_code(get_otp_code(restmail_session))`.
  Firefox switches the window to Smart itself.
- The Smart Window suite defaults to first run completed. For sign-up/onboarding tests, override `add_to_prefs_list` with `browser.smartwindow.firstrun.hasCompleted=False` and `browser.smartwindow.firstrun.modelChoice=""`.
- Onboarding: `SmartWindowFirstRun.complete_onboarding()` picks the first offered model; pass a brand name (e.g. `"Mistral"`) only when the test is about that model. The choice id is read from the page, since names and ids come from the server. Check it with `expect_model_choice_saved()`.
- When sign-in isn't under test, use the `active_smart_window` fixture (bypasses FxA).
- Read runtime prefs with `SmartWindowFirstRun.get_pref(name)`.
- To restart Firefox mid-test (session restore, what opens at startup), call `restart()` on any page object, e.g. `smart_window.restart()`. It reattaches the same `driver`, keeps the profile, and needs no fixture changes; pass `resume_session=True` to restore the session once, as Firefox's own Restart does. Override `fxa_env` to `None` in those tests.

### Smart Window mock server

- Full guide for people: `SMART_WINDOW_MOCK_SERVER.md`. Keep it in step with changes to the mock server, fixtures or recording format.
- The Smart Window suite points Firefox's LLM and web search endpoints at a local `MockServer` (`<package root>/mock_server.py`), so no test reaches the real service.
- Chat tests use the `smart_window_chat` fixture, which returns the `SmartWindowChat` BOM with Smart Window active, a stand-in FxA token and `mock_server` loaded. Open the chat, then `chat.send(prompt)` sends and returns once the assistant has answered, tool calls included (`chat.send_typed()` sends what's already typed, such as an @ mention); read `get_last_reply()` / `get_messages()`. Only a test that acts while the assistant is still answering uses `SmartBar.submit_chat()` and `expect_turn_complete(turn)` directly. Compare with what was served using `mock_server.chat_reply_text(prompt)`.
- The chat renders in a remote page Selenium can't reach. New chat actions go through `SmartWindowChat._chat_script(body, *args)`, which runs `body` in that page.
- Each test's responses live in `data/recordings/<suite>/<test file name>.json`, or `<test file name>/<parameter id>.json` per case of a parametrized test (`Recording`, `<package root>/classes/recording.py`). Replay matches chat messages (streamed, purpose `chat`) by prompt and tool round, and background requests (anything else: title generation, conversation starters) by purpose. A missing chat or search recording fails the test; missing background ones are answered with a 503.
- Record with `--mock-mode=record` after signing in once with `uv run python -m scripts.fxa_login`, which keeps a refresh token in the OS keychain (`modules/fxa_token.py`; see `SMART_WINDOW_MOCK_SERVER.md`). `MOZ_FXA_BEARER_TOKEN` or `MOZ_FXA_REFRESH_TOKEN` override it. Never write a token anywhere else. Replay's failure message gives the exact record command; saved recordings leave out fields that change every call (`VOLATILE_FIELDS`) and the proxy's `provider_specific_fields`.
- Where only the reply text matters, or the case needs a reply a real model won't give on demand (an invalid tool call), build the replies with `chat_reply()`, `tool_call()`, `search_results()` or `background_reply()` (non-streamed, matched by `purpose` such as `memory-generation`, `monitor`, `aitab`, `smart-form-fill`, plus an optional `schema` name) from `<package root>/classes/recording.py` instead of recording them. Add them to the `built_replies` fixture before sending; a test using it always replays and has no recording file. A `manage_tabs` call Firefox carries out ends the turn, so build no reply after it; one it rejects goes back to the model, so build the answer.
- For a reply that searches the web, the `web_search_sources(prompt, reply)` fixture builds the search and the reply and returns the sources Firefox shows under it. Read them with `SmartWindowChat.get_sources()`.
- Which chat to use: the sidebar (`SmartBar.open_smart_bar()`) when the TestRail case is about the AI Chat Sidebar, otherwise the full-page chat (`SmartBar.open_full_page_chat()`, the Home page). Run both, with a `parametrize`, only where behaviour is known to differ between them; each case then gets its own recording.

### Smart Window tab management tests

- One TestRail case per scenario, so one test file each (see `test_c4438277_group_related_tabs.py`). Describe the scenario with `TabGroupingScenario` (`<package root>/classes/tab_grouping_scenario.py`): the instruction, the pages opened as tabs, and the pages expected in the group.
- Pages are files in `data/smart_window_pages/`. The `tab_pages` fixture serves them and turns file names into URLs; open them with `TabBar.open_urls_in_tabs(..., open_first_in_current_tab=True)`.
- After `chat.send(scenario.instruction)`:
  - get what the model asked for with `mock_server.tool_calls("manage_tabs")`;
  - call `SmartWindowChat.confirm_tab_action_if_asked()`, since the model chooses whether to ask first;
  - wait with `TabBar.expect_tabs_grouped(chat.resolve_url_tokens(...))` until Firefox has grouped the tabs the model asked for;
  - assert the model's choice with `scenario.check_grouping(TabBar.get_tab_groups())`.

### Firefox Build Setup

The build under test must be installed before running tests:
- **macOS**: `/Applications/Custom Firefox.app/` (rename from `Firefox.app`)
- **Windows**: `C:\Program Files\Custom Firefox\`
- **Linux**: `~/Desktop/Custom Firefox/`

Or use `--fx-executable=<path>` to specify any location.

## PR Checklist

Per `.github/pull_request_template.md`:
- Re-request reviews after changes
- Resolve all conversations before merging
- Update Bugzilla bugs or TestRail test cases if needed
- Delete branch after merging
- If `BasePage` changes, note it explicitly
- If new dependencies added, note to rerun `uv sync`
- If hooks changed, note to rerun `./devsetup.sh`
- Code must be linted and formatted before submitting
