"""
Load desktop Bugzilla bugs created since SINCE_DATE, and the tests that found them,
into BigQuery. A bug links to a test when its summary names an in-tree or STARfox
test, or when a TestRail result lists the bug in its Defects field.

LOAD_MODE=incremental (the default) fetches only what changed since the last load
and merges it in; LOAD_MODE=full rebuilds every table.
"""

import logging
import os
from collections import Counter
from datetime import datetime, timezone

from scripts.bug_test_links.bugzilla import (
    add_treeherder_failures,
    fetch_bugs,
    in_scope,
    search_bugs,
)
from scripts.bug_test_links.common import SINCE_DATE
from scripts.bug_test_links.summary import starfox_name_re, starfox_tests, summary_links
from scripts.bug_test_links.tables import (
    BUGS_TABLE,
    CHECKED_TABLE,
    EXECUTIONS_TABLE,
    LINKS_TABLE,
    STAGING_PREFIX,
    STATE_TABLE,
    VIEW,
    bug_row,
    last_load,
    merge_sql,
    replace_table,
    schemas,
)
from scripts.bug_test_links.testrail import TestRailReader, testrail_links

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

LOAD_MODE = os.environ.get("LOAD_MODE") or "incremental"


def collect(client, cutoff: datetime | None = None, stored: dict | None = None) -> dict:
    """Gather in-scope bugs that link to a test, their links and TestRail
    executions: all of them, or with a cutoff only what changed after it.

    Parameters
    ----------
    client
        BigQuery client, for the Bugzilla tables.
    stored
        IDs of bugs already loaded ("bugs"), of those with a TestRail
        link ("testrail"), and loaded failure counts ("failures": ID -> (count, platforms)).
    """
    stored = stored or {"bugs": set(), "testrail": set(), "failures": {}}
    testrail, executions = testrail_links(
        TestRailReader(), int(cutoff.timestamp()) if cutoff else None
    )
    fetched = search_bugs(client, cutoff)

    # A new TestRail result can point at an unchanged bug that was never loaded.
    if cutoff:
        testrail_bug_ids = {link["bug_id"] for link in testrail}
        unseen = testrail_bug_ids - fetched.keys() - stored["bugs"]
        if unseen:
            fetched.update(fetch_bugs(client, unseen))

    scoped_bugs = {bug_id: bug for bug_id, bug in fetched.items() if in_scope(bug)}
    candidates = add_treeherder_failures(scoped_bugs, stored["failures"])

    tests = starfox_tests()
    name_re = starfox_name_re(tests)
    links = [
        link
        for bug in candidates.values()
        for link in summary_links(bug, tests, name_re)
    ]

    # Bugs loaded before and not fetched again keep their earlier scope decision.
    allowed = candidates.keys() | (stored["bugs"] - fetched.keys())
    links.extend(link for link in testrail if link["bug_id"] in allowed)

    linked = {link["bug_id"] for link in links} | stored["testrail"]
    bugs = [candidates[bug_id] for bug_id in sorted(candidates.keys() & linked)]

    logging.info(
        "%d bugs to load, %d links: %s",
        len(bugs),
        len(links),
        dict(Counter(link["source"] for link in links)),
    )
    return {
        "bugs": bugs,
        "links": links,
        "executions": executions,
        "checked": sorted(fetched),
    }


def main() -> int:
    from google.cloud import bigquery

    if LOAD_MODE not in ("incremental", "full"):
        raise SystemExit("LOAD_MODE must be incremental or full")
    project, dataset = os.environ["BQ_PROJECT"], os.environ["BQ_DATASET"]
    table = {name: f"{project}.{dataset}.{name}" for name in schemas()}
    started = datetime.now(timezone.utc)
    ingested_at = started.isoformat()
    client = bigquery.Client(project=project)

    state = last_load(client, table[STATE_TABLE])
    full = LOAD_MODE == "full"
    if not full and state and state["since_date"].isoformat() != SINCE_DATE:
        raise SystemExit(
            f"since_date {SINCE_DATE} differs from the loaded"
            f" {state['since_date'].isoformat()}: run with LOAD_MODE=full to rebuild"
        )
    if not full and not state:
        logging.info("No earlier load: loading in full")
        full = True

    if full:
        # Without a state row, a run that fails part way is followed by a full one.
        client.delete_table(table[STATE_TABLE], not_found_ok=True)
        data = collect(client)
    else:
        logging.info("Loading changes since %s", state["loaded_at"].isoformat())
        loaded = list(
            client.query(
                "SELECT bug_id, desktop_failure_count, desktop_failure_platforms"
                f" FROM `{table[BUGS_TABLE]}`"
            ).result()
        )
        stored = {
            "bugs": {row["bug_id"] for row in loaded},
            "failures": {
                row["bug_id"]: (
                    row["desktop_failure_count"],
                    list(row["desktop_failure_platforms"]),
                )
                for row in loaded
                if row["desktop_failure_count"]
            },
            "testrail": {
                row["bug_id"]
                for row in client.query(
                    f"SELECT DISTINCT bug_id FROM `{table[LINKS_TABLE]}`"
                    " WHERE source = 'testrail'"
                )
            },
        }
        data = collect(client, state["loaded_at"], stored)

    rows = {
        BUGS_TABLE: [bug_row(bug, ingested_at) for bug in data["bugs"]],
        LINKS_TABLE: [link | {"ingested_at": ingested_at} for link in data["links"]],
        EXECUTIONS_TABLE: [
            row | {"ingested_at": ingested_at} for row in data["executions"]
        ],
        CHECKED_TABLE: [{"bug_id": bug_id} for bug_id in data["checked"]],
    }
    schema = schemas()
    mode = "full" if full else "incremental"

    if full:
        # Merging into empty tables inserts everything, so both modes share a path.
        for name in (BUGS_TABLE, LINKS_TABLE, EXECUTIONS_TABLE, STATE_TABLE):
            replace_table(client, table[name], [], *schema[name])
    staging = {name: f"{project}.{dataset}.{STAGING_PREFIX}{name}" for name in rows}
    for name, staged in rows.items():
        replace_table(client, staging[name], staged, *schema[name])
    client.query(
        merge_sql(
            f"{project}.{dataset}", [field.name for field in schema[BUGS_TABLE][0]]
        ),
        job_config=bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("since", "DATE", SINCE_DATE),
                bigquery.ScalarQueryParameter("loaded_at", "TIMESTAMP", started),
                bigquery.ScalarQueryParameter("mode", "STRING", mode),
            ]
        ),
    ).result()
    for staged in staging.values():
        client.delete_table(staged, not_found_ok=True)
    logging.info("Merged the %s load in one transaction", mode)

    client.query(
        f"""
        CREATE OR REPLACE VIEW `{project}.{dataset}.{VIEW}` AS
        SELECT bug.* EXCEPT (ingested_at), link.* EXCEPT (bug_id, ingested_at)
        FROM `{table[BUGS_TABLE]}` AS bug
        JOIN `{table[LINKS_TABLE]}` AS link USING (bug_id)
        """
    ).result()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
