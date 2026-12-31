import pytest
from auto_fxui.browser_object import FindToolbar
from auto_fxui.page_object import GenericPdf
from selenium.webdriver import Firefox

SEARCH_TERM = "time"
PAGE_COUNT = 8


@pytest.fixture()
def test_case():
    return "3969299"


@pytest.fixture()
def file_name():
    return "boeing_brochure.pdf"


@pytest.fixture()
def add_to_prefs_list():
    return [("pdfjs.enableSplitMerge", True)]


def test_pdf_find_after_page_reorder_and_delete(
    driver: Firefox, pdf_viewer: GenericPdf
):
    """C3969299: Find in page keeps correct match counts after reordering and deleting pages."""
    # Instantiate objects
    find_toolbar = FindToolbar(driver)

    # Step 1: Open Pages in the sidebar and record the original page order.
    pdf_viewer.click_on("pages-sidebar-toggle")
    pdf_viewer.element_visible("page-thumbnail-image", labels=["1"])
    original_pages = pdf_viewer.get_elements("page-thumbnails")
    assert len(original_pages) == PAGE_COUNT, "The Boeing brochure should have 8 pages."

    # Step 2: Search for "time" and make sure it is counted 6 times.
    find_toolbar.open_with_key_combo()
    find_toolbar.find(SEARCH_TERM)
    find_toolbar.wait.until(
        lambda _: find_toolbar.get_match_args()["total"] == 6,
        message="The term 'time' should appear 6 times in the PDF.",
    )

    # Step 3: Close the find bar, then move page 1 after page 2, then after page 3.
    find_toolbar.click_on("find-toolbar-close-button")
    pdf_viewer.drag_page_after(1, 2)
    # Move page 3 in the middle of the view to avoid auto-scrolling during drag.
    page_three = pdf_viewer.get_element("page-thumbnail-image", labels=["3"])
    driver.execute_script(
        "arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});",
        page_three,
    )
    pdf_viewer.drag_page_after(2, 3)
    expected_pages = [
        original_pages[1],
        original_pages[2],
        original_pages[0],
        original_pages[3],
        original_pages[4],
        original_pages[5],
        original_pages[6],
        original_pages[7],
    ]
    pdf_viewer.expect(
        lambda _: pdf_viewer.get_elements("page-thumbnails") == expected_pages
    )

    # Step 4: Search again and verify all 6 matches remain.
    find_toolbar.open()
    find_toolbar.find(SEARCH_TERM)
    find_toolbar.wait.until(
        lambda _: find_toolbar.get_match_args()["total"] == 6,
        message="The search term should still appear 6 times after reordering.",
    )

    # Step 5: Delete positions 2 and 7 (original pages 3 and 7).
    pdf_viewer.select_pdf_pages([2, 7])
    pdf_viewer.click_on("manage-dropdown-button")
    pdf_viewer.click_on("manage-delete-option")
    remaining_pages = [
        expected_pages[0],
        expected_pages[2],
        expected_pages[3],
        expected_pages[4],
        expected_pages[5],
        expected_pages[7],
    ]
    pdf_viewer.expect(
        lambda _: pdf_viewer.get_elements("page-thumbnails") == remaining_pages
    )

    # Step 6: Search again and verify 3 matches remain.
    # The match count only refreshes on a new search.
    find_toolbar.find(SEARCH_TERM)
    find_toolbar.wait.until(
        lambda _: find_toolbar.get_match_args()["total"] == 3,
        message="The search term should appear 3 times after delition.",
    )
