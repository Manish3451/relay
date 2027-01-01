import { api } from "./client";
import type {
  Agent, AgentSpec, AgentStatus, AgentSummary, AgentTemplate, AgentVersion, AgentVersionDetail, CallTicket,
  Items, KbDocument, KbDocumentDetail, KbHit, PhoneNumber, TemplateInfo, ToolInfo, VoiceOption,
} from "./types";

export const agentsApi = {
  list: () => api.get<AgentSummary[]>("/v1/agents"),
  templates: () => api.get<TemplateInfo[]>("/v1/agents/templates"),
  create: (body: { name: string; template: AgentTemplate; spec?: AgentSpec }) => api.post<Agent>("/v1/agents", body),
  get: (id: string) => api.get<Agent>(`/v1/agents/${id}`),
  update: (id: string, body: { name?: string; status?: Exclude<AgentStatus, "draft">; draft?: AgentSpec }) =>
    api.patch<Agent>(`/v1/agents/${id}`, body),
  remove: (id: string) => api.del(`/v1/agents/${id}`),
  publish: (id: string, note: string) => api.post<AgentVersion>(`/v1/agents/${id}/publish`, { note }),
  versions: (id: string) => api.get<AgentVersion[]>(`/v1/agents/${id}/versions`),
  version: (id: string, v: number) => api.get<AgentVersionDetail>(`/v1/agents/${id}/versions/${v}`),
  rollback: (id: string, v: number) => api.post<Agent>(`/v1/agents/${id}/rollback/${v}`),
  testCall: (id: string, useDraft = true) => api.post<CallTicket>(`/v1/agents/${id}/test-call`, { use_draft: useDraft }),
  tools: () => api.get<ToolInfo[]>("/v1/tools"),
  voices: () => api.get<VoiceOption[]>("/v1/voices"),
};

export const kbApi = {
  list: (agentId?: string) => api.get<Items<KbDocument>>("/v1/kb", { agent_id: agentId }),
  create: (body: { title: string; content: string; agent_id?: string | null; source?: string }) =>
    api.post<KbDocument>("/v1/kb", body),
  get: (id: string) => api.get<KbDocumentDetail>(`/v1/kb/${id}`),
  update: (id: string, body: { title?: string; content?: string }) => api.patch<KbDocument>(`/v1/kb/${id}`, body),
  remove: (id: string) => api.del(`/v1/kb/${id}`),
  reindex: (id: string) => api.post<KbDocument>(`/v1/kb/${id}/reindex`),
  search: (body: { query: string; agent_id?: string | null; k?: number }) =>
    api.post<{ hits: KbHit[] }>("/v1/kb/search", body),
};

export const numbersApi = {
  list: () => api.get<Items<PhoneNumber>>("/v1/numbers"),
  create: (body: { provider: "browser" | "twilio"; label: string; agent_id?: string | null; e164?: string }) =>
    api.post<PhoneNumber>("/v1/numbers", body),
  update: (id: string, body: { label?: string; agent_id?: string | null; status?: PhoneNumber["status"] }) =>
    api.patch<PhoneNumber>(`/v1/numbers/${id}`, body),
  remove: (id: string) => api.del(`/v1/numbers/${id}`),
};
