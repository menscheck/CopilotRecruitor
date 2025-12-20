# 使用azure STT 進行多說話者即時轉錄的範例程式
# 包含說話者分離 (Diarization) 功能

import azure.cognitiveservices.speech as speechsdk
import os
import speech_recognition as sr # 僅用於列出設備
import time
from datetime import datetime
import threading
import wave
from enum import Enum
import json
import uuid # 用於生成 Conversation ID

try:
    import pyaudio
except Exception:
    pyaudio = None
try:
    from pydub import AudioSegment
except Exception:
    AudioSegment = None


# --- 1. 定義語系列舉 (重用) ---
class LanguageCode(Enum):
    ZH_TW = 'zh-TW'
    ZH_CN = 'zh-CN'
    EN_US = 'en-US'
    # ...

# --- 2. Azure 對話轉錄服務類別 ---

class AzureConversationTranscriber:
    """
    專為 Azure Conversation Transcriber 設計的類別。
    用於即時多說話者語音轉文字 (內建 Diarization)。
    """
    def __init__(self, key: str, region: str, language: LanguageCode):
        """
        初始化 Azure 語音配置。
        """
        # 創建 Speech Config
        self.speech_config = speechsdk.SpeechConfig(subscription=key, region=region)
        self.speech_config.speech_recognition_language = language.value
        
        # Conversation Transcriber 通常需要一個 Conversation ID
        self.conversation_id = str(uuid.uuid4())
        
        # 設置輸出格式為 Detailed (詳細)，以便獲取 Diarization JSON
        self.speech_config.output_format = speechsdk.OutputFormat.Detailed
        # 要在中間結果中包含說話者標識，啟用 Diarize intermediate results
        try:
            self.speech_config.set_property(
                speechsdk.PropertyId.SpeechServiceResponse_DiarizeIntermediateResults,
                "true"
            )
        except Exception:
            # 若舊版 SDK 沒有該屬性，繼續但提醒
            print("⚠️ 無法設置 DiarizeIntermediateResults，請確認 azure-cognitiveservices-speech 版本。")
        
        print(f"✅ Azure Transcriber 初始化成功，區域: {region}，語言: {language.value}")

    def transcribe_from_mic_with_diarization(self, on_transcribed=None, stop_event: 'threading.Event' = None):
        """
        從麥克風進行即時對話轉錄，並輸出帶有說話者標籤的結果。
        """
        
        # 1. 配置音訊輸入 (使用已驗證可行的預設麥克風)
        # 嘗試使用新版工廠方法；若 SDK 版本不支援則回退到舊的建構子參數
        try:
            audio_config = speechsdk.AudioConfig.from_default_microphone_input()
        except AttributeError:
            audio_config = speechsdk.AudioConfig(use_default_microphone=True)
        print("使用 Azure SDK 內建的系統預設麥克風進行對話轉錄...")

        # 2. 建立 Transcriber 實例 (關鍵變更)
        # Transcriber 需要 Conversation ID 和 Audio Config
        transcriber = speechsdk.transcription.ConversationTranscriber(
            self.speech_config, 
            audio_config
        )
        
        # 3. 設置說話者數量（可選，通常 Transcriber 會自動偵測）
        # Transcriber 的設計通常無需手動設定 min/max count
        # 但我們可以將 Conversation ID 設置為屬性
        self.speech_config.set_property(
            speechsdk.PropertyId.Conversation_Conversation_Id,
            self.conversation_id
        )


        # 4. 設置事件處理函數（加入更多 debug 輸出）
        done = False
        def stop_cb(evt):
            """停止回調函數"""
            print(f"\n--- 會話停止: {evt} ---")
            nonlocal done
            done = True

        def transcribing_cb(evt: speechsdk.SpeechRecognitionEventArgs):
            # 嘗試從 properties 取得 speaker id，若無則從 raw JSON 抓取
            speaker_id = None
            raw = None
            try:
                # some SDK events provide raw JSON
                raw = getattr(evt.result, 'json', None)
            except Exception:
                raw = None
            try:
                # prefer ConversationSpeakerId then SpeakerId property
                try:
                    speaker_id = evt.result.properties.get(speechsdk.PropertyId.SpeechServiceResponse_ConversationSpeakerId)
                except Exception:
                    speaker_id = None
                if not speaker_id:
                    try:
                        speaker_id = evt.result.properties.get(speechsdk.PropertyId.SpeechServiceResponse_SpeakerId)
                    except Exception:
                        speaker_id = None
            except Exception:
                speaker_id = None

            if not speaker_id and raw:
                try:
                    jr = json.loads(raw)
                    speaker_id = jr.get('SpeakerId')
                except Exception:
                    pass

            #print(f"[TRANSCRIBING] Reason={evt.result.reason} Speaker={speaker_id or 'Unknown'} Text={evt.result.text}")
            #if raw:
            #    print("[TRANSCRIBING RAW JSON]:", raw)

        def transcribed_cb(evt: speechsdk.SpeechRecognitionEventArgs):
            """已轉錄的回調函數 (最終確定的結果) - 更詳細的日誌輸出"""
            print(f"[TRANSCRIBED EVENT] reason={evt.result.reason}")
            try:
                # 印出 JSON 與文字，便於診斷
                raw_json = evt.result.json
                # print("[TRANSCRIBED RAW JSON]:", raw_json)
            except Exception:
                raw_json = None

            if evt.result.reason == speechsdk.ResultReason.RecognizedSpeech:
                try:
                    # 擷取 display text：優先使用 root 的 DisplayText，其次使用 NBest[0].Display，最後使用 evt.result.text
                    display_text = evt.result.text
                    json_data = None
                    if raw_json:
                        try:
                            json_data = json.loads(raw_json)
                        except Exception:
                            json_data = None

                    if json_data:
                        display_text = json_data.get('DisplayText') or json_data.get('Display') or json_data.get('NBest', [{}])[0].get('Display') or display_text

                    # 擷取 speaker id：先從 properties，再從 raw JSON
                    speaker_id = None
                    try:
                        speaker_id = evt.result.properties.get(
                            speechsdk.PropertyId.SpeechServiceResponse_ConversationSpeakerId
                        )
                    except Exception:
                        pass
                    if not speaker_id:
                        try:
                            speaker_id = evt.result.properties.get(
                                speechsdk.PropertyId.SpeechServiceResponse_SpeakerId
                            )
                        except Exception:
                            pass
                    if not speaker_id and json_data:
                        speaker_id = json_data.get('SpeakerId')

                    print("=" * 60)
                    print(f"🗣️ [{speaker_id or 'Unknown'}] {display_text}")
                    print("=" * 60)

                    # 偵測停止指令
                    if "結束面試" in display_text or "停止" in display_text:
                        print("✅ 偵測到結束指令，即將停止。")
                        nonlocal done
                        done = True
                        # 若外部提供 stop_event，一併設定它以通知呼叫端
                        try:
                            if stop_event is not None:
                                stop_event.set()
                        except Exception:
                            pass

                    # 若使用者提供回呼，通知 UI 或 caller
                    if on_transcribed is not None:
                        try:
                            on_transcribed(display_text)
                        except Exception as e:
                            print(f"on_transcribed callback 發生錯誤: {e}")

                except (json.JSONDecodeError, IndexError, KeyError) as e:
                    print(f"解析 JSON 輸出時發生錯誤: {e}. 原始輸出: {raw_json}")

            elif evt.result.reason == speechsdk.ResultReason.NoMatch:
                print("❗ 未能識別語音（NoMatch）。")
                if raw_json:
                    print("[NoMatch RAW JSON]:", raw_json)
            else:
                # 若不是 RecognizedSpeech 或 NoMatch，印出 reason 與任何 raw JSON 以便分析
                print(f"[OTHER RESULT] reason={evt.result.reason} text={evt.result.text}")
                if raw_json:
                    print("[OTHER RAW JSON]:", raw_json)

        def canceled_cb(evt):
            # Canceled 事件有可能帶有錯誤細節
            print(f"[CANCELED] Event: {evt}")
            try:
                details = speechsdk.CancellationDetails.from_result(evt.result)
                print(f"Cancellation Reason: {details.reason}, ErrorDetails: {details.error_details}")
            except Exception:
                pass
            nonlocal done
            done = True


        # 5. 綁定事件（含中間轉錄與取消）
        transcriber.transcribing.connect(transcribing_cb)
        transcriber.transcribed.connect(transcribed_cb)
        transcriber.session_started.connect(lambda evt: print("--- 對話轉錄會話開始 ---"))
        transcriber.session_stopped.connect(stop_cb)
        transcriber.canceled.connect(canceled_cb)

        # 6. 開始轉錄
        print("\n--- 🎤 Azure Conversation Transcriber 聆聽中 (請開始說話) ---")

        # 若可用，啟動背景錄音執行緒，將麥克風聲音錄下並在結束後儲存為 mp3（若可用）或 wav
        recording_event = threading.Event()

        # 啟動錄音執行緒（若 PyAudio 可用）
        recorder_thread = None
        # flush_event: when set, will force the current frames_segment to be written immediately
        # flush_done_event: will be set by the recorder to acknowledge flush completion
        if pyaudio is not None:
            # use recording start time as base in format yyyy_mm_dd_HH_MM_SS
            try:
                start_ts_str = datetime.now().strftime('%Y_%m_%d_%H_%M_%S')
            except Exception:
                start_ts_str = str(int(time.time()))
            out_base = f"azure_recording_{start_ts_str}"

            # Use external BackgroundRecorder implementation for clarity
            try:
                from BackgroundRecorder import BackgroundRecorder
            except Exception:
                BackgroundRecorder = None

            if BackgroundRecorder is not None:
                # instantiate and start recorder
                recorder = BackgroundRecorder(out_base, recording_event)
                recorder.start()
                # keep a reference under previous variable name so later code remains compatible
                recorder_thread = recorder

                # expose recorder and a helper in globals to flush current segment and return path
                try:
                    globals()['_azure_recorder'] = recorder
                except Exception:
                    pass

                def flush_current_recording_segment(timeout: float = 5.0):
                    """Trigger a flush and return the recorded mp3/wav path (or None)."""
                    try:
                        # BackgroundRecorder.flush() returns the path (or None)
                        path = recorder.flush(timeout)
                    except Exception:
                        path = None
                    return path

                globals()['_azure_flush_current_segment'] = flush_current_recording_segment

        # 必須調用 start_transcription_async
        transcriber.start_transcribing_async()

        # 等待直到停止
        # 迴圈同時監測外部 stop_event（若有傳入）以便非同步停止
        while not done and not (stop_event and stop_event.is_set()):
            time.sleep(0.5)

        # 若外部已要求停止或內部事件觸發，嘗試停止 SDK 的轉錄
        try:
            transcriber.stop_transcribing_async()
        except Exception:
            pass
        print("--- Azure 轉錄已完全停止 ---")

        # 停止背景錄音並等待執行緒完成，若有錄音檔則打印其路徑
        try:
            recording_event.set()
            if recorder_thread is not None:
                # recorder_thread may be thread or BackgroundRecorder with join()
                try:
                    recorder_thread.join(timeout=10)
                except Exception:
                    pass
                # prefer recorder object's rec_path property
                rec_path = globals().get('_azure_rec_path', None)
                try:
                    if rec_path is None and hasattr(recorder_thread, 'rec_path'):
                        rec_path = recorder_thread.rec_path
                except Exception:
                    pass
                if rec_path:
                    print(f"錄音檔已準備: {rec_path}")
        except Exception:
            pass

