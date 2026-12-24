import { api, type Query } from "./client";
import type {
  CallAttempt, CallRule, Campaign, CampaignAttempt, CampaignInput, CampaignSummary, ComplianceCheck, Page,
  ScheduledCall, TickReport,
} from "./types";

export type ScheduledCallInput = {
  agent_id: string;
  contact_id: string;
  due_at: string;
  purpose?: string;
  max_attempts?: number;
  next_allowed?: boolean;
};
export type CallRuleInput = Pick<CallRule, "agent_id" | "name" | "rrule" | "time_zone" | "purpose" | "audience" | "active">;

export const scheduleApi = {
  list: (q: Query) => api.get<Page<ScheduledCall>>("/v1/scheduled-calls", q),
  create: (body: ScheduledCallInput) => api.post<ScheduledCall>("/v1/scheduled-calls", body),
  reschedule: (id: string, due_at: string) => api.patch<ScheduledCall>(`/v1/scheduled-calls/${id}`, { due_at }),
  cancel: (id: string) => api.del(`/v1/scheduled-calls/${id}`),
  attempts: (id: string) => api.get<CallAttempt[]>(`/v1/scheduled-calls/${id}/attempts`),
  callNow: (body: { agent_id: string; contact_id: string; purpose?: string }) =>
    api.post<ScheduledCall>("/v1/calls/outbound", body),
  compliance: (contactId: string, at?: string) =>
    api.get<ComplianceCheck>("/v1/compliance/check", { contact_id: contactId, at }),
  tick: () => api.post<TickReport>("/v1/scheduler/tick"),
};

export const rulesApi = {
  list: () => api.get<CallRule[]>("/v1/call-rules"),
  create: (body: CallRuleInput) => api.post<CallRule>("/v1/call-rules", body),
  update: (id: string, body: Partial<CallRuleInput>) => api.patch<CallRule>(`/v1/call-rules/${id}`, body),
  remove: (id: string) => api.del(`/v1/call-rules/${id}`),
  preview: (rrule: string, time_zone: string, count = 5) =>
    api.get<{ next: string[] }>("/v1/call-rules/preview", { rrule, time_zone, count }),
};

export const campaignsApi = {
  list: () => api.get<CampaignSummary[]>("/v1/campaigns"),
  create: (body: CampaignInput) => api.post<Campaign>("/v1/campaigns", body),
  get: (id: string) => api.get<CampaignSummary>(`/v1/campaigns/${id}`),
  update: (id: string, body: Partial<CampaignInput>) => api.patch<Campaign>(`/v1/campaigns/${id}`, body),
  remove: (id: string) => api.del(`/v1/campaigns/${id}`),
  addContacts: (id: string, body: { contact_ids?: string[]; tag?: string }) =>
    api.post<{ added: number }>(`/v1/campaigns/${id}/contacts`, body),
  start: (id: string) => api.post<Campaign>(`/v1/campaigns/${id}/start`),
  pause: (id: string) => api.post<Campaign>(`/v1/campaigns/${id}/pause`),
  attempts: (id: string, q: Query) => api.get<Page<CampaignAttempt>>(`/v1/campaigns/${id}/attempts`, q),
};
