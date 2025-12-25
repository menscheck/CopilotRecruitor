# https://docs.cloud.google.com/vertex-ai/generative-ai/docs/samples/googlegenaisdk-textgen-transcript-with-gcs-audio?hl=zh_tw
# 使用 Google GenAI SDK 對 網路上的MP3 音訊檔進行轉錄

from google import genai
from google.genai.types import GenerateContentConfig, HttpOptions, Part
from dotenv import load_dotenv
import os
from llm_client import get_genai_client

load_dotenv()
LLM = os.environ.get("LLM", "gemini-2.5-flash")

def transcribe_local_mp3(local_file_path: str):
    # 直接從本地讀取 mp3 檔案（請將檔案放在專案目錄或提供完整路徑）

    client = get_genai_client()

    # Transcribe the interview, in the format of timecode, speaker, caption.
    # Use speaker A, speaker B, etc. to identify speakers.

    prompt = """
    請將本音訊檔案進行逐字稿轉錄後, 轉成一個完整的逐字稿,
    in the format of speaker, caption.
    用speaker A, speaker B, etc. 來識別說話者.
    """
    
    with open(local_file_path, "rb") as f:
        audio_bytes = f.read()

    audio_part = Part.from_bytes(data=audio_bytes, mime_type="audio/mpeg")

    response = client.models.generate_content(
        model=LLM,
        contents=[
            prompt,
            audio_part,
        ],
        config=GenerateContentConfig(),
    )
    print(response.text)
    return response.text


if __name__ == "__main__":
    load_dotenv()
    local_mp3 = "mp3/azure_recording_1765864121_1_1765864237.mp3"
    transcribe_local_mp3(local_mp3)