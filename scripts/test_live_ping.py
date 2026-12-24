from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from google import genai
from google.genai import types

from skydive.config import SkydiveConfig
from skydive.live_engine import _SYSTEM_INSTRUCTION, _build_tool_declarations
from skydive.models import resolve_live_model


async def test_model(api_key: str, model: str, voice_name: str) -> bool:
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=types.Content(
            parts=[types.Part.from_text(text=_SYSTEM_INSTRUCTION)]
        ),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
            )
        ),
        tools=[types.Tool(function_declarations=_build_tool_declarations())],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
    )
    print(f"Testing {model} ...")
    try:
        async with client.aio.live.connect(model=model, config=config) as session:
            print("  [OK] WebSocket connected with all 18 tools.")
            await session.send_realtime_input(text="Reply with: Skydive online.")
            audio_bytes = 0
            transcript = ""
            async for resp in session.receive():
                sc = getattr(resp, "server_content", None)
                if sc is not None:
                    ot = getattr(sc, "output_transcription", None)
                    if ot and getattr(ot, "text", None):
                        transcript += ot.text
                    mt = getattr(sc, "model_turn", None)
                    if mt and mt.parts:
                        for p in mt.parts:
                            if getattr(p, "inline_data", None) and p.inline_data.data:
                                audio_bytes += len(p.inline_data.data)
                    if getattr(sc, "turn_complete", False):
                        break
            print(f"  [OK] Audio received: {audio_bytes} bytes | Transcript: {transcript.strip()!r}")
            return True
    except Exception as exc:
        print(f"  [FAIL] {model}: {exc}")
        return False


async def main() -> int:
    cfg = SkydiveConfig.load()
    if not cfg.gemini_api_key:
        print("GEMINI_API_KEY is not set.")
        return 1
    candidates = []
    try:
        candidates.append(resolve_live_model(cfg.gemini_api_key, cfg.live_model))
    except Exception as exc:
        print(f"Model discovery error: {exc}")
    for fallback in ("gemini-4-live", "gemini-3.8-live", "gemini-2.5-flash-native-audio-latest"):
        if fallback not in candidates:
            candidates.append(fallback)

    for model in candidates:
        if await test_model(cfg.gemini_api_key, model, cfg.voice_name):
            print(f"\nWINNER: {model}")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
