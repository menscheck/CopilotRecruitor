from enum import Enum, auto
# --- 1. 定義服務列舉 (Enum) ---

class RecognitionServiceEnum(Enum):
    """
    列出所有可用的語音辨識服務。
    """
    GOOGLE_WEB = auto()  # Google Web Speech API (免費/預設)
    GOOGLE_CLOUD = auto() # Google Cloud Speech API (付費/專業)
    AZURE = auto()       # Microsoft Azure Cognitive Services (付費/專業)
    # 可以根據需要添加更多服務...