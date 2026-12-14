import pytest

from app.infrastructure.browser_act import accepted_note_url, publish_note_comment


def test_only_substack_note_urls_can_be_opened() -> None:
    assert accepted_note_url("https://substack.com/@marmioni/note/c-411854007")
    assert accepted_note_url("https://substack.com/profile/marmioni/note/c-55")
    assert accepted_note_url("https://substack.com/note/c-55")
    assert not accepted_note_url("https://substack.com/note/c-0")
    assert not accepted_note_url("https://substack.com/@marmioni/note/c-55?utm=1")
    assert not accepted_note_url("https://marmioni.substack.com/p/hola")
    assert not accepted_note_url("https://evil.example/note/c-55")
    assert not accepted_note_url("http://substack.com/note/c-55")


@pytest.mark.asyncio
async def test_missing_browser_does_not_open_a_connection(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "app.infrastructure.browser_act.SOCKET", tmp_path / "missing.sock",
    )
    assert await publish_note_comment(
        "https://substack.com/note/c-55", "Hola",
    ) == "unavailable"
    assert await publish_note_comment("https://evil.example", "Hola") == "unavailable"
