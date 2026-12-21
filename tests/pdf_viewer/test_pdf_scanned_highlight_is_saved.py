import pytest
from auto_fxui.page_object import GenericPdf

PDF_FILE_NAME = "scanned_pdf.pdf"


@pytest.fixture()
def test_case():
    return "4038756"


@pytest.fixture()
def file_name():
    return PDF_FILE_NAME


@pytest.fixture()
def add_to_prefs_list():
    return [
        ("pdfjs.annotationEditorMode", 0),
        ("browser.download.useDownloadDir", False),
    ]


def test_pdf_scanned_highlight_is_saved(
    pdf_viewer: GenericPdf, tmp_path, wait_for_file_download
):
    """Verify that a highlight on a scanned PDF persists after saving."""

    # Step 1: Open the scanned PDF.
    assert pdf_viewer.get_element("toolbar-highlight").is_displayed(), (
        "Expected the PDF highlight button to be displayed."
    )

    # Step 2: Highlight a section of the scanned image.
    pdf_viewer.highlight_pdf_image()

    assert pdf_viewer.get_element("added-highlight").is_displayed(), (
        "Expected the selected image section to be highlighted."
    )

    # Step 3: Save the PDF and open it in a new tab.
    saved_pdf = tmp_path / "highlighted_scanned_pdf.pdf"

    pdf_viewer.install_mock_file_picker(str(saved_pdf))
    try:
        pdf_viewer.click_download_button()
        pdf_viewer.wait_for_mock_file_picker()
    finally:
        pdf_viewer.cleanup_mock_file_picker()

    wait_for_file_download(saved_pdf)

    pdf_viewer.driver.switch_to.new_window("tab")

    saved_viewer = GenericPdf(pdf_viewer.driver, pdf_url=saved_pdf.as_uri())

    saved_viewer.element_visible("saved-freehand-highlight")

    assert saved_viewer.get_element("saved-freehand-highlight").is_displayed(), (
        "Expected the freehand highlight to persist after reopening the PDF."
    )
