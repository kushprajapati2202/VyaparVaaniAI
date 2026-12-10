"""Real native audio-to-audio E2E test against a RUNNING VyaparVaani server.

Synthesizes real Gujarati & Hindi/Hinglish speech (edge-tts -> ffmpeg -> 16 kHz mono PCM16),
mixes subtle counter ambient noise, streams binary PCM16 frames over /api/v1/voice/live
just like the browser AudioWorklet, and verifies:
  1. Gemini Live transcribes raw PCM16 audio and calls propose_order (Gujarati + noise)
  2. Spoken barge-in / Hinglish correction updates the pending order
  3. Spoken confirmation executes confirm_action and mutates DB inventory & khata

Usage:
    python tests/qa_audio_e2e.py
    VV_BASE_URL=https://vyaparvaani-4zj7fv2fpa-el.a.run.app python tests/qa_audio_e2e.py
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time

import edge_tts
import httpx
import imageio_ffmpeg
import numpy as np
import websockets

BASE = os.environ.get("VV_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
API = f"{BASE}/api/v1"
WS_URL = BASE.replace("https://", "wss://").replace("http://", "ws://") + "/api/v1/voice/live"
SAMPLE_RATE = 16000
CHUNK_SAMPLES = 800  # 50 ms frames @ 16 kHz (matches browser AudioWorklet)


async def synth_pcm16(text: str, voice: str, noise_rms: float = 0.006) -> bytes:
    """Synthesize speech with edge-tts, convert to 16 kHz mono PCM16, and mix counter noise."""
    with tempfile.TemporaryDirectory() as tmp:
        mp3_path = os.path.join(tmp, "speech.mp3")
        raw_path = os.path.join(tmp, "speech.pcm")
        await edge_tts.Communicate(text, voice).save(mp3_path)
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run(
            [ffmpeg, "-y", "-i", mp3_path, "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "s16le", raw_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        pcm = np.fromfile(raw_path, dtype=np.int16).astype(np.float32) / 32768.0
    # Add 1.2 s trailing silence so server-side VAD detects end-of-speech cleanly
    silence = np.zeros(int(SAMPLE_RATE * 1.2), dtype=np.float32)
    signal = np.concatenate([pcm, silence])
    if noise_rms > 0:
        rng = np.random.default_rng(42)
        signal = np.clip(signal + rng.normal(0.0, noise_rms, size=signal.shape), -1.0, 1.0)
    return (signal * 32767.0).astype(np.int16).tobytes()


async def stream_pcm(ws, pcm_bytes: bytes) -> None:
    step = CHUNK_SAMPLES * 2  # int16 = 2 bytes/sample
    for i in range(0, len(pcm_bytes), step):
        await ws.send(pcm_bytes[i : i + step])
        await asyncio.sleep(0.03)


async def wait_turn(ws, timeout: float = 45.0):
    events, audio_bytes, spoke = [], 0, False
    start = time.time()
    while time.time() - start < timeout:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=max(1.0, timeout - (time.time() - start)))
        except asyncio.TimeoutError:
            break
        if isinstance(raw, bytes):
            audio_bytes += len(raw)
            spoke = True
            continue
        ev = json.loads(raw)
        events.append(ev)
        if ev["type"] == "turn_complete" and spoke:
            break
    return events, audio_bytes


async def run() -> int:
    results = []

    def record(tc: str, name: str, ok: bool, detail: str) -> None:
        results.append((tc, name, "PASS" if ok else "FAIL", detail))
        print(f"  {'PASS' if ok else 'FAIL'}: {detail}")

    print("Synthesizing Gujarati & Hindi PCM16 audio with counter noise...")
    order_pcm = await synth_pcm16("રાહુલભાઈને દસ કિલો ચોખા અને પાંચ કિલો ખાંડ આપવાના છે, ખાતામાં લખજો.", "gu-IN-DhwaniNeural")
    corr_pcm = await synth_pcm16("नहीं नहीं, चावल पंद्रह किलो कर दो.", "hi-IN-SwaraNeural")
    confirm_pcm = await synth_pcm16("हाँ, कन्फर्म कर दो.", "hi-IN-SwaraNeural")

    async with httpx.AsyncClient(timeout=20) as http:
        await http.post(f"{API}/inventory/restock")
        rice0 = next(p for p in (await http.get(f"{API}/inventory")).json() if p["name"] == "Rice")["current_stock"]

        async with websockets.connect(WS_URL, max_size=None) as ws:
            started = json.loads(await ws.recv())
            assert started["type"] == "session_started" and started["mode"] == "live", started
            _, greet_audio = await wait_turn(ws)
            record("AUD-01", "Live audio session + greeting", greet_audio > 0, f"greeting={greet_audio}B PCM16")

            print("\n[AUD-02] Streaming noisy Gujarati PCM16 order...")
            await stream_pcm(ws, order_pcm)
            evs, out_audio = await wait_turn(ws)
            user_tr = " ".join(e["text"] for e in evs if e["type"] == "transcript" and e["role"] == "user")
            prop = [e for e in evs if e["type"] == "tool_call" and e["tool"] == "propose_order" and e["success"]]
            print(f"    INPUT_TR: {user_tr}\n    TOOLS   : {[(e['tool'], e.get('success'), e.get('error_code'), e.get('args'), e.get('result')) for e in evs if e['type'] == 'tool_call']}")
            record("AUD-02", "Gujarati PCM16 + noise -> propose_order",
                   bool(prop) and prop[-1]["result"]["total_amount"] == 825.0 and out_audio > 0,
                   f"total=₹{prop[-1]['result']['total_amount'] if prop else None}, reply_audio={out_audio}B")

            print("\n[AUD-03] Streaming Hindi spoken correction PCM16...")
            await stream_pcm(ws, corr_pcm)
            evs, out_audio2 = await wait_turn(ws)
            upd = [e for e in evs if e["type"] == "tool_call" and e["tool"] in ("update_pending_order", "propose_order") and e["success"]]
            print(f"    TOOLS   : {[(e['tool'], e.get('success'), e.get('error_code'), e.get('args'), e.get('result')) for e in evs if e['type'] == 'tool_call']}")
            record("AUD-03", "Spoken correction PCM16 -> 15 kg rice",
                   bool(upd) and upd[-1]["result"].get("total_amount") == 1125.0 and out_audio2 > 0,
                   f"updated total=₹{upd[-1]['result'].get('total_amount') if upd else None}")

            print("\n[AUD-04] Streaming spoken confirm PCM16...")
            await stream_pcm(ws, confirm_pcm)
            evs, out_audio3 = await wait_turn(ws)
            conf = [e for e in evs if e["type"] == "tool_call" and e["tool"] == "confirm_action" and e["success"]]
            rice1 = next(p for p in (await http.get(f"{API}/inventory")).json() if p["name"] == "Rice")["current_stock"]
            print(f"    TOOLS   : {[(e['tool'], e.get('success'), e.get('error_code'), e.get('args'), e.get('result')) for e in evs if e['type'] == 'tool_call']}")
            record("AUD-04", "Spoken confirm PCM16 -> DB stock updated",
                   bool(conf) and rice1 == rice0 - 15 and out_audio3 > 0,
                   f"rice {rice0} -> {rice1}")

    print("\n" + "=" * 70)
    for tc, name, st, detail in results:
        print(f"{tc:6} {st:4}  {name:38} {detail}")
    failed = [r for r in results if r[2] == "FAIL"]
    print(f"\n{len(results) - len(failed)}/{len(results)} audio E2E checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
