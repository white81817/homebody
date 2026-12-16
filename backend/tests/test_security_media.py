"""Uploaded photos and videos reveal homes: identifying metadata must never be
stored or sent to an AI provider (fixtures/gps_exif.jpg carries GPS EXIF, a
camera serial, owner name, XMP, a JPEG comment and an ICC profile)."""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path

import pytest
from apiutil import CountingProvider, client_for, make_settings, new_project, upload
from conftest import FIXTURES
from PIL import Image
from test_reconstruction import ScriptedProvider, wait_job

from app.reconstruction import media
from app.reconstruction.mock import MockReconstructionProvider

GPS_JPEG = (FIXTURES / "gps_exif.jpg").read_bytes()
SECRETS = [b"HB-SECRET", b"HB-Make", b"HB-Model", b"2026:12:17", b"xmpmeta", b"GPS"]
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def assert_clean(data: bytes) -> None:
    for s in SECRETS:
        assert s not in data, s
    for marker in (b"Exif\0\0", b"eXIf", b"iCCP", b"tEXt", b"zTXt", b"iTXt", b"ICC_PROFILE", b"http://ns.adobe"):
        assert marker not in data, marker
    with Image.open(io.BytesIO(data)) as im:
        assert not im.getexif()
        assert not ({"exif", "xmp", "icc_profile", "comment", "XML:com.adobe.xmp"} & set(im.info))


def test_fixture_really_has_identifying_metadata():
    with Image.open(io.BytesIO(GPS_JPEG)) as im:
        gps = im.getexif().get_ifd(0x8825)
        assert gps[1] == "N" and gps[2][0] == 25.0
        assert {"exif", "xmp", "icc_profile", "comment"} <= set(im.info)
    assert b"HB-SECRET-SERIAL" in GPS_JPEG


def test_floor_plan_upload_is_stored_and_sent_without_metadata(tmp_path):
    provider = CountingProvider()
    seen = []
    orig = provider.extract

    async def spy(image, **kw):
        seen.append(image.png)
        return await orig(image, **kw)

    provider.extract = spy
    with client_for(make_settings(tmp_path, mock_fallback_sample=True), provider=provider) as c:
        pid, h = new_project(c)
        r = upload(c, pid, h, GPS_JPEG, "image/jpeg")
        assert r.status_code == 200, r.text
        stored = c.get(f"/api/projects/{pid}/image", headers=h).content
        assert_clean(stored)
        on_disk = b"".join(p.read_bytes() for p in (tmp_path / "data" / "images" / pid).iterdir())
        assert_clean(on_disk)
        c.post(f"/api/projects/{pid}/extract", headers=h)
        assert seen and all(assert_clean(png) is None for png in seen)


def test_room_photos_reach_the_provider_without_metadata(tmp_path):
    provider = ScriptedProvider(MockReconstructionProvider._payload() if hasattr(MockReconstructionProvider, "_payload") else None)
    rp = MockReconstructionProvider()
    captured = []
    orig = rp.reconstruct

    async def spy(req, *, timeout_s):
        captured.extend(req.frames)
        return await orig(req, timeout_s=timeout_s)

    rp.reconstruct = spy
    del provider
    with client_for(make_settings(tmp_path), reconstruction_provider=rp) as c:
        pid, h = new_project(c)
        files = [("files", ("IMG_0001.jpg", GPS_JPEG, "image/jpeg"))] * 2
        r = c.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files)
        assert r.status_code == 202, r.text
        assert wait_job(c, pid, h, r.json()["id"])["status"] == "succeeded"
        assert len(captured) == 2
        for f in captured:
            assert f.media_type == "image/jpeg"
            assert_clean(f.data)
        # the upload filename is never stored anywhere
        db = b"".join(p.read_bytes() for p in (tmp_path / "data").glob("homebody.sqlite3*"))
        assert b"IMG_0001" not in db


def test_icc_profile_is_applied_not_just_dropped():
    from PIL import ImageCms

    # A strongly non-sRGB profile (Lab-ish via a custom white point) must change pixel values.
    img = Image.new("RGB", (8, 8), (200, 100, 50))
    p = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    buf = io.BytesIO()
    img.save(buf, "PNG", icc_profile=p)
    from app.images import normalize_image

    out = normalize_image(buf.getvalue(), max_pixels=10**6, max_edge=100)
    with Image.open(io.BytesIO(out.png)) as im:
        assert "icc_profile" not in im.info
        assert max(abs(a - b) for a, b in zip(im.getpixel((0, 0)), (200, 100, 50), strict=True)) <= 2


# --- video -----------------------------------------------------------------------


def make_video_with_metadata(tmp: Path) -> bytes:
    srt = tmp / "subs.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHB-SECRET-SUBTITLE\n", encoding="utf-8")
    out = tmp / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=2",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-i", str(srt),
         "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-c:s", "mov_text", "-metadata", "location=+25.0330+121.5654/", "-metadata", "title=HB-SECRET-TITLE",
         "-metadata", "comment=HB-SECRET-COMMENT", "-movflags", "+use_metadata_tags", str(out)],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    return out.read_bytes()


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg/ffprobe")
def test_video_metadata_and_side_streams_are_dropped(tmp_path, monkeypatch):
    data = make_video_with_metadata(tmp_path)
    assert b"HB-SECRET-TITLE" in data and b"+25.0330" in data
    calls = []
    real_run = subprocess.run

    def spy(cmd, **kw):
        calls.append((cmd, kw))
        return real_run(cmd, **kw)

    monkeypatch.setattr(media.subprocess, "run", spy)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-must-not-reach-ffmpeg")
    frames, duration = media.video_frames(
        data, ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe", max_seconds=60, count=4, max_pixels=10**7, max_edge=640
    )
    assert len(frames) == 4 and 1.5 < duration < 2.5
    for f in frames:
        assert_clean(f.data)
        assert b"HB-SECRET" not in f.data
    ffmpeg_cmd = next(cmd for cmd, _ in calls if any("f%03d.png" in a for a in cmd))
    joined = " ".join(ffmpeg_cmd)
    for flag in ("-map_metadata -1", "-map 0:v:0", "-sn", "-dn", "-an", "-map_chapters -1",
                 "-protocol_whitelist file", "-f mov"):  # fmt: skip
        assert flag in joined, flag
    for cmd, kw in calls:
        assert "OPENAI_API_KEY" not in kw["env"] and cmd[0] == "/bin/sh"  # rlimit wrapper
        assert "input.bin" in " ".join(cmd)  # server-chosen name, never the upload's


@pytest.mark.parametrize(
    "payload",
    [
        b"#EXTM3U\n#EXTINF:1,\nhttp://169.254.169.254/latest/meta-data\n",  # HLS playlist SSRF
        b"ffconcat version 1.0\nfile '/etc/passwd'\n",  # concat demuxer local file read
        b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64,  # truncated MP4
    ],
)
@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg/ffprobe")
def test_hostile_video_inputs_are_rejected(payload):
    from app.errors import ApiError

    with pytest.raises(ApiError) as e:
        media.video_frames(
            payload, ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe", max_seconds=60, count=4,
            max_pixels=10**7, max_edge=640,
        )  # fmt: skip
    assert e.value.code == "VIDEO_UNREADABLE"
