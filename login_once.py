import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        await page.goto("https://www.instagram.com/accounts/login/")

        print("👉 Login manually in browser")
        print("👉 Wait until you see your feed")
        input("Press ENTER after login...")

        await context.storage_state(path="state.json")
        print("Session saved ✅")

        await browser.close()

asyncio.run(main())