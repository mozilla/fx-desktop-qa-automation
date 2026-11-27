"""Find in-scope Bugzilla bugs in BigQuery, and confirm Unspecified ones on Treeherder."""

import logging
from collections import Counter
from datetime import date, datetime, timedelta

from scripts.bug_test_links.common import SINCE_DATE, get_json

BUGZILLA_URL = "https://bugzilla.mozilla.org"
TREEHERDER_URL = "https://treeherder.mozilla.org/api/failuresbybug/"
BUGZILLA_DATASET = "moz-fx-data-shared-prod.bugzilla_metrics"
# Mozilla QA bugs are about fixing a STARfox test, not bugs a test found.
EXCLUDED_PRODUCTS = {"Mozilla QA"}
DESKTOP_OS = {"macOS", "Linux", "Unspecified", "All"}
DESKTOP_TREEHERDER_PLATFORMS = ("linux", "windows", "macosx")
# Trees that only carry landed Firefox code, plus any mozilla-esr* tree. A failure
# on try or a project branch may come from the unreviewed patch being tested.
FIREFOX_TREES = {"autoland", "mozilla-central", "mozilla-beta", "mozilla-release"}
# The tables are daily snapshots a day behind, so a bug changed just before the
# last load may have missed its snapshot. Fetching a bug again is harmless.
SNAPSHOT_MARGIN = timedelta(days=3)

# Public bugs from the latest snapshot, shaped like Bugzilla REST bugs. {where}
# picks the bugs. is_public is inverted in this dataset: public bugs have no group
# and is_public = false.
BUGS_SQL = r"""
WITH
bugs AS (
  SELECT * FROM `{dataset}.bugs`
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM `{dataset}.bugs`)
    AND `group` IS NULL AND NOT is_public
    AND {where}
),
keywords AS (
  SELECT bug_id, ARRAY_AGG(keyword ORDER BY keyword) AS keywords
  FROM `{dataset}.keywords`
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM `{dataset}.keywords`)
    AND bug_id IN (SELECT id FROM bugs)
  GROUP BY bug_id
),
regressions AS (
  -- regresses_id is the bug that caused bug_id.
  SELECT bug_id, ARRAY_AGG(regresses_id ORDER BY regresses_id) AS regressed_by
  FROM `{dataset}.bug_regressions`
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM `{dataset}.bug_regressions`)
    AND bug_id IN (SELECT id FROM bugs)
  GROUP BY bug_id
),
firefox_status AS (
  SELECT bug_id,
         ARRAY_AGG(STRUCT(REGEXP_EXTRACT(name, r'(\d+)$') AS version, value AS status)
                   ORDER BY name) AS firefox_status
  FROM `{dataset}.tracking_flags`
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM `{dataset}.tracking_flags`)
    AND REGEXP_CONTAINS(name, r'^cf_status_firefox\d+$')
    AND value != '---'
    AND bug_id IN (SELECT id FROM bugs)
  GROUP BY bug_id
)
SELECT b.id, b.summary, b.product, b.component, b.platform, b.op_sys, b.status,
       b.resolution, b.type, b.severity, b.priority,
       IFNULL(k.keywords, []) AS keywords,
       IFNULL(r.regressed_by, []) AS regressed_by,
       IFNULL(f.firefox_status, []) AS firefox_status,
       FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', b.creation_ts) AS creation_time,
       FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', b.updated_ts) AS last_change_time
FROM bugs b
LEFT JOIN keywords k ON k.bug_id = b.id
LEFT JOIN regressions r ON r.bug_id = b.id
LEFT JOIN firefox_status f ON f.bug_id = b.id
"""


def query_bugs(client, where: str, parameters: list) -> dict[int, dict]:
    """Run BUGS_SQL with the given filter and return its bugs by ID."""
    from google.cloud import bigquery

    job = client.query(
        BUGS_SQL.format(dataset=BUGZILLA_DATASET, where=where),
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
    """Apply the scope rules, except the Treeherder check on Unspecified bugs."""
    platform, product = bug["platform"], bug["product"]
    # Only public bugs are fetched; security bugs are left out until approved.
    return (
        bug["creation_time"] >= SINCE_DATE
        and product not in EXCLUDED_PRODUCTS
        and (bug["op_sys"].startswith("Windows") or bug["op_sys"] in DESKTOP_OS)
        and (
            platform == "Desktop"
            or (platform == "All" and product == "Firefox")
            or (platform == "Unspecified" and is_intermittent(bug))
        )
    )


def is_intermittent(bug: dict) -> bool:
    return "intermittent-failure" in bug["keywords"] or bug["summary"].startswith(
        ("Intermittent", "Perma")
    )


def is_firefox_tree(tree: str) -> bool:
    return tree in FIREFOX_TREES or tree.startswith("mozilla-esr")


def desktop_failures(bug_id: int) -> Counter:
    """Count Treeherder failures per desktop platform, on Firefox trees only."""
    failures = get_json(
        TREEHERDER_URL,
        {
            "bug": bug_id,
            "startday": SINCE_DATE,
            "endday": date.today().isoformat(),
            "tree": "all",
        },
    )
    return Counter(
        failure["platform"]
        for failure in failures
        if failure["platform"].startswith(DESKTOP_TREEHERDER_PLATFORMS)
        and is_firefox_tree(failure["tree"])
    )


def add_treeherder_failures(
    bugs: dict[int, dict], earlier: dict[int, tuple[int, list[str]]] | None = None
) -> dict[int, dict]:
    """Add desktop failure counts to intermittents; drop Unspecified ones with none.

    Parameters
    ----------
    bugs
        Bugs by ID.
    earlier
        Stored (count, platforms) of bugs loaded before. Treeherder keeps only
        about 120 days, so a stored count higher than today's is kept.
    """
    earlier = earlier or {}
    intermittents = [bug for bug in bugs.values() if is_intermittent(bug)]
    logging.info("Checking %d intermittent bugs on Treeherder", len(intermittents))
    for bug in intermittents:
        failures = desktop_failures(bug["id"])
        count, platforms = sum(failures.values()), set(failures)
        stored_count, stored_platforms = earlier.get(bug["id"], (0, []))
        if stored_count > count:
            count = stored_count
            platforms |= set(stored_platforms)
        bug["desktop_failure_count"] = count or None
        bug["desktop_failure_platforms"] = sorted(platforms)
    return {
        bug_id: bug
        for bug_id, bug in bugs.items()
        if bug["platform"] != "Unspecified" or bug.get("desktop_failure_count")
    }
