import logging
import re
import time

from .page_base import BasePage

_GLEAN_METRIC_PATH_RE = re.compile(r"^[A-Za-z0-9_.]+$")
_SERP_METRICS = ("serp.impression", "serp.engagement", "serp.abandonment")
_SESSION_HISTORY_JS = """
    const history = gBrowser.selectedBrowser.browsingContext.sessionHistory;
    return Array.from({length: history.count}, (_, i) => history.getEntryAtIndex(i).URI.spec);
"""
_PAGE_STATE_JS = """
    const nav = performance.getEntriesByType("navigation")[0];
    return {
        readyState: document.readyState,
        visibility: document.visibilityState,
        focused: document.hasFocus(),
        historyLength: history.length,
        navType: nav ? nav.type : null,
        redirectCount: nav ? nav.redirectCount : null,
    };
"""


class Glean(BasePage):
    """BOM for Glean telemetry. Executes JS in the Firefox chrome context to read metrics."""

    def _build_poll_js(self, metric_path: str) -> str:
        """
        Build the JS code for polling a Glean metric.

        Both awaits are required:
        - testFlushAllChildren() ensures child processes flush Glean data to parent
        - testGetValue() may return a Promise; without await we'd get Promise{pending}
        """
        return f"""
            const callback = arguments[arguments.length - 1];
            (async () => {{
                try {{
                    await Services.fog.testFlushAllChildren();
                    let obj = Glean;
                    for (let p of "{metric_path}".split(".")) {{
                        obj = obj[p];
                    }}
                    const value = await obj.testGetValue();
                    callback(value || []);
                }} catch(e) {{
                    callback({{ error: String(e) }});
                }}
            }})();
        """

    def _build_timeout_error_message(
        self,
        metric_path: str,
        expected: dict[str, str],
        last_result: list,
        timeout: int,
    ) -> str:
        """Build a detailed timeout error message using the closest matching event."""
        if not last_result:
            return f"Glean metric '{metric_path}' recorded no events after {timeout}s."

        best = max(
            last_result,
            key=lambda event: sum(
                1
                for key, expected_value in expected.items()
                if event.get("extra", {}).get(key) == expected_value
            ),
        )
        best_payload = best.get("extra", {})

        diff_lines = [
            f"Glean metric '{metric_path}' did not match after {timeout}s.",
            "",
            "Expected vs Actual (closest match):",
        ]

        for key in sorted(expected):
            expected_value = expected[key]
            actual_value = best_payload.get(key, "<missing>")
            status = "✓" if expected_value == actual_value else "✗"
            diff_lines.append(
                f"  {status} {key}: expected={expected_value!r}, actual={actual_value!r}"
            )

        diff_lines += [
            "",
            f"Last result: {last_result}",
        ]

        return "\n".join(diff_lines)

    @BasePage.context_chrome
    def poll_glean_labeled_counter(
        self,
        metric_path: str,
        label: str,
        min_count: int = 1,
        timeout: int = 30,
        poll_interval: float = 0.5,
    ) -> dict:
        """
        Poll a labeled_counter Glean metric until one label reaches min_count.

        Unlike poll_glean_metric (which reads event payloads), labeled counters
        return a plain {label: count} object from testGetValue(), so this matches
        on the count for a single label (for example browser.search.content.searchbar
        keyed by 'google:tagged:firefox-b-1-d').
        """
        if not _GLEAN_METRIC_PATH_RE.match(metric_path):
            raise ValueError(f"Invalid metric_path: {metric_path!r}")
        js_code = self._build_poll_js(metric_path)
        end_time = time.time() + timeout
        last_result = {}

        while time.time() < end_time:
            result = self.driver.execute_async_script(js_code)

            if isinstance(result, dict) and "error" in result:
                raise AssertionError(f"Glean JS error: {result['error']}")

            if result:
                last_result = result
                if result.get(label, 0) >= min_count:
                    return result

            time.sleep(poll_interval)

        raise TimeoutError(
            f"Glean labeled_counter '{metric_path}' label '{label}' did not reach "
            f"{min_count} after {timeout}s. Last result: {last_result}"
        )

    @BasePage.context_chrome
    def poll_glean_metric(
        self,
        metric_path: str,
        expected: dict[str, str],
        timeout: int = 30,
        poll_interval: float = 0.5,
    ) -> list:
        """
        Poll a Glean metric until at least one event matches the expected payload subset.

        Useful when a flow records multiple events for the same metric, for example
        urlbar_persisted records a first urlbar event and a second urlbar_persisted event.
        Returning on the first non-empty batch would pick the wrong event.
        """
        if not _GLEAN_METRIC_PATH_RE.match(metric_path):
            raise ValueError(f"Invalid metric_path: {metric_path!r}")
        js_code = self._build_poll_js(metric_path)
        end_time = time.time() + timeout
        last_result = []

        while time.time() < end_time:
            result = self.driver.execute_async_script(js_code)

            if isinstance(result, dict) and "error" in result:
                raise AssertionError(f"Glean JS error: {result['error']}")

            if result:
                last_result = result
                for event in result:
                    payload = event.get("extra", {})
                    if all(
                        payload.get(key) == value for key, value in expected.items()
                    ):
                        return result

            time.sleep(poll_interval)

        self.log_serp_state("timeout")
        raise TimeoutError(
            self._build_timeout_error_message(
                metric_path,
                expected,
                last_result,
                timeout,
            )
        )

    @BasePage.context_content
    def _log_tabs(self, label: str) -> None:
        """Log every tab's URL, title and load state, then return to the original tab."""
        original = self.driver.current_window_handle
        try:
            for handle in self.driver.window_handles:
                self.driver.switch_to.window(handle)
                # Load state of each tab: redirect count, navigation type, focus and visibility
                state = self.driver.execute_script(_PAGE_STATE_JS)
                logging.warning(
                    f"Glean {label} tab: url={self.driver.current_url} "
                    f"title={self.driver.title!r} state={state}"
                )
        finally:
            self.driver.switch_to.window(original)

    @BasePage.context_chrome
    def log_serp_state(self, label: str) -> None:
        """Log the tabs, their load state and every SERP event with its timestamp, tagged by label."""
        try:
            self._log_tabs(label)
            # Session history shows which URLs the selected tab went through, redirects included
            history = self.driver.execute_script(_SESSION_HISTORY_JS)
            logging.warning(f"Glean {label} history: {history}")
            for name in _SERP_METRICS:
                events = self.driver.execute_async_script(self._build_poll_js(name))
                rows = (
                    [(e.get("timestamp"), e.get("extra")) for e in events]
                    if isinstance(events, list)
                    else events
                )
                logging.warning(f"Glean {label} events: {name}={rows}")
        except Exception as e:
            # A broken diagnostic must not replace the failure it was inspecting
            logging.warning(f"Glean {label} diagnostics failed: {e}")
