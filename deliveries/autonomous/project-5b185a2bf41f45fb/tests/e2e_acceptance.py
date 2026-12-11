"""Browser acceptance scaffold for the 4A UI (run after app integration)."""
import os

import pytest
from playwright.sync_api import Page, expect, sync_playwright


BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:4209")
USERNAME = os.getenv("E2E_ADMIN_USERNAME")
PASSWORD = os.getenv("E2E_ADMIN_PASSWORD")


@pytest.fixture
def page():
    """Create a clean, isolated browser context; never reuse a user profile."""
    with sync_playwright() as p:
        executable = os.getenv("CHROME_EXECUTABLE")
        browser = p.chromium.launch(
            headless=True,
            executable_path=executable if executable else None,
        )
        context = browser.new_context(locale="zh-CN")
        current = context.new_page()
        yield current
        context.close()
        browser.close()


def require_admin_credentials():
    if not USERNAME or not PASSWORD:
        pytest.fail("Set E2E_ADMIN_USERNAME and E2E_ADMIN_PASSWORD in the test environment")


def test_admin_can_keyboard_login_open_users_and_audit_then_logout(page: Page):
    """AC6: keyboard-operable user flow and primary authenticated views."""
    require_admin_credentials()
    page.goto(BASE_URL, wait_until="domcontentloaded")
    username_input = page.locator('input[autocomplete="username"]')
    username_input.focus()
    page.keyboard.type(USERNAME)
    page.keyboard.press("Tab")
    page.keyboard.type(PASSWORD)
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="工作台")).to_be_visible()

    page.get_by_role("button", name="账号管理").click()
    expect(page.get_by_role("heading", name="账号管理")).to_be_visible()
    expect(page.get_by_text("所有账号")).to_be_visible()

    page.get_by_role("button", name="审计日志").click()
    expect(page.get_by_role("heading", name="审计日志")).to_be_visible()

    page.get_by_role("button", name="退出登录").click()
    expect(page.get_by_role("heading", name="欢迎回来")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="欢迎回来")).to_be_visible()


def test_invalid_login_shows_generic_error_without_leaving_login_view(page: Page):
    """AC2/AC6: invalid credentials give feedback without exposing internals."""
    page.goto(BASE_URL, wait_until="domcontentloaded")
    page.locator('input[autocomplete="username"]').fill("__invalid_test_account__")
    page.locator('input[autocomplete="current-password"]').fill("invalid-test-password")
    page.get_by_role("button", name="安全登录").click()
    expect(page.locator(".alert")).to_be_visible()
    expect(page.get_by_role("heading", name="欢迎回来")).to_be_visible()
    assert "traceback" not in page.locator("body").inner_text().lower()

