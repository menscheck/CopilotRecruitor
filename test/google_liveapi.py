# 有問題, 可以錄幾秒, 就會停住


import asyncio
import sys
import re
import os
import queue
import pyaudio
from dotenv import load_dotenv

# --- 導入 Google GenAI SDK ---
from google import genai
from google.genai.types import (
    GenerateContentConfig, Part, Blob
)
import google.genai.types as genai_types
from google.genai.errors import APIError

load_dotenv()

# --- 麥克風與音訊配置 ---
FORMAT = pyaudio.paInt16
CHANNELS = 1
SEND_SAMPLE_RATE = 16000  # Live API 推薦的輸入採樣率
CHUNK_SIZE = 1024
pya = pyaudio.PyAudio()

# --- Live API 模型與配置 ---
# 請使用支援 Live API（bidi）的模型；這裡預設改為 native-audio latest
MODEL = "gemini-2.5-flash-native-audio-latest"

CONFIG_TEXT_ONLY = {
    # 明確要求只回傳轉錄，不產生模型文字回應
    "response_modalities": [],
    "input_audio_transcription": {},  # 啟用音訊轉錄
}

# --- 全域變數 ---
client = genai.Client()

audio_queue_mic = asyncio.Queue(maxsize=5) # 麥克風數據佇列
audio_stream = None
# debug = False # 如果需要，可以定義 debug 變數來控制 pyaudio 的錯誤處理


async def listen_audio():
    """Listens for audio and puts it into the mic audio queue."""
    global audio_stream
    print("[設定] 正在開啟麥克風...")
    
    # 嘗試獲取預設輸入設備信息
    try:
        mic_info = await asyncio.to_thread(pya.get_default_input_device_info)
        input_device_index = mic_info["index"]
    except Exception as e:
        print(f"警告：無法獲取預設麥克風資訊，使用預設設定。錯誤: {e}")
        input_device_index = None

    try:
        audio_stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT,
            channels=CHANNELS,
            rate=SEND_SAMPLE_RATE,
            input=True,
            # 僅在成功獲取到 index 時才傳遞
            input_device_index=input_device_index,
            frames_per_buffer=CHUNK_SIZE,
        )
        print("[設定] 麥克風已啟動。")
    except Exception as e:
        print(f"🚨 錯誤：無法啟動麥克風。請檢查您的音訊設備。錯誤: {e}")
        # 如果失敗，可能需要退出
        sys.exit(1)
        
    # kwargs = {"exception_on_overflow": False} if debug else {} # 如果定義了 debug 變數
    kwargs = {"exception_on_overflow": False} 

    while True:
        try:
            # 使用 asyncio.to_thread 避免阻塞主執行緒
            data = await asyncio.to_thread(audio_stream.read, CHUNK_SIZE, **kwargs)
            # 把原始 bytes 放入佇列，稍後使用 Blob 包裝後送出
            await audio_queue_mic.put(data)
        except IOError as e:
            # 處理 PyAudio 讀取錯誤，例如串流溢出
            if "Input overflowed" in str(e):
                continue
            raise e
        except Exception as e:
            print(f"\n[麥克風錯誤]：{e}")
            break


async def send_realtime(session):
    """Sends audio from the mic audio queue to the GenAI session."""
    print("[連線] 開始傳輸音訊數據...")
    try:
        while True:
            # 從佇列中獲取原始音訊 bytes
            audio_bytes = await audio_queue_mic.get()
            # Live API 期望接收一個 Blob-like 物件，包含 mime_type
            audio_blob = genai_types.Blob(data=audio_bytes, mime_type=f'audio/pcm;rate={SEND_SAMPLE_RATE}')
            await session.send_realtime_input(audio=audio_blob)
    except Exception as e:
        print(f"\n[傳輸錯誤]：{e}")


async def receive_audio(session):
    """Receives responses from GenAI and prints STT (Speech-to-Text) and model text."""
    last_stt_text = ""
    print("[連線] 開始接收回應...")
    try:
        # session.receive() 回傳一個異步生成器，直接用 async for 迭代
        async for msg in session.receive():
            # 處理音訊轉錄（STT）結果（依官方回傳欄位）
            if msg.server_content and getattr(msg.server_content, 'input_transcription', None):
                transcript = msg.server_content.input_transcription
                if getattr(transcript, 'text', None):
                    # 只顯示轉錄文字，不輸出模型回應
                    sys.stdout.write(f"\r{transcript.text}\n")
                    sys.stdout.flush()
                    last_stt_text = transcript.text
                    if re.search(r"退出|結束|停止", last_stt_text, re.I):
                        return
    except APIError as e:
        print(f"\n[API 錯誤]：請檢查 API 金鑰。錯誤訊息: {e}")
        raise # 拋出錯誤讓 run 函式處理
    except Exception as e:
        print(f"\n[接收錯誤]：{e}")
        raise


async def run():
    """Main function to run the audio loop."""
    if not os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
        print("🚨 錯誤：未設定 GEMINI_API_KEY 或 GOOGLE_API_KEY 環境變數。")
        return

    try:
        print("--- 步驟 1: 初始化 Google GenAI Client ---")
        # Client 初始化會自動讀取環境變數
        print("Client 初始化成功。")


        # 建立以 Multimodal Live API 為目標的 GenerateContentConfig
        config = {
            "response_modalities": ["AUDIO"],
            "input_audio_transcription": {},
        }        

        # 3. 建立 Live Session 連線
        async with client.aio.live.connect(
            model=MODEL,
            config=config,
        ) as live_session:
            
            print("\n---------------------------------------------------")
            print(f"Connected to Gemini Live. Model: {MODEL}")
            print("請開始說話 (說 '結束' 可停止程式).")
            print("---------------------------------------------------")
            
            # 4. 啟動並等待所有異步任務完成
            async with asyncio.TaskGroup() as tg:
                tg.create_task(send_realtime(live_session))
                tg.create_task(listen_audio())
                # 只保留 STT/文本接收任務
                tg.create_task(receive_audio(live_session)) 
                
    except asyncio.CancelledError:
        pass # 正常關閉
    except Exception as e:
        print(f"\n[主程序錯誤]：{e}")
    finally:
        if audio_stream:
            print("\n[清理] 關閉音訊串流...")
            await asyncio.to_thread(audio_stream.close)
        print("[清理] 終止 PyAudio 介面...")
        await asyncio.to_thread(pya.terminate)
        print("連線已關閉。")


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n使用者中斷程式 (Ctrl+C)。")
    except Exception as e:
        print(f"\n[系統級錯誤]：{e}")