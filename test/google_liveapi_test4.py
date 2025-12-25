# 可以轉錄一句話
import asyncio
from google import genai
import pyaudio
from dotenv import load_dotenv
import re

load_dotenv()


import asyncio
from pathlib import Path
from google import genai
from google.genai import types

client = genai.Client()
model = "gemini-2.5-flash-native-audio-preview-12-2025"

config = {
    "response_modalities": ["AUDIO"],
    "input_audio_transcription": {},
}

CHUNK = 1024
FORMAT = pyaudio.paInt16
CHANNELS = 1
RATE = 16000


async def main():
    async with client.aio.live.connect(model=model, config=config) as session:
        p = pyaudio.PyAudio()

        # 開啟麥克風串流（在 thread 中）
        stream = await asyncio.to_thread(
            p.open,
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK,
        )

        stop_event = asyncio.Event()

        async def send_mic():
            """從麥克風讀取資料並送到 Live session。當 stop_event 被設定時結束。"""
            try:
                while not stop_event.is_set():
                    # 在 thread 中讀取阻塞式的 pyaudio.read
                    data = await asyncio.to_thread(stream.read, CHUNK, False)
                    # 送出為 Blob（或視 SDK 可接受形式調整）
                    try:
                        await session.send_realtime_input(
                            audio=types.Blob(data=data, mime_type=f'audio/pcm;rate={RATE}')
                        )
                    except Exception as e:
                        print(f"[send_mic 傳送警告]: {e}")
                        await asyncio.sleep(0.05)
                        continue
            except asyncio.CancelledError:
                return
            except Exception as e:
                print(f"[send_mic 錯誤]: {e}")

        sender = asyncio.create_task(send_mic())

        try:
            async for msg in session.receive():
                # 有些回應物件可能為 None 或不包含欄位，需防護
                sc = getattr(msg, 'server_content', None)
                if sc and getattr(sc, 'input_transcription', None):
                    text = sc.input_transcription.text
                    print('Transcript:', text)
                    # 若使用者說出結束關鍵字，觸發 stop_event 並結束會話
                    if isinstance(text, str) and re.search(r"^\s*(結束|停止|退出)\s*$", text, re.I):
                        print("偵測到結束指令，準備停止...")
                        stop_event.set()
                        break
        finally:
            sender.cancel()
            await asyncio.to_thread(stream.stop_stream)
            await asyncio.to_thread(stream.close)
            await asyncio.to_thread(p.terminate)

if __name__ == "__main__":
    asyncio.run(main())