import os
import io
import time
import speech_recognition as sr
try:
    from pydub import AudioSegment
except Exception:
    AudioSegment = None
from RecognitionServiceEnum import RecognitionServiceEnum
from LanguageCodeEnum import LanguageCodeEnum


# --- 2. 定義語音辨識封裝類別 ---

class SpeechRecognizerWrapper:
    """
    將多個語音辨識後端封裝起來的類別。
    使用者只需指定服務和API金鑰，即可透過單一方法辨識。
    """
    def __init__(self, service: RecognitionServiceEnum, language_code, api_key: str = None, azure_region: str = None):
        """
        初始化辨識器。
        
        Args:
            service (RecognitionService): 要使用的語音辨識服務。
            language_code (str): 辨識的語言代碼 (如 'zh-TW', 'en-US')。
            api_key (str, optional): 服務所需的 API 金鑰。
            azure_region (str, optional): 若使用 Azure，需要指定 region。
        """
        self.r = sr.Recognizer()
        self.service = service
        # Accept either a LanguageCodeEnum or a plain string (backwards-compatible)
        if hasattr(language_code, 'value'):
            self.language_code = language_code.value
        else:
            # assume it's already a string like 'zh-TW' or 'en-US'
            self.language_code = str(language_code)
        self.api_key = api_key
        self.azure_region = azure_region
        
        # 針對 Google Cloud 或其他需要預先設定金鑰的服務
        # 特別處理 Google Cloud：
        # - 若傳入的 api_key 是指向憑證 JSON 的檔案路徑，則設置環境變數 `GOOGLE_APPLICATION_CREDENTIALS`。
        # - 否則保留原本將 api_key 指定給 recognizer 的行為（若有支援）。
        if self.service == RecognitionServiceEnum.GOOGLE_CLOUD and api_key:
            try:
                if os.path.isfile(str(api_key)):
                    os.environ.setdefault('GOOGLE_APPLICATION_CREDENTIALS', str(api_key))
                else:
                    self.r.key = api_key
            except Exception:
                # 如果檔案檢查發生問題，仍嘗試將其當作一般金鑰使用
                self.r.key = api_key

        print(f"✅ 辨識器初始化成功，服務設定為: {self.service.name}")

    def recognize(self, audio: sr.AudioData) -> str:
        """
        根據初始化的服務，執行語音轉文字辨識。
        
        Args:
            audio (sr.AudioData): 來自麥克風或檔案的音訊數據。
            
        Returns:
            str: 辨識出的文字結果。
        """
        
        # 根據選定的服務調用對應的辨識方法
        try:
            if self.service == RecognitionServiceEnum.GOOGLE_WEB:
                # Google Web Speech API (最常用，無需金鑰)
                return self.r.recognize_google(audio, language=self.language_code)
            
            elif self.service == RecognitionServiceEnum.GOOGLE_CLOUD:
                # Google Cloud Speech API (需金鑰，已在 __init__ 中設置)
                return self.r.recognize_google_cloud(audio, language=self.language_code)
            
            elif self.service == RecognitionServiceEnum.AZURE:
                # Microsoft Azure (需金鑰和 region)
                if not self.api_key or not self.azure_region:
                    raise ValueError("AZURE 服務需要 'api_key' 和 'azure_region' 參數。")
                return self.r.recognize_azure(audio, key=self.api_key, language=self.language_code, location=self.azure_region)
            else:
                return "未知的辨識服務。"

        except sr.UnknownValueError:
            return "❗ [UnknownValue] 無法辨識語音內容。"
        except sr.RequestError as e:
            return f"❌ [RequestError] 無法從服務取得結果。錯誤: {e}"
        except ValueError as e:
             return f"❌ [ConfigError] 配置錯誤。錯誤: {e}"
        except Exception as e:
             return f"❌ [GeneralError] 發生一般錯誤。錯誤: {e}"

    def save_audio_as_mp3(self, audio: sr.AudioData, out_path: str = None, bitrate: str = '192k') -> str:
        """
        將 `sr.AudioData` 存為 MP3 檔案。

        先嘗試使用 pydub（需 ffmpeg 可用），若不可用則備援寫出 WAV 檔案並回傳其路徑。

        Args:
            audio: speech_recognition.AudioData 物件。
            out_path: 指定輸出檔案路徑；若為 None，會以 time() 產生預設檔名於目前工作目錄。
            bitrate: 若使用 pydub 輸出 mp3，可指定位元率，如 '192k'.

        Returns:
            實際寫出的檔案路徑（mp3 或 wav）。
        """
        if out_path is None:
            ts = int(time.time())
            out_path = os.path.abspath(f"recording_{ts}.mp3")

        # 取得 wav bytes
        wav_bytes = audio.get_wav_data()

        # 如果有 pydub 可用，使用它來轉檔（需要系統上有 ffmpeg）
        if AudioSegment is not None:
            try:
                wav_io = io.BytesIO(wav_bytes)
                seg = AudioSegment.from_file(wav_io, format="wav")
                seg.export(out_path, format="mp3", bitrate=bitrate)
                return out_path
            except Exception:
                # 若轉檔失敗，回檔 fallback 為寫出 wav
                pass

        # fallback: 寫出 wav 檔案（改副檔名為 .wav）
        wav_path = os.path.splitext(out_path)[0] + '.wav'
        try:
            with open(wav_path, 'wb') as f:
                f.write(wav_bytes)
            return wav_path
        except Exception as e:
            raise RuntimeError(f"無法將音訊寫出為檔案: {e}")
