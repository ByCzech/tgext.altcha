"""Optional real-browser smoke test (requires Playwright and Chromium).

Run from the source tree with PYTHONPATH=. python3 tests/browser_smoke.py.
The fixture is private, loopback-only and deliberately uses trivial PoW cost.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from wsgiref.simple_server import make_server

from playwright.sync_api import sync_playwright

from tw2_integration_scenarios import make_app


def ready(page, selector="altcha-widget"):
    page.wait_for_function(
        "(selector) => typeof document.querySelector(selector)?.getState === 'function'",
        arg=selector,
    )
    # The custom element is upgraded; wait for the form controls/handlers.
    page.locator(f"{selector} input[type=hidden]").wait_for(state="attached")


def state(page, expected, selector="altcha-widget"):
    page.wait_for_function(
        "([selector, expected]) => document.querySelector(selector)?.getState?.() === expected",
        arg=[selector, expected],
    )


def result(page, expected):
    assert page.locator("#result").inner_text() == expected


def check_browser(page, base, csp=False):
    errors = []
    violations = []
    if csp:
        page.expose_function("recordCspViolation", lambda violation: violations.append(violation))
        page.add_init_script("""
            document.addEventListener("securitypolicyviolation", event => {
                window.recordCspViolation({
                    directive: event.violatedDirective, blocked: event.blockedURI,
                });
            });
        """)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/plain?mode=manual")
    ready(page)
    assert page.evaluate("isSecureContext")
    page.locator("altcha-widget input[type=checkbox]").click()
    state(page, "verified")
    with page.expect_navigation():
        page.get_by_role("button", name="Send").click()
    result(page, "True")

    for mode in ("onsubmit", "invisible"):
        page.goto(base + "/plain?mode=" + mode)
        ready(page)
        with page.expect_navigation():
            page.get_by_role("button", name="Send").click()
        result(page, "True")

    # Pre-verify (without submitting), then let the proof expire. Do not
    # re-fetch until the next user submission. Use the on-submit path to
    # catch the upstream EXPIRED-state behavior in particular.
    page.goto(base + "/plain?mode=onsubmit")
    ready(page)
    challenges = []
    page.on("request", lambda req: challenges.append(req.url)
            if "/tools/captcha/challenge" in req.url else None)
    page.locator("altcha-widget").evaluate("(widget) => { widget.verify(); }")
    state(page, "verified")
    assert page.locator("input[name=altcha]").input_value()
    state(page, "unverified")
    page.wait_for_function("!document.querySelector('input[name=altcha]').value")
    assert len(challenges) == 1, challenges
    page.locator("input[name=message]").fill("still here")
    with page.expect_navigation():
        page.get_by_role("button", name="Send").click()
    result(page, "True")
    assert len(challenges) == 2, challenges

    # TW2: the server rejects another field after a successful PoW. The new
    # widget must not reuse its payload, and ordinary form data is retained.
    page.goto(base + "/")
    selector = "altcha-widget[id='contact:captcha']"
    ready(page, selector)
    page.locator("input[name='contact:sender']").fill("Alice")
    # Bypass native HTML required validation for this negative server test.
    page.locator("form[id='contact:form']").evaluate("(form) => { form.noValidate = true; }")
    with page.expect_navigation():
        page.locator("form[id='contact:form'] [type=submit]").click()
    ready(page, selector)
    assert page.locator("input[name='contact:sender']").input_value() == "Alice"
    state(page, "unverified", selector)
    assert not page.locator("input[name='contact:captcha']").input_value()
    page.locator("input[name='contact:message']").fill("hello")
    with page.expect_navigation():
        page.locator("form[id='contact:form'] [type=submit]").click()
    assert "Alice" in page.locator("#result").inner_text()
    assert '"captcha"' not in page.locator("#result").inner_text()
    assert not errors, errors
    assert not violations, violations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"),
                        default="chromium")
    parser.add_argument("--csp", action="store_true", help="enforce candidate CSP and record violations")
    parser.add_argument("--executable", help="optional browser executable path")
    args = parser.parse_args()
    executable = args.executable
    if args.engine == "chromium" and executable is None:
        executable = os.environ.get("ALTCHA_CHROMIUM_EXECUTABLE")
    with TemporaryDirectory(prefix="altcha-browser-") as root:
        app = make_app(Path(root), ttl=8, csp=args.csp)
        with make_server("127.0.0.1", 0, app) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = getattr(playwright, args.engine).launch(executable_path=executable)
                    try:
                        check_browser(browser.new_page(), f"http://localhost:{server.server_port}", csp=args.csp)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print(f"ALTCHA browser smoke test passed: {args.engine}, CSP={args.csp}")


if __name__ == "__main__":
    main()
