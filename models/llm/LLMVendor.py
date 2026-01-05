import os
import re
import json
import logging
from enum import Enum
from typing import Dict, Any, Optional, Type, TypeVar, Union

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# LangChain 相關
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, AzureChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import ChatPromptTemplate

# 初始化日誌
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

load_dotenv()

class LLMVendor(Enum):
    OPENAI = "openai"
    GOOGLE = "google"
    AZURE = "azure"

class LLMConfig(BaseModel):
    """集中管理 LLM 配置"""
    vendor: LLMVendor = Field(default_factory=lambda: LLMVendor(os.getenv("LLM_PROVIDER", "openai").lower()))
    temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.0"))
    model_name: Optional[str] = os.getenv("LLM_MODEL_NAME") # 統一變數名
    max_tokens: Optional[int] = 2000

class LLMFactory:
    """
    優化後的工廠類別
    """
    @staticmethod
    def create_llm(config: Optional[LLMConfig] = None) -> BaseChatModel:
        cfg = config or LLMConfig()
        
        if cfg.vendor == LLMVendor.OPENAI:
            logger.info(f"🚀 初始化 OpenAI: {cfg.model_name or 'gpt-4o'}")
            return ChatOpenAI(
                model=cfg.model_name or "gpt-4o",
                temperature=cfg.temperature
            )

        elif cfg.vendor == LLMVendor.GOOGLE:
            model = cfg.model_name or "gemini-2.5-flash"
            logger.info(f"🚀 初始化 Google: {model}")
            return ChatGoogleGenerativeAI(
                model=model,
                temperature=cfg.temperature,
                # 這裡保留原有的安全性或進階設定
            )

        elif cfg.vendor == LLMVendor.AZURE:
            deployment = cfg.model_name or os.getenv("AZURE_OPENAI_DEPLOYMENT")
            logger.info(f"🚀 初始化 Azure OpenAI: {deployment}")
            return AzureChatOpenAI(
                azure_deployment=deployment,
                openai_api_version=os.getenv("AZURE_API_VERSION", "2024-02-01"),
                temperature=cfg.temperature,
            )
        
        raise ValueError(f"Unsupported vendor: {cfg.vendor}")

# --- Singleton 管理 ---

class LLMContext:
    _instance: Optional[BaseChatModel] = None

    @classmethod
    def get_instance(cls, force_refresh: bool = False) -> BaseChatModel:
        if cls._instance is None or force_refresh:
            cls._instance = LLMFactory.create_llm()
        return cls._instance

# --- 工具函數 ---

T = TypeVar("T", bound=BaseModel)

def invoke_structured_output(
    prompt: str, 
    schema: Type[T], 
    llm: Optional[BaseChatModel] = None
) -> T:
    """
    使用 LangChain 官方推薦方式獲取結構化 JSON。
    這比手寫 Regex 抓取 {} 安全得多。
    """
    client = llm or LLMContext.get_instance()
    
    # 建立結構化鏈
    # 支援 OpenAI/Azure/Gemini 的原生 Tool Call 或 JSON Mode
    structured_llm = client.with_structured_output(schema)
    
    try:
        return structured_llm.invoke(prompt)
    except Exception as e:
        logger.error(f"結構化輸出失敗: {e}")
        raise

def invoke_llm_json_fallback(prompt: str, llm: Optional[BaseChatModel] = None) -> Dict[str, Any]:
    """
    傳統 JSON 解析（當不想定義 Pydantic Schema 時使用）
    """
    client = llm or LLMContext.get_instance()
    parser = JsonOutputParser()
    
    # 組合 Prompt 與 Parser 的指令
    chat_prompt = ChatPromptTemplate.from_template(
        "{query}\n\n{format_instructions}"
    )
    
    chain = chat_prompt | client | parser
    
    try:
        return chain.invoke({
            "query": prompt,
            "format_instructions": parser.get_format_instructions()
        })
    except Exception as e:
        logger.error(f"JSON 解析失敗: {e}")
        return {"error": "Failed to parse JSON", "raw_prompt": prompt}

# --- 測試範例 ---

class FrameworkInfo(BaseModel):
    """定義期望的 JSON 格式"""
    framework: str = Field(description="Web 框架名稱")
    language: str = Field(description="程式語言")

if __name__ == "__main__":
    # 範例 1: 使用 Pydantic 強型別 (最推薦)
    try:
        res = invoke_structured_output(
            "推薦一個流行的 Web 框架", 
            FrameworkInfo
        )
        print(f"強型別結果: {res.framework} ({res.language})")
    except Exception:
        pass

    # 範例 2: 使用泛用 JSON 解析
    json_res = invoke_llm_json_fallback("""請提供一個關於 Python 的 JSON 資料
                                        格式如下
                                        {
                                            "framework": "框架名稱",
                                            "language": "程式語言"
                                        }""")
    print("泛用 JSON 結果：", json_res)
