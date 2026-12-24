import { api, type Query } from "./client";
import type { CallDetail, CallSummary, CallTicket, Items, LiveCall, Message, Page, Ringing } from "./types";

export const callsApi = {
  list: (q: Query) => api.get<Page<CallSummary>>("/v1/calls", q),
  get: (id: string) => api.get<CallDetail>(`/v1/calls/${id}`),
  messages: (q: Query) => api.get<Page<Message>>("/v1/messages", q),
  live: () => api.get<Items<LiveCall>>("/v1/live"),
  ringing: () => api.get<Items<Ringing>>("/v1/calls/ringing"),
  answer: (attemptId: string) => api.post<CallTicket>(`/v1/calls/ringing/${attemptId}/answer`),
  decline: (attemptId: string) => api.post<void>(`/v1/calls/ringing/${attemptId}/decline`),
};
