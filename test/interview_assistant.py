import speech_recognition as sr
import time

def interview_assistant(language_code='zh-TW'):
    """
    面試助手的主程式。
    使用麥克風收音，並將語音轉換為文字。

    Args:
        language_code (str): 辨識的語言代碼。
                             'zh-TW' (台灣繁體中文), 'zh-CN' (中國簡體中文), 'en-US' (美式英文)
    """
    
    # 1. 初始化辨識器
    r = sr.Recognizer()
    
    # 2. 選擇麥克風 (預設使用系統預設麥克風)
    # 如果您有多個麥克風，可以透過 sr.Microphone.list_microphone_names() 
    # 找到名稱，然後用 sr.Microphone(device_index=...) 來指定索引
    mic = sr.Microphone()
    
    print("--- 🎙️ 面試語音辨識助手啟動 ---")
    print(f"當前辨識語言: {language_code}")
    print("請說話以開始辨識。說 '結束面試' 即可退出程式。")
    print("-" * 35)

    with mic as source:
        try:
            # 調整環境噪音 (重要步驟，確保辨識器能適應背景噪音)
            print("正在校準環境噪音...請保持安靜。")
            r.adjust_for_ambient_noise(source, duration=1.0)
            print("校準完畢。")
            
        except Exception as e:
            # 處理 PyAudio 相關錯誤
            print(f"錯誤：無法存取麥克風或調整噪音：{e}")
            print("請確認您已正確安裝 PyAudio。程式將退出。")
            return

        # 主循環：持續聆聽面試者的回答
        while True:
            print("\n聆聽中... (請開始回答)")
            
            try:
                # 聆聽語音。timeout=5, phrase_time_limit=15 
                # 表示最多等待 5 秒開始說話，單次回答最長 15 秒。
                audio = r.listen(source, timeout=5, phrase_time_limit=15)

            except sr.WaitTimeoutError:
                print("等待超時，未偵測到語音。")
                time.sleep(1)
                continue # 繼續下一個聆聽循環
            
            except Exception as e:
                 print(f"錄音時發生未知錯誤: {e}")
                 continue

            try:
                # 進行 Google 語音辨識
                # 這是準確度最高的免費/預設選項 (需要網路連線)
                start_time = time.time()
                print("辨識中...")
                text = r.recognize_google(audio, language=language_code)
                end_time = time.time()
                
                print(f"👤 面試者說: **{text}**")
                print(f"處理時間: {end_time - start_time:.2f} 秒")
                
                # --- 面試助手的邏輯處理區 ---
                # 在這裡可以加入您的核心功能，例如：
                # 1. 寫入檔案 (紀錄回答)
                # 2. 關鍵詞分析 (檢查回答是否包含特定技術詞彙)
                # 3. 呼叫 LLM 進行即時評分

                # 退出機制
                if "結束面試" in text or "停止" in text:
                    print("-" * 35)
                    print("✅ 偵測到結束指令，面試助手關閉。")
                    break

            except sr.UnknownValueError:
                # 辨識器聽到了聲音，但無法理解為任何詞彙
                print("❗ 辨識器聽到了聲音，但無法辨識語音內容。請再說一次。")

            except sr.RequestError as e:
                # 辨識器無法連接到 Google 服務 (例如：無網路連線或 API 請求失敗)
                print(f"❌ 無法從 Google Speech Recognition 服務取得結果; 請檢查網路連線或服務是否可用。錯誤詳細: {e}")
                
            except Exception as e:
                # 其他所有未預期的錯誤
                print(f"未知錯誤發生: {e}")


if __name__ == "__main__":
    # 您可以修改語言代碼以適應面試者主要使用的語言
    interview_assistant(language_code='zh-TW')