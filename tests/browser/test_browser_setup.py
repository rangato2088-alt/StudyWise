
from playwright.sync_api import expect


def test_browser_launch(page):

    page.set_content("""
        <html>
            <head>
                <title>StudyWise Browser Test</title>
            </head>
            <body>
                <h1>StudyWise</h1>
            </body>
        </html>
    """)

    expect(page).to_have_title(
        "StudyWise Browser Test"
    )

    expect(
        page.get_by_role("heading")
    ).to_have_text("StudyWise")


def test_browser_button_interaction(page):

    page.set_content("""
        <button onclick="this.textContent='Passed'">
            Test
        </button>
    """)

    button = page.get_by_role("button")

    button.click()

    expect(button).to_have_text("Passed")


def test_browser_form_interaction(page):

    page.set_content("""
        <label for="workload">
            Remaining workload
        </label>

        <input id="workload" type="number">
    """)

    field = page.get_by_label(
        "Remaining workload"
    )

    field.fill("90")

    expect(field).to_have_value("90")


def test_browser_javascript(page):

    page.set_content("""
        <p id="result">Waiting</p>

        <script>
            document.getElementById(
                "result"
            ).textContent = "JavaScript working";
        </script>
    """)

    expect(
        page.locator("#result")
    ).to_have_text("JavaScript working")
