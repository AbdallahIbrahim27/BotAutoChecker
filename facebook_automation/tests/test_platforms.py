"""Tests for multi-platform support.

The risks worth pinning here are not "does Instagram work" — that needs a real
session — but the ones that would corrupt data silently: a target being routed
to the wrong platform's selectors, one platform's sidebar leaking into another's
reply detection, or a cookie from an unrelated site reading as a valid login.
"""
from __future__ import annotations

import csv
import logging

import pytest

import platforms
import utils
from utils import InvalidTargetURL, PageTarget

LOG = logging.getLogger("test")


def _write_pages(path, rows, header=("PageName", "MessengerURL")):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


# ---------------------------------------------------------------------------
# Registry integrity
# ---------------------------------------------------------------------------
def test_platform_hosts_do_not_overlap():
    """An overlapping host would make routing depend on registry order."""
    seen = {}
    for platform in platforms.ALL:
        for host in platform.hosts:
            assert host not in seen, (
                f"{host} claimed by both {seen.get(host)} and {platform.key}")
            seen[host] = platform.key


def test_instagram_auth_cookie_is_sessionid_not_csrftoken():
    """csrftoken is set for anonymous visitors too.

    Using it would report a logged-out browser as authenticated, and the run
    would fail later as a confusing "composer not found" instead of stopping to
    ask for a login.
    """
    assert platforms.INSTAGRAM.auth_cookie == "sessionid"
    assert platforms.INSTAGRAM.auth_cookie != "csrftoken"


def test_every_platform_is_fully_specified():
    for platform in platforms.ALL:
        assert platform.hosts, f"{platform.key} has no hosts"
        assert platform.auth_cookie
        assert platform.cookie_domain
        assert platform.composer_selectors, f"{platform.key} has no composer selectors"
        assert platform.block_phrases
        assert platform.thread_link_markers
        assert platform.home_url.startswith("https://")
        assert platform.login_url.startswith("https://")


def test_all_hosts_is_the_union():
    union = set()
    for platform in platforms.ALL:
        union |= set(platform.hosts)
    assert set(platforms.ALL_HOSTS) == union


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url,expected", [
    ("https://www.instagram.com/direct/t/17845", "instagram"),
    ("https://instagram.com/direct/t/17845", "instagram"),
    ("https://www.facebook.com/messages/t/123", "messenger"),
    ("https://www.messenger.com/t/123", "messenger"),
    ("https://m.facebook.com/messages/t/123", "messenger"),
])
def test_url_routes_to_the_right_platform(url, expected):
    assert utils.resolve_target_url(url).key == expected


@pytest.mark.parametrize("url", [
    "http://www.instagram.com/direct/t/1",   # not https
    "https://evil.com/direct/t/1",           # not a known host
    "https://instagram.com.evil.com/t/1",    # suffix-confusion attempt
    "file:///etc/passwd",
    "https://fakeinstagram.com/direct/t/1",
])
def test_hostile_urls_are_refused(url):
    with pytest.raises(InvalidTargetURL):
        utils.resolve_target_url(url)


def test_platform_is_inferred_not_declared(tmp_path):
    """There is no Platform column; the host is the single source of truth."""
    path = _write_pages(tmp_path / "pages.csv", [
        ["FB Page", "https://www.facebook.com/messages/t/1"],
        ["IG Page", "https://www.instagram.com/direct/t/2"],
    ])
    targets = utils.read_pages(path, logger=LOG)
    assert [t.platform_key for t in targets] == ["messenger", "instagram"]
    assert [t.platform_label for t in targets] == ["Messenger", "Instagram"]


def test_mixed_platforms_load_from_one_file(tmp_path):
    path = _write_pages(tmp_path / "pages.csv", [
        ["A", "https://www.facebook.com/messages/t/1"],
        ["B", "https://www.instagram.com/direct/t/2"],
        ["C", "https://www.messenger.com/t/3"],
    ])
    targets = utils.read_pages(path, logger=LOG)
    counts = {p.key: n for p, n in utils.platforms_in_use(targets).items()}
    assert counts == {"messenger": 2, "instagram": 1}


