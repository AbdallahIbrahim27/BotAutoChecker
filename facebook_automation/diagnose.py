"""Read-only reply-detection diagnostic (sends nothing).

Opens each conversation and dumps ground truth about what the reply reader sees:
the composer position, and every text element in ``[role="main"]`` with its
x-position and whether it sits inside a conversation link (the left sidebar).
Also prints what the current reader in ``monitor.py`` would return.

Run it with the automation STOPPED (they share one browser profile):

    python diagnose.py                 # every page in pages.csv
    python diagnose.py "Dar El"        # only pages whose name contains this
"""
from __future__ import annotations

import asyncio
import sys
from typing import Optional

from playwright.async_api import async_playwright

import config
import utils
from logger import get_logger
from login import SessionManager
from messenger import MessengerClient
from monitor import ReplyMonitor

# Ground-truth dump: composer box + every leaf text node in main, flagged with
# its x-centre and whether it is inside a conversation link (sidebar row).
_DUMP_JS = r"""
() => {
  const main = document.querySelector('[role="main"]');
  if (!main) return { composer: null, items: [] };
  const composer = main.querySelector('[contenteditable="true"][role="textbox"]')
                || main.querySelector('div[role="textbox"]');
  const comp = composer ? composer.getBoundingClientRect() : null;
  const inConvoLink = (el) => {
    const a = el.closest('a[href]');
    if (!a) return false;
    const href = a.getAttribute('href') || '';
    return href.includes('/t/') || href.includes('/messages/');
  };
  const items = [];
  main.querySelectorAll('div[dir="auto"]').forEach((el) => {
    if (el.querySelector('div[dir="auto"]')) return;
    const text = (el.innerText || '').trim();
    if (!text) return;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return;
    items.push({
      text: text.slice(0, 60),
      cx: Math.round((r.left + r.right) / 2),
      left: Math.round(r.left),
      link: inConvoLink(el),
    });
  });
  return {
    composer: comp
      ? { left: Math.round(comp.left), right: Math.round(comp.right),
          center: Math.round((comp.left + comp.right) / 2) }
      : null,
    items,
  };
}
"""


async def _run(name_filter: Optional[str]) -> None:
    log = get_logger()
    pages = utils.read_pages(config.PAGES_CSV)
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
            page = await session.ensure_login(context)
            for target in pages:
                print("\n" + "=" * 74)
                print(f"{target.name}")
                print(target.url)
                print("=" * 74)

                messenger = MessengerClient(page, log)
                monitor = ReplyMonitor(page, log)
                await messenger.open_conversation(target.url)

                dump = await page.evaluate(_DUMP_JS)
                comp = dump.get("composer")
                print(f"  composer: {comp}")
                print("  all text in [role=main]  (link=inside a conversation link):")
                for it in dump.get("items", []):
                    side = "LINK(sidebar)" if it["link"] else "             "
                    print(f"    cx={it['cx']:>5}  left={it['left']:>5}  {side} | {it['text']}")

                detected = await monitor._read_bubbles()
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
    asyncio.run(_run(sys.argv[1] if len(sys.argv) > 1 else None))


if __name__ == "__main__":
    main()
