# 呼叫 speech API 即時語音辨識 (Streaming Speech-to-Text)
# 支援即時顯示「中間結果」(interim results)

import queue
import re
import sys
from google.cloud import speech
import pyaudio
from dotenv import load_dotenv

load_dotenv()

# --- 設定參數 ---
# 取樣率 (Hz)，麥克風通常支援 16000 或 44100
RATE = 16000
# 每次讀取的音訊區塊大小
CHUNK = int(RATE / 10)  # 100ms

class MicrophoneStream:
    """開啟麥克風並產生音訊區塊的類別"""
    def __init__(self, rate, chunk):
        self._rate = rate
        self._chunk = chunk
        self._buff = queue.Queue()
        self.closed = True

    def __enter__(self):
        self._audio_interface = pyaudio.PyAudio()
        self._audio_stream = self._audio_interface.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self._rate,
            input=True,
            frames_per_buffer=self._chunk,
            stream_callback=self._fill_buffer,
        )
        self.closed = False
        return self

    def __exit__(self, type, value, traceback):
        self._audio_stream.stop_stream()
        self._audio_stream.close()
        self.closed = True
        self._buff.put(None)
        self._audio_interface.terminate()

    def _fill_buffer(self, in_data, frame_count, time_info, status_flags):
        """Callback 函數，將麥克風數據放入隊列"""
        self._buff.put(in_data)
        return None, pyaudio.paContinue

    def generator(self):
        """生成器，持續產生音訊數據給 Google API"""
        while not self.closed:
            chunk = self._buff.get()
            if chunk is None:
                return
            data = [chunk]

            while True:
                try:
                    chunk = self._buff.get(block=False)
                    if chunk is None:
                        return
                    data.append(chunk)
                except queue.Empty:
                    break

            yield b"".join(data)

def listen_print_loop(responses):
    """處理並列印伺服器回傳的結果"""
    num_chars_printed = 0
    for response in responses:
        if not response.results:
            continue

        result = response.results[0]
        if not result.alternatives:
            continue

        transcript = result.alternatives[0].transcript

        # 如果是「中間結果」(尚未講完一句話)，我們會用覆蓋的方式印出
        # 如果是「最終結果」(is_final=True)，則換行印出
        if not result.is_final:
            sys.stdout.write(transcript + "\r")
            sys.stdout.flush()
        else:
            conf = result.alternatives[0].confidence if result.alternatives and hasattr(result.alternatives[0], "confidence") else None
            print(f'transcript:{transcript} confidence: {conf})')
            
            # 如果偵測到特定關鍵字（例如：退出），可以結束程式
            if re.search(r"退出|結束", transcript, re.I):
                print("Exiting...")
                break

def main():
    # 1. 設定語言代碼 (台灣繁體中文: zh-TW)
    language_code = "zh-TW"

    # 2. 建立客戶端
    client = speech.SpeechClient()

    # 3. 設定辨識參數
    config = speech.RecognitionConfig(
        encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
        sample_rate_hertz=RATE,
        language_code=language_code,
    )

    # 4. 設定串流參數
    # interim_results=True 是關鍵，這允許 API 回傳「還沒講完」的暫時性文字
    streaming_config = speech.StreamingRecognitionConfig(
        config=config,
        interim_results=True 
    )

    print(f"即時語音辨識開始 (語言: {language_code})... 請對著麥克風說話 (說 '退出' 可結束)")

    # 5. 開啟麥克風並開始串流
    with MicrophoneStream(RATE, CHUNK) as stream:
        audio_generator = stream.generator()
        
        # 建立請求生成器
        requests = (
            speech.StreamingRecognizeRequest(audio_content=content)
            for content in audio_generator
        )

        # 發送請求並獲取回應
        responses = client.streaming_recognize(streaming_config, requests)

        # 處理回應
        listen_print_loop(responses)

if __name__ == "__main__":
    main()