def test_platforms_in_use_omits_unused_platforms(tmp_path):
    """A Messenger-only setup must never be prompted for an Instagram login."""
    path = _write_pages(tmp_path / "pages.csv",
                        [["A", "https://www.facebook.com/messages/t/1"]])
    targets = utils.read_pages(path, logger=LOG)
    assert list(utils.platforms_in_use(targets)) == [platforms.MESSENGER]


# ---------------------------------------------------------------------------
# CSV compatibility
# ---------------------------------------------------------------------------
def test_legacy_messengerurl_column_still_works(tmp_path):
    """An existing pages.csv must load untouched after the upgrade."""
    path = _write_pages(tmp_path / "pages.csv",
                        [["A", "https://www.instagram.com/direct/t/1"]],
                        header=("PageName", "MessengerURL"))
    assert utils.read_pages(path, logger=LOG)[0].platform_key == "instagram"


@pytest.mark.parametrize("column", ["ConversationURL", "URL", "ThreadURL"])
def test_neutral_url_column_names_are_accepted(tmp_path, column):
    path = _write_pages(tmp_path / "pages.csv",
                        [["A", "https://www.instagram.com/direct/t/1"]],
                        header=("PageName", column))
    assert len(utils.read_pages(path, logger=LOG)) == 1


def test_row_with_unknown_host_is_skipped_not_fatal(tmp_path, caplog):
    """One bad row must not stop the other targets being monitored."""
    path = _write_pages(tmp_path / "pages.csv", [
        ["Good", "https://www.instagram.com/direct/t/1"],
        ["Bad", "https://twitter.com/messages/2"],
    ])
    with caplog.at_level(logging.ERROR):
        targets = utils.read_pages(path, logger=logging.getLogger("skip"))
    assert [t.name for t in targets] == ["Good"]
    assert "Bad" in caplog.text


# ---------------------------------------------------------------------------
# Reply-reader isolation — the data-corruption risk
# ---------------------------------------------------------------------------
def test_instagram_thread_markers_match_its_url_shape():
    """The sidebar filter must recognise Instagram's own thread links.

    If it does not, every row of Instagram's conversation list — each showing
    another chat's name and a preview of its latest message — is read as part of
    the open thread and mis-attributed as a reply.
    """
    href = "/direct/t/17845112233445566"
    assert any(m in href for m in platforms.INSTAGRAM.thread_link_markers)


def test_messenger_markers_still_match_messenger_links():
    for href in ("/messages/t/123", "/t/123"):
        assert any(m in href for m in platforms.MESSENGER.thread_link_markers)


def test_reply_monitor_passes_its_platform_markers_to_the_page():
    """A monitor built for Instagram must not filter with Messenger's markers."""
    import monitor as monitor_module

    captured = {}

    class FakePage:
        async def evaluate(self, _script, arg=None):
            captured.update(arg or {})
            return {"ok": True, "reason": "", "bubbles": []}

    import asyncio
    reader = monitor_module.ReplyMonitor(FakePage(), LOG, platforms.INSTAGRAM)
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
        reader.read_bubbles())
    assert "/direct/t/" in captured["threadMarkers"]


# ---------------------------------------------------------------------------
# Client wiring
# ---------------------------------------------------------------------------
def test_conversation_client_uses_its_platform_selectors():
    import messenger as messenger_module

    client = messenger_module.ConversationClient(object(), LOG, platforms.INSTAGRAM)
    assert client.platform is platforms.INSTAGRAM
    assert any("textarea" in s for s in client.platform.composer_selectors), (
        "Instagram has shipped a <textarea> composer; dropping that candidate "
        "would break sending on the rollout that still uses it")


def test_messengerclient_alias_still_exists():
    """Older imports and the existing suite refer to MessengerClient."""
    import messenger as messenger_module
    assert messenger_module.MessengerClient is messenger_module.ConversationClient


def test_client_defaults_to_messenger():
    import messenger as messenger_module
    assert messenger_module.ConversationClient(object(), LOG).platform is (
        platforms.MESSENGER)


def test_page_target_defaults_to_messenger():
    assert PageTarget(name="x", url="https://www.messenger.com/t/1").platform is (
        platforms.MESSENGER)
