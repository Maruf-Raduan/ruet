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
  created_at: string;
  updated_at: string;
};
