# https://docs.cloud.google.com/vertex-ai/generative-ai/docs/samples/googlegenaisdk-textgen-transcript-with-gcs-audio?hl=zh_tw
# 使用 Google GenAI SDK 對 網路上的MP3 音訊檔進行轉錄

from google import genai
from google.genai.types import GenerateContentConfig, HttpOptions, Part
import requests
from dotenv import load_dotenv
import os
from llm_client import get_genai_client

load_dotenv()
LLM = os.environ.get("LLM", "gemini-2.5-flash")

client = get_genai_client()
prompt = """
Transcribe the interview, in the format of timecode, speaker, caption.
Use speaker A, speaker B, etc. to identify speakers.
"""
# 由於不同版本的 SDK 對 Part.from_uri() 參數命名與支援不同，
# 這裡改為先以 HTTPS 下載檔案，再用 Part.from_bytes() 送出，較為穩定。
audio_url = "https://storage.googleapis.com/cloud-samples-data/generative-ai/audio/pixel.mp3"
resp = requests.get(audio_url)
resp.raise_for_status()
audio_part = Part.from_bytes(data=resp.content, mime_type="audio/mpeg")

response = client.models.generate_content(
    model=LLM,
    contents=[
        prompt,
        audio_part,
    ],
    # 註：`audio_timestamp` 參數在目前的 Gemini API / SDK 版本中不被支援，
    # 因此移除該參數以避免出錯。
    # 若需要音訊時間戳支援，請更新到支援該功能的 SDK/API 並改回使用相應參數。
    config=GenerateContentConfig(),
)
print(response.text)