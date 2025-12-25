import time
import speech_recognition as sr
from RecognitionServiceEnum import RecognitionServiceEnum
from SpeechRecognizerWrapper import SpeechRecognizerWrapper


# --- 3. 範例使用程式碼 (模擬面試助手) ---

def run_mock_interview(recognizer: SpeechRecognizerWrapper):
    """
    模擬面試流程，使用麥克風收音。
    """
    mic = sr.Microphone()
    
    print("\n--- 🎤 模擬面試啟動 ---")
    print(f"使用服務: {recognizer.service.name}")
    
    with mic as source:
        try:
            print("正在校準環境噪音...請保持安靜。")
            recognizer.r.adjust_for_ambient_noise(source, duration=1.0)
            print("校準完畢。")
        except Exception as e:
            print(f"麥克風錯誤: {e}")
            return

        for i in range(1, 4): # 模擬三輪問答
            print(f"\n--- 第 {i} 輪問答 ---")
            print("聆聽中... (請回答問題，說 '結束' 跳過)")
            
            try:
                audio = recognizer.r.listen(source, timeout=5, phrase_time_limit=10)
            except sr.WaitTimeoutError:
                print("等待超時，未偵測到語音。")
                continue
            # 儲存錄音為 mp3（或 fallback wav）檔案，便於後續檢視
            try:
                outfile = recognizer.save_audio_as_mp3(audio)
                print(f"錄音已儲存：{outfile}")
            except Exception as e:
                print(f"儲存錄音時發生錯誤: {e}")

            start_time = time.time()
            text = recognizer.recognize(audio) # 使用封裝後的單一方法
            end_time = time.time()
            
            print(f"👤 面試者說: {text}")
            print(f"處理耗時: {end_time - start_time:.2f} 秒")
            
            if "結束" in text or "停止" in text:
                break

    print("--- 模擬面試結束 ---")

# --- 4. 運行主程式 (示範不同服務的調用) ---

if __name__ == "__main__":
    
    # 範例 1: 使用 Google Web Speech API (無需金鑰，適用於原型)
    print("===== 測試範例 1: GOOGLE_WEB (免費) =====")
    
    # 設置語言為台灣繁體中文
    # google_web_recognizer = SpeechRecognizerWrapper(
    #     service=RecognitionServiceEnum.GOOGLE_WEB,
    #     language_code='zh-TW'
    # )
    # run_mock_interview(google_web_recognizer)
    
    # -----------------------------------------------------------

    # 範例 3: 使用 Google Cloud (付費/專業)
    # 注意：若要運行此範例，您必須填寫有效的 API_KEY
    GOOGLE_CLOUD_KEY = "AIzaSyDdIMRcnRTGxLYYLSE0wO1OctpUkT_3uqg" 
    print("\n===== 測試範例 3: GOOGLE_CLOUD (專業) =====")
    google_cloud_recognizer = SpeechRecognizerWrapper(
        service=RecognitionServiceEnum.GOOGLE_CLOUD,
        language_code='zh-TW',
        api_key=GOOGLE_CLOUD_KEY
    )
    run_mock_interview(google_cloud_recognizer)