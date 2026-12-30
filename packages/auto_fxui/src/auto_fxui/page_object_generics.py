import logging
from pathlib import Path
from time import sleep
from uuid import uuid4

from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver import Firefox
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait

from .page_base import BasePage


class GenericPage(BasePage):
    """
    Generic POM for a page we don't care to map
    """

    URL_TEMPLATE = "{url}"

    # Anti-bot interstitials by provider. Only add markers seen in a real run:
    # a guessed one turns a real failure into a silent Blocked.
    BOT_CHALLENGE_TITLE_MARKERS = {
        "Cloudflare": "just a moment",
    }
    # Google's reCAPTCHA page titles itself with the blocked URL, so it needs a body match.
    # Cloudflare's token survives in the page as a referer link after it leaves the URL.
    BOT_CHALLENGE_BODY_MARKERS = {
        "Google": "detected unusual traffic",
        "Cloudflare": "__cf_chl_tk",
        # Turnstile keeps a normal title and URL, so only the body gives it away.
        "Cloudflare Turnstile": "solve the challenge",
    }
    # Cloudflare appends this token once the challenge clears, leaving a normal-looking SERP
    # that no title marker can catch.
    BOT_CHALLENGE_URL_MARKERS = {
        "Cloudflare": "__cf_chl_tk",
    }

    # A rendered Bing results container with no aclick links means "no ads", not a broken page
    NO_ADS_MARKERS = {
        "Bing": ('id="b_results"', "bing.com/aclick"),
    }

    @BasePage.context_content
    def no_ads_reason(self) -> str | None:
        """
        Check whether a search engine rendered its ad slot but served no ads.

        Returns:
            str: Provider that served no ads, or None if ads (or no ad slot) are present.
        """
        source = self.driver.page_source or ""
        for provider, (slot_marker, ad_marker) in self.NO_ADS_MARKERS.items():
            if slot_marker in source and ad_marker not in source:
                return f"{provider} (ad slot present, no ads served)"
        return None

    # Bing sometimes renders a normal, otherwise-complete SERP with no related-searches
    # component at all; a rendered page missing this container means "not served", not broken.
    NO_RELATED_SEARCH_MARKERS = {
        "Bing": "brsv3",
    }

    @BasePage.context_content
    def no_related_search_reason(self, engine: str) -> str | None:
        """
        Check whether an engine rendered a SERP without its related-searches component.

        Params
        ------
        engine: Engine name, matching `params.engine` in cases.json.

        Returns:
            str: Engine missing the component, or None if present or not tracked.
        """
        marker = self.NO_RELATED_SEARCH_MARKERS.get(engine)
        if marker and marker not in (self.driver.page_source or ""):
            return f"{engine} (no related-searches component)"
        return None

    @BasePage.context_content
    def bot_challenge_reason(self) -> str | None:
        """
        Check whether an anti-bot challenge hit the page, by title, URL or body.

        Returns:
            str: Provider and what matched, or None if the page looks normal.
        """
        title = self.driver.title or ""
        for provider, marker in self.BOT_CHALLENGE_TITLE_MARKERS.items():
            if marker in title.lower():
                return f"{provider} ({title!r})"
        url = self.driver.current_url or ""
        for provider, marker in self.BOT_CHALLENGE_URL_MARKERS.items():
            if marker in url:
                return f"{provider} (url match: {marker!r})"
        source = (self.driver.page_source or "").lower()
        for provider, marker in self.BOT_CHALLENGE_BODY_MARKERS.items():
            if marker in source:
                return f"{provider} (body match: {marker!r})"
        return None

    def navigate_dialog_to_location(
        self, location: str, filename="test.txt"
    ) -> BasePage:
        logging.warning(f"Location: {location}")
        sleep(1.5)

        if self.sys_platform() == "Darwin":
            self.gui.press("/")
            sleep(1.5)
            self.gui.write(location.lstrip("/"), interval=0.2)
            sleep(1)
            self.gui.press("enter")
            sleep(1)
            self.gui.press("enter")
        elif self.sys_platform().startswith("Win"):
            self.gui.hotkey("ctrl", "l")
            sleep(1.5)
            self.gui.write(location, interval=0.2)
            sleep(1)
            self.gui.press("enter")
            sleep(1)
            self.gui.hotkey("alt", "s")
        else:
            self.gui.hotkey("ctrl", "a")
            sleep(1.5)
            self.gui.write(f"{location}/{filename}", interval=0.2)
            sleep(1)
            self.gui.press("enter")

    def fill_field_and_verify(
        self, field_name: str, text: str, verify_value: bool = True
    ):
        """
        Clears the field, fills it with text, and optionally verifies the value.

        Args:
            field_name: POM/BOM element name to interact with.
            text: Text to enter.
            verify_value: If True, verifies that field value matches `text`.

        Returns:
            GenericPage: The current page object.
        """
        self.fill(field_name, text, press_enter=False)

        if verify_value:
            self.element_attribute_is(field_name, "value", text)

        return self

    def get_page_time_origin(self):
        """
        Returns the current page time origin.

        Returns:
            float: Current page time origin.
        """
        return self.driver.execute_script("return performance.timeOrigin")

    def wait_for_reload_and_verify_empty_field(
        self, field_name: str, previous_time_origin: float
    ):
        """
        Waits until the page reloads, then verifies that the field is visible and empty.

        Args:
            field_name: POM/BOM element name to verify after reload.
            previous_time_origin: Page time origin before reload.

        Returns:
            GenericPage: The current page object.
        """
        self.wait.until(
            lambda _: (
                self.driver.execute_script("return performance.timeOrigin")
                != previous_time_origin
            )
        )
        self.element_visible(field_name)
        self.element_attribute_is(field_name, "value", "")

        return self

    def wait_for_geolocation_data(self, timeout=20):
        """Wait until both latitude and longitude data are available."""
        self.custom_wait(timeout=timeout).until(
            lambda _: all(
                [
                    self.find_element(By.ID, "latitude").get_attribute("data-raw")
                    is not None,
                    self.find_element(By.ID, "longitude").get_attribute("data-raw")
                    is not None,
                ]
            )
        )
        return self

    def verify_volume_not_max(self):
        """
        Verify that the HTML5 video volume level is below 100%.
        """
        volume_el = self.get_element("vjs-volume")
        volume_level = volume_el.get_attribute("data-volume-level")

        assert volume_level is not None, (
            "Expected data-volume-level attribute to be present on volume button"
        )
        assert volume_level != "high", (
            f"Expected volume to be below max, but data-volume-level is '{volume_level}'"
        )

        return self

    def download_gdoc_as_pdf(self) -> None:
        """
        Opens a Google Doc file and downloads it as a PDF.

        Steps:
        1. Click on the Google Doc file
        2. Open File -> Download
        3. Select PDF Document (.pdf)
        """
        # Click the Google Doc file
        self.click_on("gdoc-file")

        # Click File menu -> Download
        self.click_on("gdoc-file-download")

        # Click PDF Document (.pdf)
        self.click_on("gdoc-file-download-pdf")

    def dismiss_facebook_cookies_if_present(self):
        """
        Dismiss the Facebook cookie consent dialog if it appears.

        Prefers the "decline"/"essential only" option when available,
        falling back to "allow all" if no decline option is present.

        Returns:
            GenericPage: The current page object.
        """
        try:
            self.element_visible("facebook-cookie-dialog")
        except TimeoutException:
            return self

        try:
            self.custom_wait(timeout=5).until(
                lambda _: (
                    self.get_elements("facebook-cookie-decline")
                    or self.get_elements("facebook-cookie-allow")
                )
            )
        except TimeoutException:
            return self

        decline_buttons = self.get_elements("facebook-cookie-decline")
        if decline_buttons:
            self.click_on(decline_buttons[0])
        else:
            allow_buttons = self.get_elements("facebook-cookie-allow")
            if allow_buttons:
                self.click_on(allow_buttons[0])
            else:
                return self

        self.wait.until(lambda _: len(self.get_elements("facebook-cookie-dialog")) == 0)
        return self

    def open_facebook_login(self):
        """
        Opens the Facebook login page (using the page's configured URL)
        and dismisses the cookie consent dialog if present.
        """
        self.open()

        self.dismiss_facebook_cookies_if_present()

        self.element_visible("facebook-username-field")
        self.element_visible("facebook-password-field")
        return self


