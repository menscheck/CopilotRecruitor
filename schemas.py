from dataclasses import dataclass, field
from typing import List, Literal, Optional

SpeakerRole = Literal["interviewer", "candidate"]

@dataclass
class Utterance:
    id: str
    speaker: SpeakerRole
    text: str


@dataclass
class InterviewQuestion:
    id: str
    qtype: str
    weight: float
    question: str
    criteria: List[str]


@dataclass
class FollowUpQuestion:
    question: str
    reason: str
    question_id: Optional[str] = None
    related_utterance_id: Optional[str] = None


# ---- 新版 Answer Quality schema ----

@dataclass
class DimensionScore:
    dim_name: str  # "relevance","specificity","reasoning","operability","risk_integrity"
    score_0_to_4: int
    rationale: str = ""
    evidence: List[str] = field(default_factory=list)
    evidence_utterance_ids: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)


@dataclass
class QuestionScore:
    question_id: str
    max_points: int = 100

    raw_dim_total: int = 0          # 0~20
    raw_pct: float = 0.0            # 0~100

    caps_applied: List[str] = field(default_factory=list)
    final_pct: float = 0.0          # 0~100 after caps
    level: str = ""                 # "優異"/"良好"/"尚可"/"不足"/"偏弱"

    per_dim: List[DimensionScore] = field(default_factory=list)
    one_line_summary: str = ""


@dataclass
class InterviewDashboard:
    overall_pct: float = 0.0
    overall_comment: Optional[str] = None
    question_scores: List[QuestionScore] = field(default_factory=list)


@dataclass
class InterviewAnalysisResult:
    dashboard: InterviewDashboard
    # 延伸追問已拆到另一個功能：這裡先保留欄位以兼容舊報表輸出
    followups: List[FollowUpQuestion] = field(default_factory=list)
    summary: str = ""  # 50 字內（中性摘要）

@dataclass
class FollowUpDiagnosis:
    issue_type: str
    focus_point: str
    reason: str
    intent: str