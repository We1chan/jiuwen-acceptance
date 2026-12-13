from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import (
    Browser, BrowserContext, Error as BrowserError, Locator as BrowserLocator, Page, Playwright, Route,
    TimeoutError as BrowserTimeout, WebSocketRoute, async_playwright,
)
from pydantic import ValidationError

from .schema import ACTION_MS, ASSERT_MS, Locator, Selector, Target, WorkbenchError, origin_of

_OBSERVE_SCRIPT = Path(__file__).with_name("observe.js").read_text(encoding="utf-8")
_PRIVATE_INPUTS = 'input[type="password"],input[type="file"],input[type="hidden"],input[autocomplete="one-time-code"]'


async def _deny_proxy(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()


def _missing_browser(exc: BrowserError) -> bool:
    return "Executable doesn't exist" in str(exc) or "playwright install" in str(exc)


async def launch_chromium(playwright: Playwright, **options) -> tuple[Browser, str]:
    """Launch Playwright's Chromium, or the system Microsoft Edge when Chromium was never downloaded."""
    try:
        return await playwright.chromium.launch(**options), "Chromium"
    except BrowserError as exc:
        if not _missing_browser(exc):
            raise
        try:
            # Edge ships with Windows 10/11 and is Chromium-based, so every launch option still applies.
            return await playwright.chromium.launch(channel="msedge", **options), "Microsoft Edge"
        except BrowserError:
            raise exc from None


@asynccontextmanager
async def open_browser(target: Target, *, headed: bool = False) -> AsyncIterator[Browser]:
    # The proxy also blocks requests Chromium follows after an intercepted redirect.
    proxy = await asyncio.start_server(_deny_proxy, "127.0.0.1", 0)
    async with proxy, async_playwright() as playwright:
        address = proxy.sockets[0].getsockname()
        bypass_origin = target.base_url if urlsplit(target.base_url).port else target.base_url + ":80"
        browser, _ = await launch_chromium(
            playwright,
            headless=not headed,
            proxy={"server": f"http://127.0.0.1:{address[1]}", "bypass": f"<-loopback>,{bypass_origin}"},
            args=["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
        )
        try:
            yield browser
        finally:
            await browser.close()


async def browser_status() -> str:
    """Describe which browser acceptance runs will use, for the doctor command."""
    async with async_playwright() as playwright:
        browser, name = await launch_chromium(playwright, headless=True)
        try:
            version = browser.version
        finally:
            await browser.close()
    if name == "Chromium":
        return f"Chromium {version}"
    return f"Microsoft Edge {version}（未下载 Playwright Chromium，已改用系统 Edge）"


async def isolated_context(browser: Browser, target: Target) -> BrowserContext:
    context = await browser.new_context(
        service_workers="block", accept_downloads=False, viewport={"width": 1180, "height": 760},
        locale="zh-CN", reduced_motion="reduce",
    )
    context.set_default_timeout(ACTION_MS)
    context.set_default_navigation_timeout(ACTION_MS * 2)

    async def same_origin(route: Route) -> None:
        if origin_of(route.request.url) == target.base_url:
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    async def close_socket(route: WebSocketRoute) -> None:
        await route.close(code=1008, reason="WebSocket is disabled")

    await context.route("**/*", same_origin)
    await context.route_web_socket("**/*", close_socket)
    return context


async def open_page(context: BrowserContext) -> Page:
    page = await context.new_page()
    page.on("dialog", lambda dialog: dialog.dismiss())
    page.on("popup", lambda popup: popup.close())
    return page


async def check_page(page: Page, target: Target, *, reload: bool = False) -> int:
    response = (
        await page.reload(wait_until="domcontentloaded")
        if reload else await page.goto(target.url, wait_until="domcontentloaded")
    )
    if response is None or not response.ok or origin_of(page.url) != target.base_url:
        status = f"（HTTP {response.status}）" if response else ""
        raise WorkbenchError(f"无法打开同源目标页面{status}")
    return response.status


def _locate(root: Page | BrowserLocator, selector: Selector) -> BrowserLocator:
    if selector.by == "role":
        return root.get_by_role(selector.value, name=selector.name, exact=True)
    if selector.by == "label":
        return root.get_by_label(selector.value, exact=True)
    if selector.by == "placeholder":
        return root.get_by_placeholder(selector.value, exact=True)
    if selector.by == "text":
        return root.get_by_text(selector.value, exact=True)
    if selector.by == "test_id":
        return root.get_by_test_id(selector.value)
    return root.locator(f"css={selector.value}")


def locate(page: Page, target: Locator) -> BrowserLocator:
    root = _locate(page, target.within) if target.within else page
    if target.within_text:
        root = root.filter(has_text=target.within_text)
    result = _locate(root, target.selector)
    return result.filter(has_text=target.has_text) if target.has_text else result


async def single(locator: BrowserLocator, *, must_exist: bool = True) -> int:
    if must_exist:
        try:
            await locator.first.wait_for(state="attached", timeout=ASSERT_MS)
        except BrowserTimeout:
            raise WorkbenchError("定位器没有找到元素") from None
    count = await locator.count()
    if count > 1:
        raise WorkbenchError(f"定位器匹配了 {count} 个元素，需要提供更具体的定位")
    if must_exist and not count:
        raise WorkbenchError("定位器没有找到元素")
    return count


_CONTROL_SCRIPT = """(el) => {
  const sensitive = el.closest('input[type="password"],input[type="file"],input[type="hidden"],input[autocomplete="one-time-code"]');
  const loginForm = el.closest('form')?.querySelector('input[type="password"]');
  const button = el.closest('button,a,[role="button"],input[type="submit"]');
  const label = button ? (button.getAttribute('aria-label') || button.innerText || button.value || '').trim() : '';
  return Boolean(sensitive || loginForm) || /(?:登录|登陆|付款|支付|购买|上传|sign\\s*in|log\\s*in|pay\\b|checkout|upload)/i.test(label);
}"""


async def require_supported_control(locator: BrowserLocator) -> None:
    if await locator.evaluate(_CONTROL_SCRIPT, timeout=ACTION_MS):
        raise WorkbenchError("该控件属于登录、付款、上传或敏感输入，不在验收范围内")


async def capture(page: Page, path: Path) -> None:
    await page.screenshot(
        path=str(path), mask=[page.locator(_PRIVATE_INPUTS)], animations="disabled", timeout=ACTION_MS,
    )


async def observe(page: Page, known: list[dict] | None = None) -> dict:
    data = await page.evaluate(_OBSERVE_SCRIPT)
    values = sorted(set(data["privateValues"]), key=len, reverse=True)

    def redact(value: str) -> str:
        for secret in values:
            value = value.replace(secret, "[已隐藏]")
        return value

    catalog = list(known or [])
    seen = {Selector.model_validate(entry["locator"]) for entry in catalog}
    for candidate in data["candidates"]:
        try:
            selector = Selector.model_validate({key: redact(value) for key, value in candidate.items() if key != "context"})
        except ValidationError:
            continue
        if selector in seen:
            continue
        seen.add(selector)
        catalog.append({
            "id": f"E{len(catalog) + 1}", "locator": selector.model_dump(exclude_none=True),
            "description": redact(candidate["context"]),
        })
        if len(catalog) >= 170:
            break
    aria = await page.locator("body").aria_snapshot(timeout=ACTION_MS)
    return {"title": redact(data["title"]), "aria": redact(aria)[:14000], "catalog": catalog}
