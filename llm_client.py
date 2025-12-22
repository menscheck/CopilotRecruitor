import threading
import atexit
from google import genai
from google.genai.types import HttpOptions
from openai import AzureOpenAI
from dotenv import load_dotenv
import logging
import os
import re
import json
logger = logging.getLogger(__name__)

load_dotenv()
GEMINI_LLM_MODEL = os.getenv("GEMINI_LLM_MODEL", "gemini-2.5-flash")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-5-mini")  # 你的部署名

# Global singleton + lock
_GLOBAL_CLIENT = None
_GLOBAL_LOCK = threading.Lock()

# Optional per-thread client (use if SDK not thread-safe)
_thread_local = threading.local()
_USE_THREAD_LOCAL = False  # set True to prefer one client per thread

def _make_client():
    return genai.Client(http_options=HttpOptions(api_version="v1"))

def get_genai_client():
    global _GLOBAL_CLIENT
    if _USE_THREAD_LOCAL:
        c = getattr(_thread_local, 'client', None)
        if c is None:
            _thread_local.client = _make_client()
        return _thread_local.client
    with _GLOBAL_LOCK:
        if _GLOBAL_CLIENT is None:
            _GLOBAL_CLIENT = _make_client()
        return _GLOBAL_CLIENT

def close_genai_client():
    global _GLOBAL_CLIENT
    # close thread-local client(s) if used
    if _USE_THREAD_LOCAL:
        c = getattr(_thread_local, 'client', None)
        if c:
            try:
                if hasattr(c, 'close'):
                    c.close()
            except Exception:
                logger.exception('Failed to close thread-local genai client')
            try:
                delattr(_thread_local, 'client')
            except Exception:
                pass
    with _GLOBAL_LOCK:
        if _GLOBAL_CLIENT is not None:
            try:
                if hasattr(_GLOBAL_CLIENT, 'close'):
                    _GLOBAL_CLIENT.close()
                elif hasattr(_GLOBAL_CLIENT, 'transport') and hasattr(_GLOBAL_CLIENT.transport, 'close'):
                    _GLOBAL_CLIENT.transport.close()
            except Exception:
                logger.exception('Failed to close global genai client')
            _GLOBAL_CLIENT = None


def get_azure_client():
    _azure_client = None
    if AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY:
        _azure_client = AzureOpenAI(
            azure_endpoint=AZURE_OPENAI_ENDPOINT,
            api_key=AZURE_OPENAI_API_KEY,
            api_version="2024-12-01-preview",
        )
    return _azure_client

def _extract_first_json_object(text: str) -> str:
    """
    從文字中抓出第一個 JSON 物件字串（{...}），容錯處理 code block 與前後雜訊。
    這是給「預期應該只有 JSON」的情境使用（call_llm_return_json）。
    """
    if not text:
        raise json.JSONDecodeError("Empty response", "", 0)

    # 去掉常見 codeblock 包裝
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    # 嘗試直接 parse
    try:
        json.loads(cleaned)
        return cleaned
    except Exception:
        pass

    # Regex 抓一段 {...}
    m = re.search(r"\{.*\}", cleaned, flags=re.S)
    if not m:
        raise json.JSONDecodeError("No JSON object found", cleaned, 0)

    return m.group(0)

def call_llm_return_json(prompt: str, use_openai_llm: bool = True) -> dict:
    """
    呼叫 LLM 並回傳 dict（JSON parse 後）
    - use_openai_llm=True：Azure OpenAI（盡量強制 json_object）
    - use_openai_llm=False：Gemini（application/json）
    """
    if use_openai_llm:
        _azure_client = get_azure_client()
        
        if _azure_client is None:
            raise RuntimeError("Azure OpenAI 尚未正確設定（請確認 .env 的 AZURE_OPENAI_* 設定）")

        # Azure OpenAI expects the messages to contain the word 'json' when
        # using response_format of type 'json_object'. Add a system message
        # that instructs JSON output and includes the token 'json'.
        messages = [
            {"role": "system", "content": "請以 json 格式回傳：只傳回 JSON 物件，不要額外文字。回傳內容必須包含字串 'json' 以滿足 response_format 要求。"},
            {"role": "user", "content": prompt},
        ]

        try:
            resp = _azure_client.chat.completions.create(
                model=AZURE_OPENAI_DEPLOYMENT,
                messages=messages,
                response_format={"type": "json_object"},
            )
            text = resp.choices[0].message.content or ""
        except Exception:
            # fallback: try again without strict response_format and try to parse
            try:
                resp = _azure_client.chat.completions.create(
                    model=AZURE_OPENAI_DEPLOYMENT,
                    messages=messages,
                    # no response_format to avoid strict validation
                )
                text = resp.choices[0].message.content or ""
            except Exception:
                raise
    else:
        # 使用 google.genai Client 並嘗試要求 JSON mime
        try:
            _genai_client = get_genai_client()
            if hasattr(_genai_client, 'generate_text'):
                r = _genai_client.generate_text(
                    model=GEMINI_LLM_MODEL, 
                    input=prompt, 
                    temperature=0.0, 
                    mime_type='application/json')
                
                if getattr(r, 'text', None):
                    text = r.text
                elif getattr(r, 'content', None):
                    text = r.content
                elif getattr(r, 'candidates', None):
                    cand = r.candidates[0]
                    text = getattr(cand, 'content', getattr(cand, 'text', '')) or ''
                else:
                    text = str(r)
            else:
                r = _genai_client.generate(model=GEMINI_LLM_MODEL, prompt=prompt)
                if getattr(r, 'text', None):
                    text = r.text
                elif getattr(r, 'content', None):
                    text = r.content
                else:
                    text = str(r)
        except Exception:
            raise

    json_str = _extract_first_json_object(text)
    return json.loads(json_str)

atexit.register(close_genai_client)