class GenericPdf(BasePage):
    """
    Generic POM for any page with an open PDF in it.
    """

    URL_TEMPLATE = "{pdf_url}"

    def __init__(self, driver: Firefox, **kwargs):
        super().__init__(driver, **kwargs)
        self.open()
        self.html_body = self.get_element("html-body")
        self.pdf_body = self.get_element("pdf-body")
        self.max_page = int(self.get_element("page-input").get_attribute("max"))
        self._last_pdf_text_point: dict[str, float] | None = None

    def get_green_highlighted_text(self) -> str:
        return self.get_element("highlighted-text").get_attribute("innerText")

    def zoom_in_toolbar(self) -> BasePage:
        self.get_element("zoom-in").click()
        return self

    def zoom_out_toolbar(self) -> BasePage:
        self.get_element("zoom-out").click()
        return self

    def zoom_in_keys(self) -> BasePage:
        if self.sys_platform() == "Darwin":
            self.perform_key_combo(Keys.COMMAND, "+")
        else:
            self.perform_key_combo(Keys.CONTROL, "+")
        return self

    def zoom_out_keys(self) -> BasePage:
        if self.sys_platform() == "Darwin":
            self.perform_key_combo(Keys.COMMAND, "-")
        else:
            self.perform_key_combo(Keys.CONTROL, "-")
        return self

    def jump_to_page(self, page_number: int) -> BasePage:
        if page_number > self.max_page or not isinstance(page_number, int):
            raise ValueError("Page Number is not valid.")
        page_input = self.get_element("page-input")
        self.double_click(page_input)
        page_input.send_keys(Keys.BACK_SPACE + str(page_number) + Keys.ENTER)
        return self

    def open_toolbar_menu(self) -> BasePage:
        self.get_element("toolbar-toggle").click()
        self.element_visible("toolbar-container")
        return self

    def select_toolbar_option(self, option: str) -> BasePage:
        self.open_toolbar_menu()
        self.get_element(option).click()
        return self

    def add_image(self, image_path: str) -> BasePage:
        """Add an image to a PDF file using Selenium."""

        image_file = Path(image_path).expanduser().resolve()

        if not image_file.is_file():
            raise FileNotFoundError(
                f"Image file does not exist or is not a regular file: {image_file}"
            )

        input_id = f"pdfjs-image-upload-input-{uuid4().hex}"

        self.get_element("toolbar-add-image").click()

        self.driver.execute_script(
            """
            const prototype = HTMLInputElement.prototype;
            const originalClick = prototype.click;
            const inputId = arguments[0];

            // PDF.js creates the image file input dynamically when the upload action is triggered.
            const handler = function() {
                if (
                    this.type === "file"
                    && (this.accept || "").includes("image/")
                ) {
                    // Keep the input in the DOM for PDF.js; its unique ID prevents conflicts between calls.
                    this.id = inputId;
                    document.body.appendChild(this);
                    prototype.click = originalClick;
                    return;
                }

                return originalClick.call(this);
            };

            window.__pdfjsImageInputClickHook = {
                prototype,
                originalClick,
                handler
            };

            prototype.click = handler;
        """,
            input_id,
        )

        try:
            self.get_element("toolbar-add-image-confirm").click()

            file_input = WebDriverWait(self.driver, 10).until(
                lambda driver: driver.find_element(By.ID, input_id),
                "Timed out waiting for the PDF.js image file input.",
            )
            file_input.send_keys(str(image_file))

            WebDriverWait(self.driver, 10).until(
                lambda driver: driver.execute_script(
                    """
                    const input = document.getElementById(arguments[0]);

                    return input && input.files.length === 1;
                """,
                    input_id,
                ),
                "Timed out waiting for the image file to be selected.",
            )

            WebDriverWait(self.driver, 10).until(
                lambda driver: driver.execute_script("""
                    const dialog = document.getElementById(
                        "newAltTextDialog"
                    );

                    return dialog && dialog.open;
                """),
                "Timed out waiting for the image alt text dialog.",
            )

            self.driver.find_element(By.ID, "newAltTextNotNow").click()

            WebDriverWait(self.driver, 10).until(
                lambda driver: driver.execute_script("""
                    const dialog = document.getElementById(
                        "newAltTextDialog"
                    );

                    return dialog && !dialog.open;
                """),
                "Timed out waiting for the image alt text dialog to close.",
            )

            editor_selector = '[data-l10n-id="pdfjs-editor-stamp-editor"]'

            def editor_is_visible(driver):
                for element in driver.find_elements(By.CSS_SELECTOR, editor_selector):
                    try:
                        if element.is_displayed():
                            return True
                    except StaleElementReferenceException:
                        continue

                return False

            WebDriverWait(self.driver, 10).until(
                editor_is_visible,
                "Timed out waiting for the PDF.js image editor to become visible.",
            )

        finally:
            self.driver.execute_script("""
                const hook = window.__pdfjsImageInputClickHook;

                if (hook) {
                    if (hook.prototype.click === hook.handler) {
                        hook.prototype.click = hook.originalClick;
                    }

                    delete window.__pdfjsImageInputClickHook;
                }
            """)

        return self

    def fill_element(self, element: str, data: str) -> BasePage:
        """fill in the field at element with data"""
        self.get_element(element).send_keys(data)
        return self

    def click_download_button(self) -> BasePage:
        """click on download button for the pdf"""
        self.get_element("download-button").click()
        self.wait_for_page_to_load()
        return self

    def click_print_button(self) -> BasePage:
        """click on print button for the pdf"""
        self.get_element("print-button").click()
        return self

    def select_and_return_checkbox(self, element: str) -> WebElement:
        """select checkbox located at element"""
        checkbox = self.get_element(element)
        checkbox.click()
        return checkbox

    def select_and_return_dropdown_option(
        self, element: str, selector: By, value: str
    ) -> WebElement:
        """click dropdown element and select dropdown option through selector"""
        self.get_element(element).click()
        dropdown_option = self.find_element(selector, value)
        dropdown_option.click()
        return dropdown_option

    @BasePage.context_content
    def get_text_element(self, text: str) -> WebElement:
        """Return the smallest rendered text layer element whose text contains `text`."""
        # PDF.js may split a line into several spans and use special spaces, so
        # compare whole texts with every kind of whitespace collapsed.
        script = (
            self.js_selectors()
            + r"""
            const norm = s => s.replace(/\s+/g, " ").trim();
            const wanted = norm(arguments[0]);
            const found = [...document.querySelectorAll(sel["pdf-text-span"])]
              .filter(el => norm(el.textContent).includes(wanted));
            found.sort((a, b) => a.textContent.length - b.textContent.length);
            return found[0] || null;
        """
        )
        return self.wait.until(
            lambda _: self.driver.execute_script(script, text),
            message=f"No rendered PDF text contains {text!r}",
        )

    def get_first_text_element(self) -> WebElement:
        """Return the first rendered text span in the PDF."""

        def first_rendered_text(_):
            return next(
                (
                    element
                    for element in self.get_elements("pdf-text-span")
                    if element.text.strip()
                    and element.size["width"] >= 20
                    and element.size["height"] > 0
                ),
                False,
            )

        return self.wait.until(
            first_rendered_text,
            message="Expected the PDF to contain rendered selectable text.",
        )

    def navigate_page_by_keys(self, key: str):
        self.html_body.send_keys(key)
        return self

    def navigate_page_by_scroll_key(self, direction: str) -> BasePage:
        if direction not in {"next", "prev"}:
            raise ValueError("incorrect scroll value.")
        self.get_element(f"scroll-{direction}").click()
        return self

    def expect_scale_factor_greater_than(self, scale_factor: float) -> BasePage:
        self.wait.until(
            lambda _: (
                float(self.pdf_body.value_of_css_property("--scale-factor"))
                > scale_factor
            )
        )
        return self

    def expect_scale_factor_less_than(self, scale_factor: float) -> BasePage:
        self.wait.until(
            lambda _: (
                float(self.pdf_body.value_of_css_property("--scale-factor"))
                < scale_factor
            )
        )
        return self

    def select_editor_tool(self, tool: str) -> BasePage:
        """Select a PDF editor toolbar tool."""
        self.get_element(tool).click()
        self.element_attribute_contains(tool, "class", "toggled")
        return self

    def highlight_pdf_region(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        page_number: str = "1",
    ) -> BasePage:
        """Freehand-highlight a line between two points given as fractions of the page."""
        page = self.get_element("pdf-page", labels=[page_number])
        if "toggled" not in self.get_element("toolbar-highlight").get_attribute(
            "class"
        ):
            self.select_editor_tool("toolbar-highlight")

        # Center the start point so the toolbar and its popup don't cover it.
        self.driver.execute_script(
            """
            const [page, x, y] = arguments;
            const viewer = document.getElementById("viewerContainer");
            const pageRect = page.getBoundingClientRect();
            const viewerRect = viewer.getBoundingClientRect();
            viewer.scrollBy(
                pageRect.left + x * pageRect.width - viewerRect.left - viewerRect.width / 2,
                pageRect.top + y * pageRect.height - viewerRect.top - viewerRect.height / 2
            );
            """,
            page,
            *start,
        )
        rect = self.get_element_rect(page)
        (start_x, start_y), (end_x, end_y) = (
            (
                round(rect["x"] + x * rect["width"]),
                round(rect["y"] + y * rect["height"]),
            )
            for x, y in (start, end)
        )
        highlight_count = len(self.get_elements("added-highlight"))
        # Viewport coordinates, since element offsets shift with the page's visible part.
        actions = self.actions
        actions.w3c_actions.pointer_action.move_to_location(start_x, start_y)
        actions.click_and_hold().move_by_offset(
            end_x - start_x, end_y - start_y
        ).release().perform()
        self.expect(
            lambda _: len(self.get_elements("added-highlight")) == highlight_count + 1
        )
        return self

    def highlight_pdf_text(self, text: WebElement | None = None) -> BasePage:
        """Highlight the supplied text or the first rendered PDF text."""
        self.select_editor_tool("toolbar-highlight")
        if text is None:
            text = self.get_first_text_element()
        width = int(text.size["width"])
        drag_distance = min(width // 3, 40)
        (
            self.actions.move_to_element(text)
            .click_and_hold()
            .move_by_offset(drag_distance, 0)
            .release()
            .perform()
        )
        self.element_visible("added-highlight")
        return self

    def add_comment_to_selected_highlight(self, comment: str) -> BasePage:
        """Add a comment to the selected PDF highlight."""
        self.element_visible("highlight-comment-button")
        self.get_element("highlight-comment-button").click()
        self.element_visible("comment-dialog")
        self.get_element("comment-input").send_keys(comment)
        self.get_element("comment-save").click()
        self.element_not_visible("comment-dialog")
        return self

    def set_draw_style(self, color: str, thickness: int, opacity: float) -> BasePage:
        """Set the color, thickness, and opacity used by the PDF Draw tool."""
        if thickness <= 0:
            raise ValueError("Draw thickness must be greater than zero.")
        if not 0 <= opacity <= 1:
            raise ValueError("Draw opacity must be between zero and one.")

        color_control = self.get_element("draw-color")
        opacity_control = None
        if color_control.get_attribute("alpha") is not None:
            color = self.driver.execute_script(
                """
                const color = arguments[0];
                const opacity = arguments[1];
                const channels = [1, 3, 5].map(
                    index => parseInt(color.slice(index, index + 2), 16) / 255
                );
                return `color(srgb ${channels.join(" ")} / ${opacity})`;
                """,
                color,
                opacity,
            )
        else:
            opacity_control = self.get_element("draw-opacity")

        draw_style = [
            (color_control, "draw-color", color),
            (self.get_element("draw-thickness"), "draw-thickness", thickness),
        ]
        if opacity_control:
            draw_style.append((opacity_control, "draw-opacity", opacity))

        for control, control_name, value in draw_style:
            updated_value, expected_value = self.driver.execute_script(
                """
                const control = arguments[0];
                const requestedValue = arguments[1];
                const normalizeExpectedValue = arguments[2];
                let expectedValue = requestedValue;
                if (normalizeExpectedValue) {
                    const expectedControl = control.cloneNode();
                    expectedControl.value = requestedValue;
                    expectedValue = expectedControl.value;
                }
                control.value = requestedValue;
                control.dispatchEvent(new Event("input", { bubbles: true }));
                return [control.value, expectedValue];
                """,
                control,
                str(value),
                control_name == "draw-color",
            )
            assert updated_value == expected_value, (
                f"Expected {control_name} to be {value}, got {updated_value}."
            )

        return self

    def get_drawing_style(self) -> dict[str, str | None]:
        """Return the rendered color, thickness, and opacity of the drawing."""
        drawing_area = self.get_drawing_area()
        return {
            "color": drawing_area.get_attribute("stroke"),
            "thickness": drawing_area.get_attribute("stroke-width"),
            "opacity": drawing_area.get_attribute("stroke-opacity"),
        }

    def draw_on_pdf_page(
        self, page_number: str = "1", x_offset: int = 150, y_offset: int = 150
    ) -> BasePage:
        """Draw a short line on the selected PDF page."""
        page = self.get_element("pdf-page", labels=[page_number])
        (
            self.actions.move_to_element_with_offset(page, x_offset, y_offset)
            .click_and_hold()
            .move_by_offset(80, 30)
            .release()
            .perform()
        )
        self.element_exists("added-drawing")
        return self

    def add_text_to_pdf_page(
        self,
        text: str,
        page_number: str = "1",
        x_offset: int = 150,
        y_offset: int = 220,
    ) -> BasePage:
        """Add text to the selected PDF page."""
        page = self.get_element("pdf-page", labels=[page_number])
        # Match ActionChains offsets to the element's in-view center.
        self._last_pdf_text_point = self.driver.execute_script(
            """
            const rect = arguments[0].getBoundingClientRect();
            const left = Math.max(0, Math.min(rect.left, rect.right));
            const right = Math.min(window.innerWidth, Math.max(rect.left, rect.right));
            const top = Math.max(0, Math.min(rect.top, rect.bottom));
            const bottom = Math.min(window.innerHeight, Math.max(rect.top, rect.bottom));
            return {
                x: Math.floor((left + right) / 2) + arguments[1],
                y: Math.floor((top + bottom) / 2) + arguments[2],
            };
            """,
            page,
            x_offset,
            y_offset,
        )
        self.actions.move_to_element_with_offset(
            page, x_offset, y_offset
        ).click().perform()
        self.actions.send_keys(text).perform()
        self.element_visible("added-text")
        self.element_has_text("added-text", text)
        return self

    def expect_text_at_pdf_page_location(
        self,
        tolerance: int = 5,
    ) -> BasePage:
        """Verify the text editor contains the point selected on the PDF page."""
        assert self._last_pdf_text_point is not None, (
            "Expected text to be added before checking its location."
        )
        selected_point = self._last_pdf_text_point

        def text_contains_selected_point(_):
            text_rect = self.get_element_rect(self.get_element("added-text"))
            return (
                text_rect["x"] - tolerance
                <= selected_point["x"]
                <= text_rect["x"] + text_rect["width"] + tolerance
                and text_rect["y"] - tolerance
                <= selected_point["y"]
                <= text_rect["y"] + text_rect["height"] + tolerance
            )

        self.expect(text_contains_selected_point)
        return self

    def select_pdf_text_area(self) -> BasePage:
        """Finish editing and select the added text area."""
        self.actions.send_keys(Keys.ESCAPE).perform()
        text_area = self.get_element("added-text")
        self.actions.move_to_element(text_area).click().perform()
        return self

    def _set_pdf_text_control_value(self, control_name: str, value: str) -> BasePage:
        """Set a PDF text control and notify PDF.js."""
        control = self.get_element(control_name)
        # Native color dialogs and range sliders aren't portable through WebDriver.
        updated_value = self.driver.execute_script(
            """
            const control = arguments[0];
            control.value = arguments[1];
            control.dispatchEvent(new Event("input", { bubbles: true }));
            return control.value;
            """,
            control,
            value,
        )
        assert updated_value == value, (
            f"Expected {control_name} to be {value}, got {updated_value}."
        )
        return self

    def set_pdf_text_style(self, color: str, font_size: int) -> BasePage:
        """Set the Text tool's defaults or update the selected text area."""
        for control_name, value in [
            ("text-color", color),
            ("text-font-size", str(font_size)),
        ]:
            self._set_pdf_text_control_value(control_name, value)
        return self

    def get_pdf_text_style(self) -> dict[str, str]:
        """Return the text area's rendered color and font size."""
        text_content = self.get_element("added-text-content")
        return {
            "color": text_content.value_of_css_property("color"),
            "font_size": text_content.value_of_css_property("font-size"),
        }

    def wait_for_pdf_text_area_count(self, expected_count: int) -> BasePage:
        """Wait until the expected number of PDF text areas exists."""
        self.expect(lambda _: len(self.get_elements("added-text")) == expected_count)
        return self

    def move_pdf_text_area(self, text_area: WebElement) -> BasePage:
        """Move a text area and verify its position changed."""
        initial_rect = self.get_element_rect(text_area)
        self.actions.drag_and_drop_by_offset(text_area, 80, 50).perform()

        def text_area_moved(_):
            rect = self.get_element_rect(text_area)
            return rect["x"] != initial_rect["x"] or rect["y"] != initial_rect["y"]

        self.expect(text_area_moved)
        return self

    def set_pdf_text_font_size(self, font_size: int) -> BasePage:
        """Change the selected text area's font size and verify it renders."""
        text_content = self.get_element("added-text-content")
        initial_size = text_content.value_of_css_property("font-size")
        self._set_pdf_text_control_value("text-font-size", str(font_size))
        self.expect(
            lambda _: text_content.value_of_css_property("font-size") != initial_size
        )
        return self

    def delete_selected_pdf_text_area(self) -> BasePage:
        """Delete the selected text area."""
        self.actions.send_keys(Keys.DELETE).perform()
        self.element_does_not_exist("added-text")
        return self

    def get_element_rect(self, element: WebElement) -> dict[str, float]:
        """Return the element bounding client rect."""
        return self.driver.execute_script(
            """
            const rect = arguments[0].getBoundingClientRect();
            return {
                x: rect.x,
                y: rect.y,
                width: rect.width,
                height: rect.height,
            };
            """,
            element,
        )

    def get_drawing_area(self) -> WebElement:
        """Return the SVG container for the added drawing."""
        drawing = self.get_element("added-drawing")
        drawing_area = self.driver.execute_script(
            "return arguments[0].closest('svg.draw');",
            drawing,
        )

        assert drawing_area is not None, "Expected drawing SVG area to exist."
        return drawing_area

    def select_drawing_area(self) -> WebElement:
        """Dismiss drawing mode, select, and return the existing drawing area."""
        self.actions.send_keys(Keys.ESCAPE).perform()

        drawing_area = self.get_drawing_area()
        self.actions.move_to_element(drawing_area).click().perform()

        return drawing_area

    def wait_for_drawing_path_count(self, expected_count: int) -> BasePage:
        """Wait until the expected number of drawing paths exists."""
        self.expect(lambda _: len(self.get_elements("added-drawing")) == expected_count)
        return self

    def get_drawing_resize_handle(self, drawing_area: WebElement) -> WebElement:
        """
        Return the resize handle for the selected drawing area.

        The script searches inside the PDF viewer for visible resize handle candidates
        and returns the one closest to the drawing area's bottom-right corner.
        """
        resize_handle = self.driver.execute_script(
            """
            const drawingArea = arguments[0];
            const drawingRect = drawingArea.getBoundingClientRect();
            const viewer = drawingArea.closest("#viewer") || document;

            const selectors = [
                ".resizer.bottomRight",
                ".resizer[data-resizer-name='bottomRight']",
                "[data-resizer-name='bottomRight']",
                "[class*='bottomRight']",
                "[class*='resize']",
                "[class*='resizer']",
                "[class*='handle']"
            ];

            const candidates = selectors
                .flatMap(selector => [...viewer.querySelectorAll(selector)])
                .filter(element => {
                    const rect = element.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0;
                });

            const unique = [...new Set(candidates)];

            if (!unique.length) {
                return null;
            }

            const drawingBottomRight = {
                x: drawingRect.right,
                y: drawingRect.bottom,
            };

            return unique.sort((first, second) => {
                const firstRect = first.getBoundingClientRect();
                const secondRect = second.getBoundingClientRect();

                const firstDistance = Math.hypot(
                    firstRect.left - drawingBottomRight.x,
                    firstRect.top - drawingBottomRight.y
                );
                const secondDistance = Math.hypot(
                    secondRect.left - drawingBottomRight.x,
                    secondRect.top - drawingBottomRight.y
                );

                return firstDistance - secondDistance;
            })[0];
            """,
            drawing_area,
        )

        assert resize_handle is not None, "Expected drawing resize handle to exist."
        return resize_handle

    def move_drawing_area(self, drawing_area: WebElement) -> BasePage:
        """Move the selected drawing area and verify its position changed."""
        initial_rect = self.get_element_rect(drawing_area)

        self.actions.drag_and_drop_by_offset(drawing_area, 80, 50).perform()

        def drawing_moved(_):
            rect = self.get_element_rect(drawing_area)
            return rect["x"] != initial_rect["x"] or rect["y"] != initial_rect["y"]

        self.expect(drawing_moved)
        return self

    def resize_drawing_area(self, drawing_area: WebElement) -> BasePage:
        """Resize the selected drawing area and verify its size changed."""
        initial_rect = self.get_element_rect(drawing_area)
        resize_handle = self.get_drawing_resize_handle(drawing_area)

        self.actions.move_to_element(resize_handle)
        self.actions.click_and_hold()
        self.actions.move_by_offset(40, 40)
        self.actions.release()
        self.actions.perform()

        def drawing_resized(_):
            rect = self.get_element_rect(drawing_area)
            return (
                rect["width"] != initial_rect["width"]
                or rect["height"] != initial_rect["height"]
            )

        self.expect(drawing_resized)
        return self

    def press_until_focused(
        self,
        name: str,
        *keys,
        labels: list[str] | None = None,
        max_presses: int = 20,
    ) -> BasePage:
        """
        Press the given keys (Tab by default) until the named element has
        keyboard focus. Usage example: press_until_focused("x", Keys.SHIFT, Keys.TAB)
        """
        keys = keys or (Keys.TAB,)
        element = self.get_element(name, labels=labels)
        for _ in range(max_presses):
            if self.utils.element_has_focus(element):
                return self
            self.perform_key_combo(*keys)
        assert self.utils.element_has_focus(element), (
            f"Could not reach {name} with the keyboard in {max_presses} presses."
        )
        return self

    def expect_text_on_page(self, page_number: int, text: str) -> BasePage:
        """Scroll to a page and wait until it contains the given text."""
        self.jump_to_page(page_number)
        self.element_has_text("pdf-page", text, labels=[str(page_number)])
        return self

    def select_pdf_pages(self, page_numbers: list[int]) -> BasePage:
        """Select exactly the numbered pages in the open Pages sidebar."""
        for checkbox in self.get_elements("selected-page-checkboxes"):
            self.click_on(checkbox)
        for number in page_numbers:
            self.click_on("page-thumbnail-checkbox", labels=[str(number)])
        return self

    def drag_page_after(self, source_number: int, target_number: int) -> BasePage:
        """Drag a thumbnail after another page in the open Pages sidebar."""
        source = self.get_element("page-thumbnail-image", labels=[str(source_number)])
        target = self.get_element("page-thumbnail-image", labels=[str(target_number)])
        try:
            self.actions.move_to_element(source).click_and_hold().move_by_offset(
                0, 15
            ).perform()
            self.actions.move_to_element_with_offset(
                target, 0, int(target.size["height"] / 4)
            ).perform()
            self.element_visible("page-drop-guide")
        finally:
            self.actions.release().perform()
        return self

    def get_page_text(self, page_number: int) -> str:
        """Navigate to a text-bearing page and return normalized rendered text.

        Refresh max_page before navigation to account for copied or removed pages.
        Blank or image-only pages are unsupported and raise TimeoutException.
        """
        self.max_page = int(self.get_element("page-input").get_attribute("max"))
        self.jump_to_page(page_number)
        return self.wait.until(
            lambda _: " ".join(
                self.get_element(
                    "page-text-layer", labels=[str(page_number)]
                ).text.split()
            ),
            message=f"Expected non-empty rendered text on PDF page {page_number}; "
            "blank or image-only pages are unsupported.",
        )

    def open_manage_pages_sidebar_with_keyboard(self) -> BasePage:
        """Tab to the Manage pages button and press Enter to open the Pages sidebar."""
        self.press_until_focused("pages-sidebar-toggle")
        self.perform_key_combo(Keys.ENTER)
        self.element_visible("page-thumbnail-checkbox", labels=["1"])
        return self

    def focus_page_checkbox_with_keyboard(self, page_number: int) -> BasePage:
        """
        Tab to a page's checkbox in the Pages sidebar. Only the current page's
        checkbox is in the tab order, so this only reaches the page in view.
        """
        self.press_until_focused("page-thumbnail-checkbox", labels=[str(page_number)])
        return self

    def select_adjacent_page_with_keyboard(
        self, key: str, page_number: int
    ) -> BasePage:
        """
        From a focused page checkbox, press an arrow key to move to the adjacent
        page's checkbox and Space to tick it.
        """
        self.perform_key_combo(key)
        self.perform_key_combo(Keys.SPACE)
        self.element_selected("page-thumbnail-checkbox", labels=[str(page_number)])
        return self

    def cut_selected_pages_via_manage_menu_with_keyboard(self) -> BasePage:
        """
        Shift+Tab back to the Manage dropdown, open it with Enter,
        move to Cut with the Down arrow, and press Enter.
        """
        self.press_until_focused("manage-dropdown-button", Keys.SHIFT, Keys.TAB)
        self.perform_key_combo(Keys.ENTER)
        self.element_attribute_contains(
            "manage-dropdown-button", "aria-expanded", "true"
        )
        self.press_until_focused("manage-cut-option", Keys.DOWN, max_presses=5)
        self.perform_key_combo(Keys.ENTER)
        return self

    def paste_pages_after_page_with_keyboard(self, page_number: int) -> BasePage:
        """
        Tab to the Paste button after the given page, numbered as the sidebar
        shows it after the cut, and press Enter.
        """
        self.press_until_focused("paste-after-page-button", labels=[str(page_number)])
        self.perform_key_combo(Keys.ENTER)
        return self

    def mass_deselect_pages(self) -> BasePage:
        """Click the mass deselect button to clear all selected pages."""
        self.click_on("views-manager-deselect-button")
        return self
