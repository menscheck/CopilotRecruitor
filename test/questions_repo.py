from __future__ import annotations

from pathlib import Path
from typing import List

from dashboard.schemas import InterviewQuestion 


def parse_questions_txt(text: str) -> List[InterviewQuestion]:
    """
    解析格式：
      id: Q1
      type: 技術
      weight: 2.0
      question: ...
      criteria:
      - ...
      - ...
    題目之間用 --- 分隔
    """
    blocks = [b.strip() for b in text.split("---") if b.strip()]
    questions: List[InterviewQuestion] = []

    for b in blocks:
        lines = [ln.rstrip() for ln in b.splitlines() if ln.strip()]
        kv: dict = {}
        criteria: List[str] = []
        in_criteria = False

        for ln in lines:
            if in_criteria:
                if ln.lstrip().startswith("- "):
                    criteria.append(ln.lstrip()[2:].strip())
                    continue
                else:
                    in_criteria = False

            if ln.startswith("criteria:"):
                in_criteria = True
                continue

            if ":" in ln:
                k, v = ln.split(":", 1)
                kv[k.strip().lower()] = v.strip()

        qid = (kv.get("id", "")).strip()
        qtype = (kv.get("type") or kv.get("qtype") or "").strip()
        qtext = (kv.get("question", "")).strip()

        # 建議預設 1.0，避免漏填 weight → 0 導致加權怪掉
        w_raw = (kv.get("weight", "1.0")).strip()

        if not qid or not qtext:
            continue

        try:
            weight = float(w_raw)
        except ValueError:
            weight = 1.0

        questions.append(
            InterviewQuestion(
                id=qid,
                qtype=qtype,
                weight=weight,
                question=qtext,
                criteria=criteria,
            )
        )

    return questions


def load_questions_from_prep_dir(prep_dir: Path) -> List[InterviewQuestion]:
    """
    不指定檔名：從 prep_questions 資料夾讀取「唯一的一個檔案」作為題庫。
    - 若沒有檔案 → 回傳空陣列
    - 若超過一個檔案 → 明確拋錯，避免誤讀

    注意：此函式屬於 I/O 便利工具（給你本機測試用），主流程不應被它綁死。
    """
    if not prep_dir.exists():
        return []

    # 過濾隱藏檔與常見雜檔，避免 .DS_Store / thumbs.db 造成「超過一個檔案」誤判
    files = [
        f for f in prep_dir.iterdir()
        if f.is_file()
        and not f.name.startswith(".")
        and f.suffix.lower() in {".txt", ".md"}
    ]

    if not files:
        return []

    if len(files) > 1:
        raise RuntimeError(
            f"prep_questions 資料夾中只能放一個題庫檔案，目前找到 {len(files)} 個："
            + ", ".join(f.name for f in files)
        )

    qfile = files[0]
    text = qfile.read_text(encoding="utf-8").strip()
    if not text:
        return []

    return parse_questions_txt(text)


def build_questions_rubric_text(questions: List[InterviewQuestion]) -> str:
    """
    供 LLM 參考的題目描述 + 統一 Answer Quality Rubric（5 維、每維 0-4）。
    """
    if not questions:
        return ""

    rubric = (
        "【Answer Quality 統一評分 Rubric（每題共用）】\n"
        "- 只根據『對話內容』評分，不得引用履歷/JD/猜測。\n"
        "- 回答長度不得作為加分理由。\n"
        "- 每題 5 個維度，每維 0~4 分（0=無/錯、4=完整且有證據），再換算百分比。\n"
        "  1) 切題程度：是否正面回答核心；是否偏題/回避。\n"
        "  2) 具體程度：是否有情境/流程/指標/可驗證事實。\n"
        "  3) 思考脈絡：是否有因果、取捨、為何有效。\n"
        "  4) 實務可行性：是否提測試/監控/回滾/可維運。\n"
        "  5) 風險意識與誠信：是否一致、不誇大、歸因清楚、提風險與補救。\n"
        "- Cap 規則（避免口條綁架）：\n"
        "  * 若『切題程度』<=1 → final_pct 最高 40\n"
        "  * 若偵測回避（答非所問/轉移焦點/空話填充）→ final_pct 最高 60\n"
        "  * 若是技術/工程題且『具體程度』<=1 → final_pct 最高 70\n"
    )

    blocks: List[str] = []
    for q in questions:
        crit = "\n".join([f"- {c}" for c in q.criteria]) if q.criteria else "(無)"
        blocks.append(
            f"【題目ID：{q.id}】\n"
            f"題目類型：{q.qtype}\n"
            f"題目內容：{q.question}\n"
            f"題目評估重點（補充）：\n{crit}\n"
            f"本題滿分：100\n"
        )

    return rubric + "\n\n" + "\n\n".join(blocks)
