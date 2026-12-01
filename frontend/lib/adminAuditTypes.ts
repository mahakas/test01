/**
 * Shared types for the Glass-Box admin surfaces.
 *
 * They live in their own module so the observability panel, the feedback review
 * queue and the shared audit-detail drawer can all import them without pulling
 * one component into another (which would make the import graph circular).
 */

export type AdminAuditSummary = {
  id: string;
  user_id: string | null;
  session_id: string | null;
  feature_key: string;
  provider_id: number | null;
  model_name: string | null;
  tokens_in: number;
  tokens_out: number;
  estimated_cost_usd: number;
  latency_ms: number;
  status: string;
  rag_hit_count: number;
  flag_reason: string | null;
  created_at: string | null;
  preview: string;
};

export type AdminAuditDetail = AdminAuditSummary & {
  request_messages_json: { role?: string; content?: unknown }[];
  response_text: string | null;
  rag_citations_json: Record<string, unknown>[];
  error_message: string | null;
  skill_id: string | null;
  flagged_by: string | null;
};
