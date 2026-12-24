"""Playwright coverage for browser recording -> WAV -> DeepSeek ASR transcription."""
from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import threading
import wave
from pathlib import Path

import requests
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import app as chat_app  # noqa: E402
import mock_llm  # noqa: E402


from test_ui_support import CHROME  # noqa: E402
SHOTS = ROOT / "screenshots"


def make_fake_audio(path: Path) -> None:
    rate = 48000
    seconds = 2
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(rate)
        frames = bytearray()
        for index in range(rate * seconds):
            value = int(0.25 * 32767 * math.sin(2 * math.pi * 440 * index / rate))
            frames.extend(struct.pack("<h", value))
        wav_file.writeframes(bytes(frames))


def run() -> None:
    SHOTS.mkdir(exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory()
    fake_audio = Path(temp_dir.name) / "fake_audio.wav"
    make_fake_audio(fake_audio)
    mock_server, mock_thread, mock, mock_url = mock_llm.start_mock()
    saved_user_env = chat_app._windows_user_env
    chat_app._windows_user_env = lambda name: ""  # type: ignore[assignment]
    saved_env = {key: os.environ.pop(key) for key in ("DEEPSEEK_API_KEY", "CHAT_TREE_API_KEY") if key in os.environ}
    app_server = chat_app.create_server("127.0.0.1", 0, Path(temp_dir.name) / "ui_voice.db")
    app_thread = threading.Thread(target=app_server.serve_forever, daemon=True)
    app_thread.start()
    base_url = app_server.base_url
    console_errors: list[str] = []
    page_errors: list[str] = []
    pw = None
    browser = None
    try:
        r = requests.put(
            base_url + "/api/settings",
            json={"base_url": mock_url, "model": "deepseek-flash", "api_key": "test-key"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        mock.asr_text = "语音转写测试：上海今天天气怎么样？"

        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            executable_path=CHROME,
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-gpu",
                "--hide-scrollbars",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={fake_audio.as_posix()}",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="zh-CN")
        page = context.new_page()
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(base_url + "/", wait_until="networkidle")
        page.wait_for_selector("#welcome:not([hidden])")

        assert page.locator("#voice-btn").is_visible()
        assert page.get_attribute("#voice-btn", "aria-pressed") == "false"
        assert page.inner_text("#voice-btn-text") == "语音"
        page.click("#voice-btn")
        page.wait_for_selector("#voice-btn.is-recording", timeout=10000)
        assert page.get_attribute("#voice-btn", "aria-pressed") == "true"
        assert "停止" in page.inner_text("#voice-btn-text")
        assert page.locator("#composer-input").is_disabled(), "输入框应在录音期间锁定"
        page.wait_for_timeout(1300)
        page.click("#voice-btn")
        page.wait_for_function(
            "(expected) => document.querySelector('#composer-input').value === expected",
            arg=mock.asr_text,
            timeout=20000,
        )
        page.wait_for_function("() => !document.querySelector('#voice-btn').classList.contains('is-recording')")
        assert len(mock.asr_requests) == 1
        asr_request = mock.asr_requests[0]
        assert asr_request["has_file"] is True
        assert asr_request["has_wav"] is True, "浏览器录制的音频应被转换为 16 位 PCM WAV"
        assert asr_request["size"] > 44
        assert page.inner_text("#voice-btn-text") == "语音"
        assert page.locator("#send-btn").is_enabled()
        page.evaluate("() => document.querySelectorAll('.toast').forEach((el) => el.click())")
        page.wait_for_timeout(350)
        page.screenshot(path=str(SHOTS / "24-voice-input.png"))
        print("PASS V1: microphone button records, converts to WAV, calls backend ASR, and fills the composer")

        # The transcribed text is ordinary editable input; send it as a normal chat question.
        page.click("#send-btn")
        page.wait_for_function(
            "() => document.querySelector('#tree-map')?.dataset.totalQuestions === '1' && "
            "!document.querySelector('#composer').classList.contains('is-busy')",
            timeout=15000,
        )
        assert page.locator(".msg.user").first.inner_text() == mock.asr_text
        assert page.locator(".msg.assistant .md").first.is_visible()
        assert page.input_value("#composer-input") == ""
        print("PASS V2: transcribed text is editable in the composer and sends as a normal chat question")

        # Voice master switch hides the microphone button.
        page.click("#model-chip")
        page.wait_for_selector("#settings-modal:not([hidden])")
        assert page.is_checked("#settings-voice-input-enabled")
        page.uncheck("#settings-voice-input-enabled")
        page.click("#settings-save-btn")
        page.wait_for_selector("#settings-modal", state="hidden")
        assert page.locator("#voice-btn").is_hidden()
        saved = requests.get(base_url + "/api/settings", timeout=10).json()
        assert saved["voice_input_enabled"] is False
        print("PASS V3: voice master switch hides the microphone control and persists")

        assert not page_errors, f"page errors: {page_errors}"
        assert not console_errors, f"console errors: {console_errors}"
        print("PASS V4: no browser errors during recording/transcription")
        context.close()
    finally:
        if browser is not None:
            browser.close()
        if pw is not None:
            pw.stop()
        app_server.shutdown()
        app_server.server_close()
        app_thread.join(timeout=3)
        mock_llm.stop_mock(mock_server, mock_thread)
        chat_app._windows_user_env = saved_user_env  # type: ignore[assignment]
        os.environ.update(saved_env)
        temp_dir.cleanup()


if __name__ == "__main__":
    run()
