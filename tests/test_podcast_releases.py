import json
from pathlib import Path
from unittest.mock import Mock
import urllib.request
from io import BytesIO
from email.message import Message
import xml.etree.ElementTree as ET

import pytest

from cli import podcast, health_check
from core.health import EpisodeInfo, ITUNES_NS, check_podcast_episode
from site_builder.build import _load_podcasts, _render_podcast_player
from site_builder.feeds import _render_podcast_feeds

REPO = "owner/digest"
DAY = "2026-12-22"
BASE = f"https://github.com/{REPO}/releases/download/podcast-{DAY}/"


@pytest.mark.parametrize("lang,suffix", [("zh-TW", ""), ("ja", "-ja"), ("ko", "-ko"), ("en", "-en")])
def test_release_and_legacy_survive_checkout(tmp_path, lang, suffix):
    folder = tmp_path / "podcast"
    folder.mkdir()
    old = folder / f"2026-12-21{suffix}.mp3"
    old.write_bytes(b"old")
    issue = tmp_path / f"{DAY}.json"
    issue.write_text(json.dumps({"date": DAY, "entries": [{"title": "AI", "score": 9}]}))

    def synth(script, path, *args):
        path.write_bytes(b"audio" * 17)
        return "fake", 413.0

    upload = Mock(side_effect=lambda path: BASE + path.name)
    args = dict(lang=lang, backend="template", tts_fn=synth, upload=upload)
    path = podcast.generate_podcast_for_issue(issue, folder, **args)
    size = path.stat().st_size
    path.unlink()
    podcast.generate_podcast_for_issue(issue, folder, **args)
    upload.assert_called_once_with(path)
    feeds = dict(_render_podcast_feeds(tmp_path, "https://aidailycast.com/"))
    new, legacy = ET.fromstring(feeds[f"podcast{suffix}.xml"]).findall("channel/item")
    assert new.find("enclosure").attrib == {
        "url": BASE + path.name, "length": str(size), "type": "audio/mpeg"
    }
    assert new.findtext(f"{{{ITUNES_NS}}}duration") == "413"
    assert legacy.find("enclosure").get("url") == f"https://aidailycast.com/audio/{old.name}"
    for item, file in [(new, path), (legacy, old)]:
        assert item.findtext("guid") == f"https://tateru199988121-arch.github.io/ai-daily-digest/audio/{file.name}"
    assert BASE + path.name in _render_podcast_player(_load_podcasts(tmp_path)[DAY], asset_prefix="../")
    podcast.prune_old_podcasts(folder, 1)
    assert not old.exists()
    assert path.with_suffix(".json").exists()


@pytest.mark.parametrize("exists", [True, False])
def test_upload(tmp_path, exists):
    from cli.podcast_release import upload_episode

    path = tmp_path / f"{DAY}-ja.mp3"
    path.write_bytes(b"audio")
    client = Mock()
    release = {"id": 23, "assets": [{"name": path.name, "id": 9}] if exists else []}
    client.get.return_value.status_code = 200 if exists else 404
    client.get.return_value.json.return_value = release
    client.post.return_value.json.return_value = release
    assert upload_episode(path, REPO, client) == BASE + path.name
    if exists:
        client.delete.assert_called_once_with(f"https://api.github.com/repos/{REPO}/releases/assets/9")
    else:
        assert client.post.call_args_list[0].kwargs["json"]["tag_name"] == f"podcast-{DAY}"
    client.post.assert_called_with(
        f"https://uploads.github.com/repos/{REPO}/releases/23/assets",
        params={"name": path.name}, content=b"audio", headers={"Content-Type": "audio/mpeg"},
    )
    client.post.return_value.raise_for_status.assert_called()


def test_workflow():
    assert "output/podcast/*.mp3" in Path(".gitignore").read_text().splitlines()
    workflow = Path(".github/workflows/auto-update.yml").read_text()
    assert "git add -f output" not in workflow
    assert ":(exclude)output/podcast/*.mp3" in workflow
    assert "--release-repo" in workflow


def test_release_health_range():
    url = BASE + DAY + ".mp3"
    fetch = Mock(side_effect=[(200, {}, ""), (206, {"Content-Range": "bytes 0-0/5000000", "Content-Length": "1"}, "")])
    result = health_check.probe_audio(url, fetch, lambda _: None)
    assert result.content_length == 5000000
    episode = EpisodeInfo(title="今日人工智慧新聞", audio_url=url, duration_sec=413, enclosure_length=5000000)
    assert not check_podcast_episode("zh-TW", episode, DAY, result)


def test_redirect_and_range_without_network(monkeypatch):
    url = BASE + DAY + ".mp3"
    target = "https://release-assets.githubusercontent.com/example"
    requests = []

    class FakeHTTPS(urllib.request.HTTPSHandler):
        def https_open(self, req):
            requests.append(req)
            headers = Message()
            if req.full_url == url:
                headers["Location"] = target
                status = 302
            elif req.has_header("Range"):
                headers["Content-Range"] = "bytes 0-0/5000000"
                status = 206
            else:
                status = 200
            response = urllib.response.addinfourl(BytesIO(), headers, req.full_url, status)
            response.msg = "mock"
            return response

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), FakeHTTPS())
    monkeypatch.setattr(urllib.request, "urlopen", opener.open)
    result = health_check.probe_audio(url, health_check.default_http_fetch, lambda _: None)
    assert result.content_length == 5000000
    assert requests[0].get_method() == "HEAD"
    assert requests[-1].full_url == target
    assert requests[-1].get_header("Range") == "bytes=0-0"


def test_failed_upload_does_not_publish_metadata_or_prune(tmp_path):
    issue = tmp_path / f"{DAY}.json"
    issue.write_text(json.dumps({"date": DAY, "entries": [{"title": "AI", "score": 9}]}))
    folder = tmp_path / "podcast"
    folder.mkdir()
    old = folder / "2026-12-21.mp3"
    old.write_bytes(b"old")

    def synth(script, path, *args):
        path.write_bytes(b"audio")
        return "fake", 413.0

    with pytest.raises(podcast.UploadError):
        podcast.generate_podcast_for_issue(
            issue, folder, backend="template", keep_latest=1, tts_fn=synth,
            upload=Mock(side_effect=RuntimeError("failed")),
        )
    assert not (folder / f"{DAY}.json").exists()
    assert old.read_bytes() == b"old"
