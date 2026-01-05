# https://docs.cloud.google.com/vertex-ai/generative-ai/docs/samples/googlegenaisdk-textgen-transcript-with-gcs-audio?hl=zh_tw
# 使用 Google GenAI SDK 對 網路上的MP3 音訊檔進行轉錄
import json
from dotenv import load_dotenv
import logging
import os
from models.llm.LLMVendor import invoke_structured_output, invoke_llm_json_fallback
from schemas import MergeSummary

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

load_dotenv()
LLM = os.environ.get("LLM", "gemini-2.5-flash")


def merge_text_and_summary(transcrib_text: str, mp3_text: str, use_azure: bool = True):
    
    prompt_template = """
    以下是同一個音訊轉成的兩段逐字稿
    第一段:
    {transcrib_text}
    第二段:
    {genai_text}
    請將兩段逐字稿進行整合, 去除重複部分, 並修正語法錯誤, 產出一個完整且通順的文字稿, 以及這段逐字稿的重點摘要
    產出的格式
    {{
        "ai_text" : 合併後的文字稿,
        "ai_summary" : 300字以內的重點摘要, 最好用條列式呈現, 每一點要換行
    }}
    """
    prompt = prompt_template.format(transcrib_text=transcrib_text, genai_text=mp3_text)
    # try structured output
    try:
        res: MergeSummary = invoke_structured_output(prompt, MergeSummary)
        logger.info("Structured merge result obtained")
        return res.model_dump()
    except Exception:
        logger.exception("Structured merge failed, falling back to permissive JSON parse")
        try:
            raw = invoke_llm_json_fallback(prompt)
            # raw could be dict or string
            if isinstance(raw, dict):
                return raw
            if isinstance(raw, str):
                try:
                    return json.loads(raw)
                except Exception:
                    return None
        except Exception:
            logger.exception("Fallback merge call also failed")
            return None


if __name__ == "__main__":
    load_dotenv()
    text_a = """
你可以想像就是刺來，都是原本是400是賴我欸。
那個那個差距可是沒有，立即你知道你你真的得到救贖的感覺，但是是非常強烈，所以你剛剛講說，其實你從後臺看到那個那個系統是被嫌他們嗎？那以  前這種事情反正就都難有。嗯，那你在做，現在變得即興在做那省下來的時間呢？我我覺得省下來的時間，我就會拿去做我自己。
 本人自己覺得更有價值的事情，例如我不用再回這些line了，我其實做了更多叫做。
    """

    text_b = """
這是一段音訊逐字稿：
00:00:26 你可以想像就是
00:01:43 刺來都是原本是刺還是
00:00:26 你可以想像就是
00:01:43 刺來都是原本是刺還是
00:02:81 那個那個那個差距就是你就會立起,你知道你真的有種就奇的感覺,那是是是非常強的。
00:11:15 所以你剛剛講說其實你從後台談到那個那個系統是嗎?
00:11:15 所以你剛剛講說其實你從後台談到那個那個系統是嗎?
00:14:42 有選方圓嗎?
00:15:37 那以前這種事情本來就都兩顆。
00:17:80 一在做,現在變成機器在做。
00:20:80 那剩下的時間呢?
00:22:50 我我覺得剩下的時間我就會拿去做我自己本人自己覺得更有價值的事情,例如我不用再回這些爛。
00:30:3 我做了更多要做的。
00:15:37 那以前這種事情本來就都兩顆。
00:17:80 一在做,現在變成機器在做。
00:15:37 那以前這種事情本來就都兩顆。
00:17:80 一在做,現在變成機器在做。
00:20:80 那剩下的時間呢?
00:22:50 我我覺得剩下的時間我就會拿去做我自己本人自己覺得更有價值的事情,例如我不用再回這些爛。
00:15:37 那以前這種事情本來就都兩顆。
00:17:80 一在做,現在變成機器在做。
00:20:80 那剩下的時間呢?
00:15:37 那以前這種事情本來就都兩顆。
00:15:37 那以前這種事情本來就都兩顆。
00:15:37 那以前這種事情本來就都兩顆。
00:17:80 一在做,現在變成機器在做。
00:20:80 那剩下的時間呢?
00:22:50 我我覺得剩下的時間我就會拿去做我自己本人自己覺得更有價值的事情,例如我不用再回這些爛。
00:30:3 我做了更多要做的。
    """


    try:
        result = merge_text_and_summary(text_a, text_b)

        logger.info("Merge and summary result: %s", result)
        
        # `merge_text_and_summary` already returns a parsed dict when successful.
        if isinstance(result, dict):
            summary_json = result
        elif isinstance(result, str):
            summary_json = json.loads(result)
        else:
            raise ValueError('Unexpected result type from merge_text_and_summary')

        print(f'{summary_json}')

        ai_text = summary_json.get('ai_text') if isinstance(summary_json, dict) else None
        ai_summary = summary_json.get('ai_summary') if isinstance(summary_json, dict) else None

        print("Generated merge text:")
        print(ai_text)
        print("\nGenerated summary:")
        print(ai_summary)
    except json.JSONDecodeError as e:
        print(f"JSON 解析失敗: {e}")
    except Exception as e:
        print(f"處理結果時發生例外: {e}")