# --- 3. 運行主程式 ---

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    from azure_stt import AzureConversationTranscriber, LanguageCode

    AZURE_SPEECH_KEY = os.environ.get('AZURE_SPEECH_KEY')
    AZURE_REGION = os.environ.get('AZURE_REGION')
    
    print(f'AZURE_SPEECH_KEY: {"set" if AZURE_SPEECH_KEY else "not set"}')
    print(f'AZURE_REGION: {"set" if AZURE_REGION else "not set"}')

    if AZURE_SPEECH_KEY == "YOUR_AZURE_KEY" or AZURE_REGION == "YOUR_AZURE_REGION":
        print("請先到 Azure 入口網站建立 Speech 資源，並填寫 AZURE_SPEECH_KEY 和 AZURE_REGION。")
    else:
        azure_transcriber = AzureConversationTranscriber(
            key=AZURE_SPEECH_KEY,
            region=AZURE_REGION,
            language=LanguageCode.ZH_TW
        )
        
        # 列出設備供參考
        print("\n可用的麥克風設備列表:")
        try:
            for i, name in enumerate(sr.Microphone.list_microphone_names()):
                print(f"[{i}]: {name}")
        except Exception:
            print("注意: 無法列出麥克風設備。")

        
        azure_transcriber.transcribe_from_mic_with_diarization()

        