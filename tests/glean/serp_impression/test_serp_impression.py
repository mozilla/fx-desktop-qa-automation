import pytest
from auto_fxui.browser_object import Glean
from auto_fxui.page_object import AboutPrefs
from selenium.webdriver import Firefox

from tests.glean.flows import (
    ENTRY_PREFS,
    RELATED_SEARCH_TERM,
    SEARCH_TERM,
    block_if_bot_challenge,
    block_if_no_related_search,
    run_action,
    run_entry,
)
from tests.glean.utils import expected_for_platform, load_cases, skip_if_unstable

data = load_cases(__file__)
METRIC = data["metric"]


@pytest.fixture(
    params=data["cases"],
    ids=lambda c: (
        f"{c['id']}-{c['entry']}" + (f"-{c['action']}" if c.get("action") else "")
    ),
)
def case(request):
    """Parametrized fixture yielding one test case dict from cases.json."""
    skip_if_unstable(request.param)
    return request.param


@pytest.fixture()
def test_case(case):
    """TestRail case ID for the current parametrized case."""
    return case["id"]


@pytest.fixture()
def add_to_prefs_list(case):
    """Per-case Firefox prefs to set before driver launch."""
    prefs = [tuple(p) for p in case.get("prefs", [])]
    prefs += ENTRY_PREFS.get(case["entry"], [])
    return prefs


def test_serp_impression(driver: Firefox, case: dict):
    """Verify serp.impression Glean event payload after a SERP is opened."""
    prefs = AboutPrefs(driver, category="search")
    glean = Glean(driver)
    params = case.get("params", {})

    engine = params.get("engine")
    if engine:
        prefs.open()
        prefs.search_engine_dropdown().select_option(engine)

    # open_in_new_tab clicks an on-page related-search link, which only renders for a
    # commercial query; every other flow uses the default term
    search_term = (
        RELATED_SEARCH_TERM if case.get("action") == "open_in_new_tab" else SEARCH_TERM
    )
    try:
        run_entry(driver, case["entry"], search_term, params)
        run_action(driver, case.get("action"), params)

        glean.poll_glean_metric(METRIC, expected_for_platform(case["expected"]))
    except Exception:
        block_if_bot_challenge(driver)
        if case.get("action") == "open_in_new_tab":
            block_if_no_related_search(driver, params.get("engine"))
        raise
