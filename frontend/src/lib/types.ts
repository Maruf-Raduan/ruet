/** The backend's answers. Names follow backend/app/portal. */

export type Me = {
  email: string;
  name: string;
  role: "ADMIN" | "OFFICER";
  bank: string | null;
  bank_status: BankStatus | null;
};

export type BankStatus = "PENDING" | "APPROVED" | "SUSPENDED";

export type Bank = {
  id: number;
  code: string;
  status: BankStatus;
  created_at: string;
  decided_at: string | null;
  officers: { name: string; email: string }[];
  connected_runs: number;
};

export type Run = {
  id: number;
  city_run_id: string;
  status: "JOINING" | "RUNNING" | "ENDED" | "ABANDONED";
  starts_at: string | null;
  ends_at: string | null;
  seconds_per_minute: number | null;
  created_at: string;
};

export type Activity = {
  id: number;
  at: string;
  city_time: string | null;
  run_id: number;
  city_run_id: string;
  case_id: number | null;
  city_case_id: string | null;
  bank: string | null;
  module: string;
  name: string;
  status: "OK" | "FAILED";
  summary: string;
};

export type Failures = {
  steps: (Activity & { detail: Record<string, unknown> })[];
  llm_calls: {
    id: number;
    at: string;
    city_case_id: string | null;
    purpose: string;
    provider: string;
    model: string;
    status: string;
  }[];
};

/** Money in dollars arrives as text, because it is a decimal number. */
export type CostRow = { name: string; calls: number; cost_usd: string };

export type Costs = {
  total_usd: string;
  calls: number;
  failed_calls: number;
  outside_cases_usd: string;
  by_purpose: CostRow[];
  by_model: CostRow[];
  by_case: {
    case_id: number;
    city_case_id: string;
    city_run_id: string;
    run_id: number;
    calls: number;
    cost_usd: string;
  }[];
};

export type DocumentStatus = "IN_FORCE" | "NOT_YET" | "REPLACED" | "NO_AUTHORITY";

export type DocumentRow = {
  id: number;
  document_id: string;
  issuer: string;
  title: string;
  kind: string | null;
  issued: string;
  effective: string;
  status: DocumentStatus;
  replaced_by: string | null;
  from_rule_change: boolean;
  rule_count: number;
  summary: string | null;
};

export type Rule = {
  topic: string;
  section: string;
  amount_above: number | null;
  amount_up_to: number | null;
  evidence: string[];
  conditions: string;
  passage: string;
};

export type DocumentDetail = DocumentRow & {
  text: string;
  has_pdf: boolean;
  extraction: { rules: Rule[] } | null;
};

export type Notice = {
  id: number;
  title: string;
  body: string;
  updated_at: string;
};

export type Flag = "ENDING_SOON" | "MOVING" | "FAILED" | "UNSURE";

/** In Taka. The parts add up to `stolen`, which is only a claim if `judged_stolen` is false. */
export type Money = {
  stolen: number;
  frozen: number;
  temporary: number;
  lost: number;
  returned: number;
  loose: number;
};

export type CaseRow = {
  id: number;
  city_case_id: string;
  run_id: number;
  city_run_id: string;
  kind: "THEFT" | "RELEASE";
  status: "OPEN" | "CLOSED";
  outcome: string | null;
  bank: string;
  opened_at: string;
  closed_at: string | null;
  city_now: string;
  money: Money;
  /** False once the report was rejected. */
  judged_stolen: boolean;
  flags: Flag[];
  next_freeze_end: string | null;
  what_happened: string[];
};

/** Fields after `own` are there only for the viewer's own side. */
export type Account = {
  account_id: string;
  bank: string | null;
  role: "SOURCE" | "TRAIL" | "FROZEN" | "SENDER";
  connected: boolean;
  arrived: number | null;
  own: boolean;
  type?: string | null;
  owner?: string | null;
  balance?: number | null;
  /** In a request to lift a freeze: what is frozen in the account. */
  held?: number;
};

export type Transfer = {
  ref: string;
  at: string;
  amount: number;
  from_account: string | null;
  from_bank: string;
  to_account: string | null;
  to_bank: string;
  own: boolean;
  memo?: string | null;
};

export type Freeze = {
  account_id: string;
  bank: string | null;
  amount: number;
  kind: "TEMPORARY" | "PERMANENT";
  status: "STARTING" | "ACTIVE" | "UNDER_REVIEW" | "LAPSED" | "RELEASED";
  starts_at: string;
  ends_at: string | null;
  own: boolean;
  freeze_id?: string;
  basis?: string | null;
};

export type CaseMessage = {
  id: string | null;
  at: string;
  bank: string;
  kind: "MESSAGE" | "ANSWER" | "REPLY";
  text: string;
  files: string[];
  customer?: string | null;
  summary?: string;
  asked?: string;
  answer_status?: string;
};

export type Signal = { name: string; weight: number; reason: string; evidence: string[] };

export type Correction = { id: number; officer: string; reason: string; created_at: string };

export type Decision = {
  id: number;
  bank: string;
  at: string;
  subject: string;
  decision: string;
  reason: string;
  score: number | null;
  band: "HIGH" | "MEDIUM" | "LOW" | null;
  signals: Signal[];
  /** Chance of theft by the regression model, 0 to 1. It doesn't decide anything. */
  regression?: number | null;
  alternatives: string[];
  evidence: string[];
  documents: { id: number; document_id: string; title: string; passages: string[] }[];
  corrections: Correction[];
  /** Part of the reason belongs to another bank, so the fields below are missing. */
  is_cut?: boolean;
  doubts?: string[];
  model_view?: {
    view: "MORE" | "SAME" | "LESS";
    reasons: string[];
    /** Earlier officer corrections that this decision took into account. */
    corrections?: { id: number; reason: string }[];
  } | null;
};

export type TimelineItem = {
  at: string;
  bank: string;
  kind: "CASE" | "MESSAGE" | "TRACE" | "DECISION" | "ACTION" | "FREEZE";
  text: string;
  result: string | null;
  failed: boolean;
  own: boolean;
  reason?: string | null;
  type?: string;
  is_empty?: boolean;
  is_reply?: boolean;
  state?: string;
  basis?: string | null;
  ready_at?: string | null;
  decision_id?: number;
  subject?: string;
};

export type LinkedCase = {
  id: number;
  city_case_id: string;
  kind: CaseRow["kind"];
  account_id: string;
  status: string;
  outcome: string | null;
};

export type CaseDetail = CaseRow & {
  llm_cost_usd: string;
  accounts: Account[];
  freezes: Freeze[];
  messages: CaseMessage[];
  decisions: Decision[];
  timeline: TimelineItem[];
  linked: LinkedCase[];
  report_to_bank: string | null;
};

export type MoneyMapData = {
  accounts: Account[];
  transfers: Transfer[];
  freezes: Freeze[];
  cash_out: number;
  lost_sight: number;
  judged_stolen: boolean;
  assumption: string | null;
};

export type FreezeRow = {
  case_id: number;
  city_case_id: string;
  city_run_id: string;
  city_now: string;
  freeze: Freeze;
};
