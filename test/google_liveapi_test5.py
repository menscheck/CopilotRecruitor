# 可以轉錄多句話, 但會漏字
import asyncio
import re
import time
from google import genai
import pyaudio
from dotenv import load_dotenv

load_dotenv()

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
    overall_stop = False
    # 迴圈：重複建立 Live session 並轉錄，直到偵測到停字
    while not overall_stop:
        try:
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
                last_seen_text = ""
                last_update = 0.0
                last_printed_text = ""
                STALE_FINAL_SECONDS = 0.6
                audio_queue = asyncio.Queue(maxsize=8)

                async def send_mic():
                    """從麥克風讀取資料並放入佇列，當 stop_event 被設定時結束。"""
                    try:
                        while not stop_event.is_set():
                            # 在 thread 中讀取阻塞式的 pyaudio.read
                            try:
                                data = await asyncio.to_thread(stream.read, CHUNK, False)
                            except (OSError, IOError) as e:
                                # 臨時 I/O 錯誤：等待短暫重試，保持錄音任務不中斷
                                await asyncio.sleep(0.02)
                                continue
                            # 非阻塞地把原始 bytes 放入佇列，若佇列滿則丟棄以維持即時性
                            try:
                                await asyncio.wait_for(audio_queue.put(data), timeout=0.12)
                            except asyncio.TimeoutError:
                                # 佇列滿：丟棄該區塊，保持即時性
                                continue
                    except asyncio.CancelledError:
                        return
                    except Exception as e:
                        print(f"[send_mic 錯誤]: {e}")

                sender = asyncio.create_task(send_mic())

                async def sender_task():
                    """從 audio_queue 消費並送出到 session 的網路傳送任務。"""
                    mime = f'audio/pcm;rate={RATE}'
                    try:
                        while not stop_event.is_set():
                            data = await audio_queue.get()
                            try:
                                await session.send_realtime_input(audio={"data": data, "mime_type": mime})
                            except Exception as e:
                                print(f"[sender_task 傳送警告]: {e}")
                                await asyncio.sleep(0.05)
                                continue
                    except asyncio.CancelledError:
                        return

                sender_network = asyncio.create_task(sender_task())

                async def monitor_final():
                    """若一段時間內未更新 interim，視為最終結果並列印"""
                    nonlocal last_printed_text, last_seen_text, last_update, overall_stop, stop_event
                    try:
                        while not stop_event.is_set():
                            now = time.monotonic()
                            if last_seen_text and (now - last_update) > STALE_FINAL_SECONDS and last_seen_text != last_printed_text:
                                # treat as final
                                print('Transcript (finalized by silence):', last_seen_text)
                                # 檢查停止關鍵字
                                if isinstance(last_seen_text, str) and re.search(r"停", last_seen_text):
                                    print("偵測到包含 '停' 的轉錄，程式將結束。")
                                    overall_stop = True
                                    stop_event.set()
                                    return True
                                last_printed_text = last_seen_text
                            await asyncio.sleep(0.15)
                    except asyncio.CancelledError:
                        return False

                monitor_task = asyncio.create_task(monitor_final())

                try:
                    async for msg in session.receive():
                        # 有些回應物件可能為 None 或不包含欄位，需防護
                        sc = getattr(msg, 'server_content', None)
                        if sc and getattr(sc, 'input_transcription', None):
                            transcript = sc.input_transcription
                            text = getattr(transcript, 'text', '')
                            is_final = bool(getattr(transcript, 'is_final', False) or getattr(transcript, 'final', False))
                            # 更新最後看到的 interim
                            if text:
                                last_seen_text = text
                                last_update = time.monotonic()
                            # 列印 debug interim（可選），並在 is_final True 時立即作為最終
                            print(f'轉錄結果: {text} (Final: {is_final})')
                            if is_final:
                                print('Transcript:', text)
                                last_printed_text = text
                                if isinstance(text, str) and re.search(r"停", text):
                                    print("偵測到包含 '停' 的轉錄，程式將結束。")
                                    overall_stop = True
                                    stop_event.set()
                                    break
                finally:
                    # 清理 session 內的發送任務與麥克風串流
                    stop_event.set()
                    try:
                        sender.cancel()
                        await asyncio.wait_for(sender, timeout=1.0)
                    except Exception:
                        pass
                    try:
                        monitor_task.cancel()
                        await asyncio.wait_for(monitor_task, timeout=1.0)
                    except Exception:
                        pass
                    try:
                        sender_network.cancel()
                        await asyncio.wait_for(sender_network, timeout=1.0)
                    except Exception:
                        pass
                    await asyncio.to_thread(stream.stop_stream)
                    await asyncio.to_thread(stream.close)
                    await asyncio.to_thread(p.terminate)
        except Exception as e:
            print(f"[主程序錯誤，將在 0.5s 後重試]：{e}")
            await asyncio.sleep(0.5)

if __name__ == "__main__":
    asyncio.run(main())