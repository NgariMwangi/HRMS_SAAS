export type RatingOption = {score: string | number; label: string};
export type AppraisalSection = { id: string; name: string; percentage: string | number };
export type Criterion = { id: string; section: string; title: string; expected: string; evidence: string; due_date: string | null; weight: string | number; rating_options?: RatingOption[] };
export type AppraisalTemplate = { id: string; name: string; weighted: boolean; sections?: AppraisalSection[]; criteria: Criterion[]; version: number };
export type Review = { id: string; company_id: string; name: string; start_date: string; end_date: string; employee_deadline: string; manager_deadline: string; acknowledgement_deadline: string; template_id: string; template_snapshot: AppraisalTemplate; preparation: "HR" | "MANAGER"; status: string; version: number };
export type AppraisalPerson = { id: string; name: string; branch_id: string; department_id: string | null; manager_id: string | null; branch_name?: string; department_name?: string };
export type Assessment = { responses: Array<{ criterion_id: string; comment: string; rating: number | string | null }>; achievements: string; challenges: string; support: string; summary: string; submitted_at?: string };
export type Development = { id: string; title: string; owner_id: string; due_date: string; status: string };
export type SimpleAppraisal = { id: string; company_id: string; review_id: string; employee_id: string; manager_id: string | null; version: number; status: string; preparation_ready: boolean; criteria: Criterion[]; context: Record<string, string>; self_review: Partial<Assessment>; manager_review: Partial<Assessment>; discussion: { meeting_date?: string; summary?: string; actions?: Development[] }; acknowledgement: { agrees?: boolean; comment?: string; reason?: string; at?: string; received?: boolean }; result: { unit?: "percent"; score?: string; rating?: string; sections?: Record<string, string> }; review: Review; deadline: string; overdue: boolean; history: Array<{ action: string; at: string; actor: string; reason: string; version: number }>; permissions: { own: boolean; manager: boolean; hr: boolean; finalize: boolean; reopen: boolean; self_assess: boolean } };
export const statusLabel: Record<string, string> = { PREPARATION: "Form preparation", SELF_REVIEW: "Employee self-review", MANAGER_REVIEW: "Manager assessment", DISCUSSION: "Discussion", HR_REVIEW: "HR review", ACKNOWLEDGEMENT: "Awaiting acknowledgement", COMPLETED: "Completed", DRAFT: "Draft", PUBLISHED: "In progress" };
export const nextTask: Record<string, string> = { PREPARATION: "Prepare objectives and confirm the appraiser before HR publishes.", SELF_REVIEW: "Employee: describe your achievements and complete your self-review.", MANAGER_REVIEW: "Assigned manager: assess each criterion and explain your ratings.", DISCUSSION: "Manager and employee: discuss the assessment and record next actions.", HR_REVIEW: "HR: check the assessment and discussion, then publish the result.", ACKNOWLEDGEMENT: "Employee: read the result and acknowledge receipt. Agreement is optional.", COMPLETED: "This appraisal is locked. Continue tracking the agreed development actions." };
export const ratingLabels = ["Significantly below expectations", "Partly meets expectations", "Meets expectations", "Exceeds expectations", "Significantly exceeds expectations"];
export const newCriterion = (): Criterion => ({ id: crypto.randomUUID(), section: "OBJECTIVE", title: "", expected: "", evidence: "", due_date: null, weight: 1 });
export const starterCriteria = (): Criterion[] => [{ ...newCriterion(), title: "Work results", expected: "Describe the employee's agreed responsibility and the result expected." }];

export const defaultRatingOptions = (): RatingOption[] => ratingLabels.map((label, index) => ({score: index + 1, label}));
export const criterionRatings = (criterion: Criterion): RatingOption[] => criterion.rating_options || defaultRatingOptions();

export function formatCriterionRating(criterion: Criterion, rating: number | string | null | undefined): string {
  if (rating === null || rating === undefined) return "Not rated";
  const option = criterionRatings(criterion).find(item => Number(item.score) === Number(rating));
  return `${rating}${option ? ` - ${option.label}` : ""}`;
}

export const resultSuffix = (result: SimpleAppraisal["result"]): string => result.unit === "percent" ? "%" : " / 5";

export const objectiveSectionName = (criterion: Criterion, template: AppraisalTemplate): string => template.sections?.find(section => section.id === criterion.section)?.name || "Objective";
