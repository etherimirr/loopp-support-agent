export type Mode = "chat" | "voice";

export type StepStatus = "start" | "progress" | "end" | "retry" | "error" | "degraded";

export interface StepEvent {
  id: string;
  name: string;
  label: string;
  status: StepStatus;
  kind?: string;
  detail?: string;
  latency_ms?: number;
  attempt?: number;
  retries?: number;
  args?: Record<string, unknown>;
  result?: unknown;
}

export interface Citation {
  chunk_id: string;
  title: string;
  section: string;
  score?: number | null;
}

export interface Escalation {
  reason: string;
  category: string;
  ticket_id: string | null;
  explanation: string;
}

export interface Metrics {
  turn_id: string;
  latency: Record<string, number>;
  tokens: { input: number; output: number; estimated: boolean };
  cost_usd: number;
  cost_basis: string;
  provider: string;
  degraded: boolean;
  degraded_reason: string;
}

export interface SessionState {
  session_id: string;
  verified: boolean;
  customer_name: string | null;
  account_id: string | null;
  tier: string | null;
  pending_intent: string | null;
  awaiting_confirmation: string | null;
  modes_used: string[];
  message_count: number;
}

export interface RetrievalHit {
  chunk_id: string;
  doc_id: string;
  title: string;
  section: string;
  text: string;
  tiers: string[];
  score: number;
}

export interface ToolCallTrace {
  name: string;
  args: Record<string, unknown>;
  attempts: number;
  status: string;
  result: unknown;
  error: string | null;
  latency_ms: number;
  retries: { attempt: number; error: string }[];
}

export interface Trace {
  turn_id: string;
  mode: Mode;
  user_message: string;
  started_at: string;
  faults: Record<string, unknown>;
  states: { state: string; t_ms: number }[];
  guard: Record<string, unknown> | null;
  route: Record<string, unknown> | null;
  retrieval: {
    query: string;
    tier_filter: string | null;
    threshold: number;
    hits: RetrievalHit[];
    top_score: number;
    query_coverage?: number;
    missing_terms?: string[];
    confident: boolean;
    embedder?: string;
    vector_store?: string;
  } | null;
  tool_calls: ToolCallTrace[];
  prompt: { system: string; messages: { role: string; content: string }[]; context_ids: string[] } | null;
  llm: {
    provider: string;
    model: string;
    attempts: number;
    retries: { attempt: number; kind: string; error: string }[];
    ttft_ms: number;
    total_ms: number;
    input_tokens: number;
    output_tokens: number;
    estimated_tokens: boolean;
    degraded: boolean;
    degraded_reason: string;
  } | null;
  verification: Record<string, unknown> | null;
  decision: Record<string, unknown> | null;
  escalation: Escalation | null;
  metrics?: Metrics;
  answer?: string;
  cancelled?: boolean;
}

export interface UIMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  mode: Mode;
  turnId?: string;
  steps: StepEvent[];
  citations: Citation[];
  escalation?: Escalation | null;
  degraded?: string | null;
  interrupted?: boolean;
  streaming?: boolean;
  error?: string | null;
  metrics?: Metrics;
}

export interface Faults {
  tool_failure: "off" | "transient" | "persistent";
  tool_failure_target: string;
  llm_timeout: boolean;
  llm_rate_limit: boolean;
}

export interface Health {
  ok: boolean;
  llm_provider: string;
  llm_model: string;
  configured_model: string;
  embedder: string;
  vector_store: string;
  chunks: number;
  retrieval_threshold: number;
}

export interface DemoAccount {
  name: string;
  email: string;
  pin: string;
  tier: string;
  billing_cycle: string;
  contract: string;
  try: string;
}
