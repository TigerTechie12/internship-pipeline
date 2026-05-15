"""Browser assistant: opens application pages and pre-fills common fields.

This is intentionally NOT a fully-automated submitter. It opens the page,
attempts to fill the standard fields (name, email, phone, GitHub, portfolio,
LinkedIn, resume upload), and pastes the cover letter into the clipboard.
You review, fix the long-text questions, and click submit yourself.

Why semi-auto and not fully auto:
  1. Every ATS has slightly different field names. Brittle automation breaks silently.
  2. Most application forms include free-text questions like "Why this company?"
     that deserve a human read.
  3. Greenhouse, Lever, and Ashby ToS prohibit automated submission.
"""
from __future__ import annotations
import asyncio
from pathlib import Path


# Field name candidates we'll try, in order. Each ATS uses slightly different naming.
FIELD_CANDIDATES = {
    "first_name":  ["first_name", "firstName", "first-name", "fname"],
    "last_name":   ["last_name", "lastName", "last-name", "lname"],
    "full_name":   ["name", "fullName", "full_name", "full-name", "applicant_name"],
    "email":       ["email", "emailAddress", "email_address"],
    "phone":       ["phone", "phoneNumber", "phone_number", "mobile"],
    "github":      ["github", "github_url", "githubUrl", "urls[GitHub]", "website_url"],
    "linkedin":    ["linkedin", "linkedin_url", "linkedinUrl", "urls[LinkedIn]"],
    "portfolio":   ["portfolio", "website", "personal_website", "urls[Portfolio]"],
}


async def fill_application(
    url: str,
    applicant: dict,
    resume_path: str,
    cover_letter: str | None = None,
    headed: bool = True,
):
    """Open `url` and pre-fill identity fields. Leaves browser open for you to review."""
    from playwright.async_api import async_playwright  # local import — optional dep

    name = applicant.get("name", "") or ""
    first, _, last = name.partition(" ")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=not headed)
        ctx = await browser.new_context()
        # Put the cover letter on the clipboard so the user can paste it manually.
        if cover_letter:
            await ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=url)
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(1.5)  # let JS-heavy forms hydrate

        async def try_fill(key: str, value: str):
            if not value:
                return
            for name_attr in FIELD_CANDIDATES.get(key, []):
                # try id, name, label associations
                for selector in (
                    f'input[name="{name_attr}"]',
                    f'input[id="{name_attr}"]',
                    f'input[id*="{name_attr}" i]',
                    f'input[name*="{name_attr}" i]',
                ):
                    try:
                        el = await page.query_selector(selector)
                        if el:
                            await el.fill(value)
                            return
                    except Exception:
                        continue

        await try_fill("first_name", first)
        await try_fill("last_name", last)
        await try_fill("full_name", name)
        await try_fill("email", applicant.get("email", ""))
        await try_fill("phone", applicant.get("phone", ""))
        await try_fill("github", applicant.get("github", ""))
        await try_fill("linkedin", applicant.get("linkedin", ""))
        await try_fill("portfolio", applicant.get("portfolio", ""))

        # Attempt resume upload to any file input on the page
        if resume_path and Path(resume_path).exists():
            file_inputs = await page.query_selector_all('input[type="file"]')
            for fi in file_inputs:
                try:
                    await fi.set_input_files(resume_path)
                    break
                except Exception:
                    continue

        # Push cover letter to clipboard for easy paste into long-text fields
        if cover_letter:
            try:
                await page.evaluate(
                    "txt => navigator.clipboard.writeText(txt)", cover_letter
                )
            except Exception:
                pass

        print(f"\n[assistant] Opened {url}")
        print("[assistant] Pre-filled basic fields. Cover letter copied to clipboard.")
        print("[assistant] Review long-form questions, paste the cover letter, then submit.")
        print("[assistant] Press Enter here when you've submitted (or closed the tab) to continue.")
        try:
            await asyncio.get_event_loop().run_in_executor(None, input, "")
        except (EOFError, KeyboardInterrupt):
            pass

        await ctx.close()
        await browser.close()


def run_fill(url: str, applicant: dict, resume_path: str, cover_letter: str | None):
    asyncio.run(fill_application(url, applicant, resume_path, cover_letter))
