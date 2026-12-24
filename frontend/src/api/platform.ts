import { api } from "./client";
import type {
  Analytics, EvalFamily, EvalResultDetail, EvalRun, EvalRunDetail, Integration, IntegrationKind, Webhook,
  WebhookCreated, WebhookDelivery, WebhookEvent,
} from "./types";

export const integrationsApi = {
  list: () => api.get<Integration[]>("/v1/integrations"),
  save: (kind: IntegrationKind, body: { enabled: boolean; config: Record<string, unknown> }) =>
    api.put<Integration>(`/v1/integrations/${kind}`, body),
  test: (kind: IntegrationKind) => api.post<{ ok: boolean; message: string }>(`/v1/integrations/${kind}/test`),
};

export const webhooksApi = {
  list: () => api.get<Webhook[]>("/v1/webhooks"),
  create: (body: { url: string; events: WebhookEvent[] }) => api.post<WebhookCreated>("/v1/webhooks", body),
  update: (id: string, body: { url?: string; events?: WebhookEvent[]; active?: boolean }) =>
    api.patch<Webhook>(`/v1/webhooks/${id}`, body),
  remove: (id: string) => api.del(`/v1/webhooks/${id}`),
  deliveries: (id: string) => api.get<WebhookDelivery[]>(`/v1/webhooks/${id}/deliveries`),
  test: (id: string) => api.post<unknown>(`/v1/webhooks/${id}/test`),
};

export const analyticsApi = {
  get: (q: { from: string; to: string; agent_id?: string }) => api.get<Analytics>("/v1/analytics", q),
};

export const evalsApi = {
  scenarios: () => api.get<{ families: EvalFamily[]; total: number }>("/v1/evals/scenarios"),
  run: (body: { families?: string[]; brain?: "rules" }) => api.post<EvalRun>("/v1/evals/run", body),
  list: () => api.get<EvalRun[]>("/v1/evals"),
  get: (id: string) => api.get<EvalRunDetail>(`/v1/evals/${id}`),
  result: (runId: string, scenarioId: string) =>
    api.get<EvalResultDetail>(`/v1/evals/${runId}/results/${encodeURIComponent(scenarioId)}`),
};
