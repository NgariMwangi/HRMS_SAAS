import uuid
from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_serializer


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RatingOption(Input):
    score: Decimal = Field(ge=0, le=1000, decimal_places=2)
    label: str = Field(min_length=1, max_length=200)



class Criterion(Input):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=80)
    section: str = Field(default="OBJECTIVE", min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    expected: str = Field(min_length=1, max_length=2000)
    evidence: str = Field(default="", max_length=2000)
    due_date: date | None = None
    weight: Decimal = Field(default=Decimal(0), ge=0, decimal_places=2)
    max_marks: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    rating_options: list[RatingOption] | None = Field(default=None, min_length=2, max_length=20)

    @model_validator(mode='after')
    def ordered_ratings(self):
        if self.section == 'BEHAVIOUR' and self.weight == 0:
            self.weight = Decimal(1)
        if self.rating_options:
            scores = [option.score for option in self.rating_options]
            if any(right <= left for left, right in zip(scores, scores[1:])):
                raise ValueError('Rating scores must be unique and ordered from lowest to highest')
        if self.max_marks is None:
            self.max_marks = self.rating_options[-1].score if self.rating_options else Decimal(5)
        if self.max_marks <= 0:
            raise ValueError("Maximum marks must be greater than zero")
        return self


class AppraisalSection(Input):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    percentage: Decimal = Field(gt=0, le=100, decimal_places=2)


class TemplateInput(Input):
    name: str = Field(min_length=1, max_length=160)
    weighted: bool = False
    sections: list[AppraisalSection] = Field(default_factory=list, max_length=20)
    criteria: list[Criterion] = Field(min_length=1, max_length=50)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def unique(self):
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("Each criterion must have a unique identifier")
        return self


class ReviewInput(Input):
    name: str = Field(min_length=1, max_length=160)
    start_date: date
    end_date: date
    employee_deadline: date
    manager_deadline: date
    acknowledgement_deadline: date
    template_id: uuid.UUID
    preparation: Literal["HR", "MANAGER"] = "HR"
    employee_ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def dates(self):
        if not self.start_date <= self.end_date <= self.employee_deadline <= self.manager_deadline <= self.acknowledgement_deadline:
            raise ValueError("Use a valid performance period followed by employee, manager and acknowledgement deadlines")
        if len(set(self.employee_ids)) != len(self.employee_ids):
            raise ValueError("Select each employee only once")
        return self


class Version(Input):
    version: int = Field(ge=1)


class PreparationInput(Version):
    manager_id: uuid.UUID | None = None
    criteria: list[Criterion] = Field(min_length=1, max_length=50)
    ready: bool = False


class ResponseItem(Input):
    criterion_id: str = Field(min_length=1, max_length=80)
    comment: str = Field(default="", max_length=4000)
    rating: Decimal | None = Field(default=None, ge=0, decimal_places=2)

    @field_serializer('rating', when_used='json')
    def rating_number(self, value):
        if value is None:
            return None
        return int(value) if value == value.to_integral_value() else float(value)


class AssessmentInput(Version):
    responses: list[ResponseItem] = Field(default_factory=list, max_length=50)
    achievements: str = Field(default="", max_length=5000)
    challenges: str = Field(default="", max_length=5000)
    support: str = Field(default="", max_length=5000)
    summary: str = Field(default="", max_length=5000)
    submit: bool = False


class DevelopmentItem(Input):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=80)
    title: str = Field(min_length=1, max_length=500)
    owner_id: uuid.UUID
    due_date: date
    status: Literal["NOT_STARTED", "IN_PROGRESS", "COMPLETED"] = "NOT_STARTED"


class DiscussionInput(Version):
    meeting_date: date
    summary: str = Field(min_length=1, max_length=5000)
    actions: list[DevelopmentItem] = Field(default_factory=list, max_length=30)
    submit: bool = False


class ActionInput(Version):
    action: Literal["RETURN_SELF", "RETURN_MANAGER", "PUBLISH", "ACKNOWLEDGE", "CLOSE", "REOPEN"]
    reason: str = Field(default="", max_length=4000)
    agrees: bool = True


class DevelopmentUpdate(Version):
    action_id: str = Field(max_length=80)
    status: Literal["NOT_STARTED", "IN_PROGRESS", "COMPLETED"]
