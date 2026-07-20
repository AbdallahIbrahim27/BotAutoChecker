"""Read-only reply-detection diagnostic (sends nothing).

Opens each conversation and dumps ground truth about what the reply reader sees:
the composer position, and every text element in ``[role="main"]`` with its
x-position and whether it sits inside a conversation link (the left sidebar).
Also prints what the current reader in ``monitor.py`` would return.

Run it with the automation STOPPED (they share one browser profile):

    python diagnose.py                          # every target in pages.csv
    python diagnose.py "Dar El"                 # names containing this
    python diagnose.py --platform instagram     # only Instagram targets
    python diagnose.py --platform instagram "MSA"

Use ``--platform instagram`` after adding an Instagram conversation URL to
pages.csv and logging in once. Its output is ground truth for which composer
selector actually matches, which is the one thing that cannot be determined
without a real authenticated session.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Optional

from playwright.async_api import async_playwright

import config
import utils
from logger import get_logger
from login import ProfileLock, ProfileLocked, SessionManager
import platforms
from messenger import ConversationClient
from monitor import DUMP_JS, ReplyMonitor


async def _run(name_filter: Optional[str],
               platform_key: Optional[str] = None) -> None:
    log = get_logger()
    pages = utils.read_pages(config.PAGES_CSV, logger=log)

    if platform_key:
        wanted = platforms.by_key(platform_key)
        if wanted is None:
            print(f"Unknown platform '{platform_key}'. "
                  f"Known: {', '.join(platforms.keys())}")
            return
        pages = [p for p in pages if p.platform is wanted]
        if not pages:
            print(f"No {wanted.label} targets in pages.csv. Add one first — "
                  f"for {wanted.label} that looks like {wanted.home_url}direct/t/<id>"
                  if wanted.key == "instagram" else
                  f"No {wanted.label} targets in pages.csv.")
            return

    if name_filter:
        needle = name_filter.strip().lower()
        pages = [p for p in pages if needle in p.name.lower()]
        if not pages:
            print(f"No page in pages.csv matches '{name_filter}'.")
            return

    async with async_playwright() as playwright:
        session = SessionManager(playwright, log)
        context = await session.launch()
        try:
            page = await session.ensure_login(
                context, list(utils.platforms_in_use(pages)))
            for target in pages:
                print("\n" + "=" * 74)
                print(f"{target.name}   [{target.platform_label}]")
                print(target.url)
                print("=" * 74)

                client = ConversationClient(page, log, target.platform)
                monitor = ReplyMonitor(page, log, target.platform)
                await client.open_conversation(target.url)

                print(f"  composer selectors tried, in order:")
                for sel in target.platform.composer_selectors:
                    try:
                        n = await page.locator(sel).count()
                    except Exception:
                        n = -1
                    mark = "MATCH" if n > 0 else ("err" if n < 0 else "  -  ")
                    print(f"    [{mark}] {sel}")

                # DUMP_JS is imported from monitor so the diagnostic reports on
                # the same traversal and sidebar filter the production reader
                # uses; a local copy could drift and describe logic no longer
                # in effect.
                dump = await page.evaluate(DUMP_JS, {
                    "threadMarkers": list(target.platform.thread_link_markers),
                })
                comp = dump.get("composer")
                print(f"  composer: {comp}")
                if not comp:
                    print("  !! no composer found - the reader would reject this thread")
                elif comp.get("width", 0) < config.MIN_COMPOSER_WIDTH:
                    print(
                        f"  !! composer is only {comp['width']}px wide (min "
                        f"{config.MIN_COMPOSER_WIDTH}) - the reader would reject this thread"
                    )
                print("  all text in [role=main]  (link=inside a conversation link):")
                for it in dump.get("items", []):
                    side = "LINK(sidebar)" if it["link"] else "             "
                    print(f"    cx={it['cx']:>5}  left={it['left']:>5}  {side} | {it['text']}")

                detected = await monitor.read_bubbles()
                incoming = [b["text"] for b in detected if b.get("incoming")]
                print(f"\n  READER would treat these as INCOMING (reply candidates): {len(incoming)}")
                for t in incoming:
                    print(f"    -> {t[:70]}")
        finally:
            await session.save_storage_state(context)
            await context.close()


def main() -> None:
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(
        description="Read-only reply-detection diagnostic (sends nothing).")
    parser.add_argument("name", nargs="?", default=None,
                        help="only targets whose name contains this")
    parser.add_argument("--platform", choices=platforms.keys(), default=None,
                        help="only targets on this platform")
    args = parser.parse_args()
    # Take the same profile lock main.py uses: both drive the one Chromium
    # profile, and running them together corrupts it. This replaces the docstring
    # warning with an enforced check.
    try:
        with ProfileLock():
            asyncio.run(_run(args.name, args.platform))
    except ProfileLocked as exc:
        print(f"\n{exc}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
