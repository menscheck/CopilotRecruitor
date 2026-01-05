from __future__ import annotations

from typing import List, Optional, Callable, Tuple
import re
from schemas import Utterance, FollowUpQuestion, FollowUpDiagnosis
import json
import os
from models.llm.LLMVendor import invoke_structured_output, invoke_llm_json_fallback
from schemas import DiagnosisResult, FollowupQuestionsResponse
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

load_dotenv()
LLM = os.environ.get("LLM", "gemini-2.5-flash")

LLMCallable = Callable[[str], str]



# =========================
# 0) Debug helper
# =========================
def _write_debug(name: str, content: str) -> None:
    """
    Write debug artifacts to data/llm_test/results.
    This is intentionally best-effort; failures won't break pipeline.
    """
    try:
        # Path("data/llm_test/results").mkdir(parents=True, exist_ok=True)
        # ts = int(time.time())
        # Path(f"data/llm_test/results/{name}_{ts}.txt").write_text(content, encoding="utf-8")
        logger.info("Debug [%s]: %s", name, content)  # log first 200 chars
    except Exception:
        pass


# =========================
# 1) 最新 QA 抽取（以 candidate 為錨點）
# =========================
def extract_latest_qa_pair(
    conversation: List[Utterance],
) -> Tuple[Optional[Utterance], Optional[Utterance]]:
    """
    - 先找最新的一個 candidate 回答
    - 再往前找最近的 interviewer 問題
    """
    latest_candidate: Optional[Utterance] = None
    latest_interviewer: Optional[Utterance] = None

    for utt in reversed(conversation):
        if utt.speaker == "candidate":
            latest_candidate = utt
            break

    if latest_candidate:
        try:
            idx = next(i for i, u in enumerate(conversation) if u.id == latest_candidate.id)
        except StopIteration:
            return None, None

        for j in range(idx - 1, -1, -1):
            if conversation[j].speaker == "interviewer":
                latest_interviewer = conversation[j]
                break
    else:
        for utt in reversed(conversation):
            if utt.speaker == "interviewer":
                latest_interviewer = utt
                break

    return latest_interviewer, latest_candidate


# =========================
# 2) 最近對話脈絡（以 candidate index 為 anchor）
# =========================
def build_recent_context(
    conversation: List[Utterance],
    anchor_idx: int,
    window: int = 6,
) -> str:
    start = max(0, anchor_idx - window)
    seg = conversation[start: anchor_idx + 1]

    lines: List[str] = []
    for u in seg:
        role = "面試官" if u.speaker == "interviewer" else "面試者"
        t = re.sub(r"\s+", " ", u.text or "").strip()
        lines.append(f"{role}: {t}")

    return "\n".join(lines)


