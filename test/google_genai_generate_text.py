from llm_client import get_genai_client
from google.genai.types import GenerateContentConfig
from dotenv import load_dotenv
import os

load_dotenv()
LLM = os.environ.get("LLM", "gemini-2.5-flash")

def merge_transcribe(full_text: str, original_text: str, mp3_text: str):

    client = get_genai_client()

    prompt = f"""
    以下是原本完整的對話記錄
    {full_text}

    以下是用語音轉文字服務轉錄的文字
    {original_text}
    另外有一段是這段對話錄音用LLM模型重新轉錄的文字
    {mp3_text}

    請將兩段文字進行合併，並且修正語句不通順的地方，結合原本完整的對話記錄, 產出一個更完整且通順的逐字稿內容。
    """
    

    response = client.models.generate_content(
        model=LLM,
        contents=[
            prompt
        ],
        config=GenerateContentConfig(),
    )
    print(response.text)


if __name__ == "__main__":
    load_dotenv()
    original_text = """
而是為一不是唯一的路徑，而是說你如何通免洗，然後你的快考成績去一個那個那個去做一個卡關，簡單來講就是說他們學校個個學校的入學它都會有一個入學水準。
那如果說怎麼樣的入學標準與策略會最適合你的？簡單來講，如果這個學生他是自然產比較強的，或數理化比較強的，那他就可以去申請數理科或者是自然科為減輕比分比較多的一個學校為參考的依據。
然後再來下一個是就是 BMR，對 BMR 的具體建議就是要坐分成弱點。簡單來講就是說，既然我以面試為主，那是會跑的成績是最重要情況之下，我就會有所謂的 Get much 跟 safe 的，就是我的幻想的跟我的那個 match 的跟 save 的。那基本上這個部分呢，其實現在學生
    """

    mp3_text = """
而是唯一不是唯一的路徑,而是說你如何透過免試入學,然後你的會考成績去做一個那個那個去做一個卡位,簡單來講就是說他們學校各個學校的入學它都會有一個入學標準。
那如果說怎麼樣的入學標準與策略會最適合你的?簡單來講,如果這個學生他是自然自然科比較強的,或數理科比較強的,那他就可以去申請數理科或者是自然科為加重比 分比較多的一個學校為參考的依據。
然後再來下一個是就是BSR,對BSR的具體建議就是要坐分成落點。簡單來講就是說,既然我以年式為主,那是會考的成績是最重要情況之下,我就會有所謂的Ge match跟save,就是我的夢想的跟我的那個match的跟save的。那基本上這個部分呢,其實現在學生
    """

    merge_transcribe(original_text, mp3_text)