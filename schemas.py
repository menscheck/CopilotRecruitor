from typing import List, Literal, Optional
from pydantic import BaseModel, Field

SpeakerRole = Literal["interviewer", "candidate"]


class Utterance(BaseModel):
    id: str
    speaker: SpeakerRole
    text: str


class InterviewQuestion(BaseModel):
    id: str
    qtype: str
    weight: float
    question: str
    criteria: List[str]


class FollowUpQuestion(BaseModel):
    question: str
    reason: str
    question_id: Optional[str] = None
    related_utterance_id: Optional[str] = None


# ---- 新版 Answer Quality schema (Pydantic) ----

class DimensionScore(BaseModel):
    dim_name: str = Field(..., description='relevance,specificity,reasoning,operability,risk_integrity')
    score_0_to_4: int = Field(..., ge=0, le=4)
    rationale: str = ""
    evidence: List[str] = []
    evidence_utterance_ids: List[str] = []
    gaps: List[str] = []


class QuestionScore(BaseModel):
    question_id: str
    max_points: int = 100

    raw_dim_total: int = 0          # 0~20
    raw_pct: float = 0.0            # 0~100

    caps_applied: List[str] = []
    final_pct: float = 0.0          # 0~100 after caps
    level: str = ""

    per_dim: List[DimensionScore] = Field(..., min_items=5, max_items=5)
    one_line_summary: str = ""


class InterviewDashboard(BaseModel):
    overall_pct: float = 0.0
    overall_comment: Optional[str] = None
    question_scores: List[QuestionScore] = []


class InterviewAnalysisResult(BaseModel):
    dashboard: InterviewDashboard
    followups: List[FollowUpQuestion] = []
    summary: str = ""


class FollowUpDiagnosis(BaseModel):
    issue_type: str
    focus_point: str
    reason: str
    intent: str


class DiagnosisResult(BaseModel):
    redirect_needed: bool = False
    issue_type: str = ""
    target_competency: str = ""
    missing_must_cover: List[str] = []
    focus_point: str = ""
    reason: str = ""
    intent: str = ""


class FollowupQuestionsResponse(BaseModel):
    follow_ups: List[str] = []


class MergeSummary(BaseModel):
    ai_text: str = ""
    ai_summary: str = ""