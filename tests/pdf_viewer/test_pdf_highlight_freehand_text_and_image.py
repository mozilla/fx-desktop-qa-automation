import pytest
from auto_fxui.page_object import GenericPdf

HEADING = "Aerospace & Defense"
# Page-one areas as (left, top, right, bottom) fractions of the page.
HEADING_AREA = (0.38, 0.24, 0.80, 0.31)
PHOTO_AREA = (0.21, 0.34, 0.58, 0.49)


@pytest.fixture()
def test_case():
    return "4038757"


@pytest.fixture()
def add_to_prefs_list():
    return [("pdfjs.annotationEditorMode", 0)]


def test_pdf_highlight_freehand_works_with_text_and_image(
    pdf_viewer: GenericPdf, tmp_path, wait_for_file_download
):
    """C4038757: Highlight tool marks text and an image and saves both."""
    # Highlight a text section.
    heading = pdf_viewer.get_text_element(HEADING)
    pdf_viewer.element_visible(heading)
    pdf_viewer.highlight_pdf_text(heading)

    # Highlight an image.
    pdf_viewer.highlight_pdf_region(start=(0.25, 0.40), end=(0.53, 0.40))
    assert len(pdf_viewer.get_elements("added-highlight")) == 2, (
        "The text and the image should each have a highlight."
    )

    # Save the PDF and open it in a new tab.
    saved_pdf = tmp_path / "text-and-image-highlights.pdf"
    pdf_viewer.install_mock_file_picker(str(saved_pdf))
    try:
        pdf_viewer.click_download_button()
        pdf_viewer.wait_for_mock_file_picker()
    finally:
        pdf_viewer.cleanup_mock_file_picker()
    wait_for_file_download(saved_pdf)
    pdf_viewer.driver.switch_to.new_window("tab")
    saved_viewer = GenericPdf(pdf_viewer.driver, pdf_url=saved_pdf.as_uri())

    # Both highlights are saved, each over what it marked.
    def highlight_is_within(name, area):
        highlights = saved_viewer.get_elements(name)
        if len(highlights) != 1:
            return False
        page = saved_viewer.get_element("pdf-page", labels=["1"])
        page_rect = saved_viewer.get_element_rect(page)
        rect = saved_viewer.get_element_rect(highlights[0])
        x = (rect["x"] - page_rect["x"]) / page_rect["width"]
        y = (rect["y"] - page_rect["y"]) / page_rect["height"]
        left, top, right, bottom = area
        return (
            left <= x
            and top <= y
            and x + rect["width"] / page_rect["width"] <= right
            and y + rect["height"] / page_rect["height"] <= bottom
        )

    saved_viewer.wait.until(
        lambda _: highlight_is_within("saved-highlight", HEADING_AREA),
        message="The text highlight should be saved over the heading.",
    )
    saved_viewer.wait.until(
        lambda _: highlight_is_within("saved-free-highlight", PHOTO_AREA),
        message="The freehand highlight should be saved over the photo.",
    )
