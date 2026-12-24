import { api } from "./client";
import type { ApiKey, ApiKeyCreated, AppConfig, Health, Me, Org, Role, Team } from "./types";

export const accountApi = {
  config: () => api.get<AppConfig>("/api/config"),
  health: () => api.get<Health>("/api/health"),
  me: () => api.get<Me>("/v1/me"),
  createOrg: (body: { name: string; time_zone: string }) => api.post<Org>("/v1/orgs", body),
  currentOrg: () => api.get<Org>("/v1/orgs/current"),
  updateOrg: (body: Partial<Pick<Org, "name" | "time_zone">>) => api.patch<Org>("/v1/orgs/current", body),
  team: () => api.get<Team>("/v1/team"),
  invite: (body: { email: string; role: Role }) => api.post<unknown>("/v1/team/invites", body),
  cancelInvite: (id: string) => api.del(`/v1/team/invites/${id}`),
  setRole: (userId: string, role: Role) => api.patch<unknown>(`/v1/team/members/${userId}`, { role }),
  removeMember: (userId: string) => api.del(`/v1/team/members/${userId}`),
  apiKeys: () => api.get<ApiKey[]>("/v1/api-keys"),
  createApiKey: (name: string) => api.post<ApiKeyCreated>("/v1/api-keys", { name }),
  revokeApiKey: (id: string) => api.del(`/v1/api-keys/${id}`),
};