# =========================
# 3) JSON 安全解析（支援 fenced json）
# =========================
def _safe_json_obj(text: str) -> Optional[dict]:
    """
    Try to extract a JSON object from raw text.
    Supports:
      - ```json ... ```
      - first {...} block
    """

    logger.info(f'Extracting JSON from text of length {len(text)} type {type(text)}')

    if not text:
        return None

    fence = re.search(r"```json\s*([\s\S]*?)\s*```", text)
    if fence:
        try:
            obj = json.loads(fence.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass

    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None

    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        logger.exception("Failed to parse JSON from text")


# =========================
# 4) 題目 intent（規則法）
# =========================
def summarize_question_intent(latest_q: str) -> dict:
    """
    只依賴「題目」，不看回答
    """
    q = latest_q or ""
    must_cover: List[str] = []

    if "識別" in q or "瓶頸" in q:
        must_cover.append("瓶頸識別")
    if "選擇" in q or "策略" in q or "優化" in q:
        must_cover.append("優化策略選擇")
    if "衡量" in q or "成效" in q or "指標" in q:
        must_cover.append("成效衡量/指標")

    if not must_cover:
        must_cover = ["核心作法", "關鍵決策", "衡量方式"]

    anchor_terms = [
        "效能", "瓶頸", "反應時間", "延遲",
        "指標", "衡量", "優化", "策略", "監控"
    ]

    return {
        "must_cover": must_cover,
        "anchor_terms": anchor_terms,
        "target_competency": "題目核心能力",
    }


# =========================
# 5) Diagnosis prompt（只做診斷）
# =========================
def build_followup_diagnosis_prompt(
    question: str,
    conversation: str,
    intent_pack: dict,
) -> str:
    must_cover = intent_pack.get("must_cover", [])
    target_competency = intent_pack.get("target_competency", "題目核心能力")

    return f"""
你是一位資深面試官。請做「追問診斷」，不要產生追問句。

【面試官原題（主軸，不可偏離）】
{question}

【最近對話脈絡（用來判斷他是不是在接話/偏題）】
{conversation}

【候選人回答】
請由對話脈絡中擷取候選人最新的回答

【必答要素（你要用它來拉回主題）】
{must_cover}

任務：
1) 判斷是否需要拉回主題 redirect_needed = true/false
2) 列出缺少的必答要素 missing_must_cover（只能從【必答要素】中選）
3) 若 redirect_needed=false（未偏題），才允許從回答中選 focus_point（從回答句子抽一個短片段即可）
4) 產出 intent 與 reason（關鍵字即可）

issue_type 僅能擇一：
- 細節不足
- 缺少量化/證據
- 邏輯跳躍/前後不一致
- 避而不答/答非所問
- 風險/權衡未提
- 角色/責任不清
- 成果與方法未對齊
- 術語空泛/缺乏落地

只輸出 JSON（不得有任何多餘文字）：
{{
  "redirect_needed": true,
  "issue_type": "...",
  "target_competency": "{target_competency}",
  "missing_must_cover": ["..."],
  "focus_point": "",
  "reason": "...",
  "intent": "..."
}}
""".strip()


# =========================
# 6) Follow-up prompt（只產生追問）
# =========================
def build_followup_question_prompt(
    question: str,
    conversation: str,
    diag: FollowUpDiagnosis,
    num_questions: int,
    intent_pack: dict,
    missing_must_cover: List[str],
    redirect_needed: bool,
) -> str:
    anchor_terms = intent_pack.get("anchor_terms", [])
    must_cover_text = "、".join(missing_must_cover) if missing_must_cover else "（無）"

    return f"""
你是一位真人面試官，正在接著剛剛那句回答追問。

【最近對話脈絡】
{conversation}

【面試官原題（不可偏離主軸）】
{question}

【候選人回答】
請由對話脈絡中擷取候選人的回答

【追問診斷】
redirect_needed: {str(redirect_needed).lower()}
issue_type: {diag.issue_type}
focus_point: {diag.focus_point}
intent: {diag.intent}
missing_must_cover: {must_cover_text}

【硬規則（必須遵守）】
- 只產生 {num_questions} 題
- 每題追問至少包含 1 個錨點詞：{anchor_terms}
- redirect_needed=true 時：優先追 missing_must_cover（要把人拉回主題）
- redirect_needed=false 時：以 focus_point 延伸追問，補具體、量化、方法或決策
- 禁止通用模板句型（例如「可以把這件事拆成幾個步驟嗎」「你怎麼判斷做得好」這種）
- 問法要像接話、短句、具體、自然，避免教科書口吻
- 不要輸出任何多餘文字

輸出 JSON（不得有任何多餘文字）：
{{
  "follow_ups": ["...", "..."]
}}
""".strip()



# 8) Public API
def generate_followups_for_latest_qa(
    question: str,
    conversation: str,
    num_questions: int = 2
) -> List[FollowUpQuestion]:
    """
    Public API: 產生最新 QA 的延伸追問
    """

    intent_pack = summarize_question_intent(question)

    # ---- Diagnosis ----
    answer_diagnosis_prompt = build_followup_diagnosis_prompt(
        question=question,
        conversation=conversation,
        intent_pack=intent_pack,
    )
    _write_debug("answer_diagnosis_prompt=", answer_diagnosis_prompt)

    # try structured output with Pydantic model
    try:
        dr: DiagnosisResult = invoke_structured_output(answer_diagnosis_prompt, DiagnosisResult)
        _write_debug("answer_diagnosis_result=", dr.model_dump_json())

        redirect_needed = bool(dr.redirect_needed)
        missing_must_cover = [str(x).strip() for x in (dr.missing_must_cover or []) if str(x).strip()]

        diag = FollowUpDiagnosis(
            issue_type=str(dr.issue_type or "").strip(),
            focus_point=str(dr.focus_point or "").strip(),
            reason=str(dr.reason or "").strip(),
            intent=str(dr.intent or "").strip(),
        )
    except Exception:
        logger.exception("Structured diagnosis failed, falling back to permissive JSON parse")
        raw = invoke_llm_json_fallback(answer_diagnosis_prompt)
        _write_debug("answer_diagnosis_result=", str(raw))

        redirect_needed = bool(raw.get("redirect_needed", False)) if isinstance(raw, dict) else False
        missing_must_cover = raw.get("missing_must_cover", []) if isinstance(raw, dict) else []
        if not isinstance(missing_must_cover, list):
            missing_must_cover = []
        missing_must_cover = [str(x).strip() for x in missing_must_cover if str(x).strip()]

        diag = FollowUpDiagnosis(
            issue_type=str(raw.get("issue_type", "") if isinstance(raw, dict) else "").strip(),
            focus_point=str(raw.get("focus_point", "") if isinstance(raw, dict) else "").strip(),
            reason=str(raw.get("reason", "") if isinstance(raw, dict) else "").strip(),
            intent=str(raw.get("intent", "") if isinstance(raw, dict) else "").strip(),
        )

    # ✅ 重要：redirect 情境不應因 focus_point 空而放棄
    if (not redirect_needed) and (len(diag.focus_point) < 2):
        return []

    # ✅ 若需要 redirect，但模型沒給 missing_must_cover，代表診斷不可靠，保守回空
    if redirect_needed and not missing_must_cover:
        return []

    # ---- Follow-up questions ----
    followup_question_prompt = build_followup_question_prompt(
        question=question,
        conversation=conversation,
        diag=diag,
        num_questions=num_questions,
        intent_pack=intent_pack,
        missing_must_cover=missing_must_cover,
        redirect_needed=redirect_needed,
    )
    _write_debug("followup_question_prompt=", followup_question_prompt)

    # followup_question = call_llm(followup_question_prompt)
    # try structured output for follow-up questions
    try:
        fq: FollowupQuestionsResponse = invoke_structured_output(followup_question_prompt, FollowupQuestionsResponse)
        _write_debug("followup_question=", fq.model_dump_json())
        qs = fq.follow_ups or []
        if not isinstance(qs, list):
            qs = []
    except Exception:
        logger.exception("Structured followup generation failed, falling back to permissive JSON parse")
        raw_fq = invoke_llm_json_fallback(followup_question_prompt)
        _write_debug("followup_question=", str(raw_fq))
        qs = raw_fq.get("follow_ups", []) if isinstance(raw_fq, dict) else []
        if not isinstance(qs, list):
            qs = []

    out: List[FollowUpQuestion] = []
    for q in qs[:num_questions]:
        if isinstance(q, str) and q.strip():
            out.append(
                FollowUpQuestion(
                    question=q.strip(),
                    reason=diag.reason or "補足關鍵資訊",
                    related_utterance_id='',
                )
            )

    _write_debug("followup result=", out)

    return out


if __name__ == "__main__":

    question="""
    請問在處理系統高併發效能瓶頸時，你通常如何識別問題點？
    """

    conversation_history = """
    請問在處理系統高併發效能瓶頸時，你通常如何識別問題點？"
    我會先看 CPU 使用率，如果太高就加機器。也會看 Log 紀錄。
    """
    
    try:
        followup_questions = generate_followups_for_latest_qa(
            question=question,
            conversation=conversation_history,
            num_questions=2     # 想要產生幾題
        )

        # --- 步驟 4: 輸出結果 ---
        print(f"--- 診斷與追問結果 ---")
        for i, obj in enumerate(followup_questions):
            print(f"追問 {i+1}: {obj.question}")
            print(f"背後原因: {obj.reason}")
            print("-" * 20)

    except Exception as e:
        print(f"產生追問時發生錯誤: {e}")
