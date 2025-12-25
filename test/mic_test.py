import speech_recognition as sr, time
print("可用麥克風列表：")
for i, name in enumerate(sr.Microphone.list_microphone_names()):
    print(f"[{i}] {name}")
r = sr.Recognizer()
with sr.Microphone() as mic:
    print("開始錄 3 秒，請說話...")
    r.adjust_for_ambient_noise(mic, duration=1)
    audio = r.record(mic, duration=3)
    print("錄音完成，音訊長度(幀):", len(audio.get_raw_data()))
    try:
        print("用 Google 免費 API 嘗試辨識（需要網路）:")
        print(r.recognize_google(audio, language="zh-TW"))
    except Exception as e:
        print("辨識/測試完成，但可能無網路或其他問題:", e)