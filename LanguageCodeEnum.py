from enum import Enum

class LanguageCodeEnum(Enum):
    """
    列出常用的語音辨識語言代碼，值為實際的字串代碼。
    """
    # 中文語系
    ZH_TW = 'zh-TW'  # 台灣繁體中文
    ZH_CN = 'zh-CN'  # 中國大陸簡體中文
    ZH_HK = 'zh-HK'  # 香港廣東話

    # 英文語系
    EN_US = 'en-US'  # 美式英文
    EN_GB = 'en-GB'  # 英式英文

    # 其他常用語系
    JA_JP = 'ja-JP'  # 日文
    KO_KR = 'ko-KR'  # 韓文