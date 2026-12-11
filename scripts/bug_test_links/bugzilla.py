"""Find in-scope Bugzilla bugs in BigQuery."""

import logging
from datetime import datetime, timedelta

from scripts.bug_test_links.common import SINCE_DATE

BUGZILLA_URL = "https://bugzilla.mozilla.org"
# Public bugs only, one row per bug at the latest daily snapshot. Data engineering
# made it for this job, so CI can read no confidential bug data.
BUGS_VIEW = "moz-fx-data-shared-prod.bugzilla_metrics.fx_qa_public_bugs"
# Mozilla QA bugs are about fixing a STARfox test, not bugs a test found.
EXCLUDED_PRODUCTS = {"Mozilla QA"}
DESKTOP_OS = {"macOS", "Linux", "Unspecified", "All"}
# The view is a day behind Bugzilla, so a bug changed just before the last load
# may have missed that day's data. Fetching a bug again is harmless.
SNAPSHOT_MARGIN = timedelta(days=3)

# Bugs from BUGS_VIEW, shaped like Bugzilla REST bugs. {where} picks the bugs.
BUGS_SQL = r"""
SELECT id, summary, product, component, platform, op_sys, status, resolution,
       type, severity, priority, is_regression,
       IFNULL(keywords, []) AS keywords,
       ARRAY(
         SELECT AS STRUCT REGEXP_EXTRACT(f.name, r'(\d+)$') AS version, f.value AS status
         FROM UNNEST(firefox_status_flags) AS f
         WHERE REGEXP_CONTAINS(f.name, r'^cf_status_firefox\d+$') AND f.value != '---'
         ORDER BY f.name
       ) AS firefox_status,
       FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', creation_ts) AS creation_time,
       FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', updated_ts) AS last_change_time
FROM `{view}`
WHERE {where}
"""


def query_bugs(client, where: str, parameters: list) -> dict[int, dict]:
    """Run BUGS_SQL with the given filter and return its bugs by ID."""
    from google.cloud import bigquery

    job = client.query(
        BUGS_SQL.format(view=BUGS_VIEW, where=where),
        job_config=bigquery.QueryJobConfig(query_parameters=parameters),
    )
    return {row["id"]: dict(row) for row in job.result()}


def search_bugs(client, changed_since: datetime | None = None) -> dict[int, dict]:
    """Return every public bug created since SINCE_DATE (and, if given, changed
    since changed_since), in scope or not."""
    from google.cloud import bigquery

    where = "creation_ts >= TIMESTAMP(@since)"
    parameters = [bigquery.ScalarQueryParameter("since", "DATE", SINCE_DATE)]
    if changed_since:
        where += " AND updated_ts >= @changed_since"
        parameters.append(
            bigquery.ScalarQueryParameter(
                "changed_since", "TIMESTAMP", changed_since - SNAPSHOT_MARGIN
            )
        )
    bugs = query_bugs(client, where, parameters)
    logging.info("Bugzilla search returned %d bugs", len(bugs))
    return bugs


def fetch_bugs(client, ids: set[int]) -> dict[int, dict]:
    """Return the given bugs that are public."""
    from google.cloud import bigquery

    return query_bugs(
        client,
        "id IN UNNEST(@ids)",
        [bigquery.ArrayQueryParameter("ids", "INT64", sorted(ids))],
    )


def in_scope(bug: dict) -> bool:
    """Return whether a bug is a desktop Firefox bug filed in the period."""
    platform, product = bug["platform"], bug["product"]
    # BUGS_VIEW holds public bugs only, so security bugs never reach this.
    return (
        bug["creation_time"] >= SINCE_DATE
        and product not in EXCLUDED_PRODUCTS
        and (bug["op_sys"].startswith("Windows") or bug["op_sys"] in DESKTOP_OS)
        and (platform == "Desktop" or (platform == "All" and product == "Firefox"))
    )


def is_intermittent(bug: dict) -> bool:
    return "intermittent-failure" in bug["keywords"] or bug["summary"].startswith(
        ("Intermittent", "Perma")
    )
