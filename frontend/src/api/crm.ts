import { api, type Query } from "./client";
import type {
  Booking, CalendarSettings, Contact, ContactActivity, ContactInput, DncEntry, ImportResult, Items, Page, Resource,
  Service, Slot,
} from "./types";

export const contactsApi = {
  list: (q: Query) => api.get<Page<Contact>>("/v1/contacts", q),
  create: (body: ContactInput) => api.post<Contact>("/v1/contacts", body),
  get: (id: string) => api.get<Contact>(`/v1/contacts/${id}`),
  update: (id: string, body: Partial<ContactInput>) => api.patch<Contact>(`/v1/contacts/${id}`, body),
  remove: (id: string) => api.del(`/v1/contacts/${id}`),
  importCsv: (csv: string) => api.post<ImportResult>("/v1/contacts/import", { csv }),
  activity: (id: string) => api.get<ContactActivity>(`/v1/contacts/${id}/activity`),
};

export const dncApi = {
  list: () => api.get<Items<DncEntry>>("/v1/dnc"),
  add: (phone: string, reason = "") => api.post<DncEntry>("/v1/dnc", { phone, reason }),
  remove: (id: string) => api.del(`/v1/dnc/${id}`),
};

export const calendarApi = {
  settings: () => api.get<CalendarSettings>("/v1/calendar/settings"),
  saveSettings: (body: Omit<CalendarSettings, "provider">) => api.put<CalendarSettings>("/v1/calendar/settings", body),
  services: () => api.get<Service[]>("/v1/services"),
  createService: (body: Omit<Service, "id">) => api.post<Service>("/v1/services", body),
  updateService: (id: string, body: Partial<Omit<Service, "id">>) => api.patch<Service>(`/v1/services/${id}`, body),
  removeService: (id: string) => api.del(`/v1/services/${id}`),
  resources: () => api.get<Resource[]>("/v1/resources"),
  createResource: (body: Omit<Resource, "id">) => api.post<Resource>("/v1/resources", body),
  updateResource: (id: string, body: Partial<Omit<Resource, "id">>) => api.patch<Resource>(`/v1/resources/${id}`, body),
  removeResource: (id: string) => api.del(`/v1/resources/${id}`),
  availability: (q: { service_id: string; date: string; days?: number; part_of_day?: string }) =>
    api.get<{ slots: Slot[] }>("/v1/calendar/availability", q),
};

export const bookingsApi = {
  list: (q: Query) => api.get<Page<Booking>>("/v1/bookings", q),
  create: (body: { slot_id: string; contact_id: string; notes?: string }) => api.post<Booking>("/v1/bookings", body),
  cancel: (id: string) => api.patch<Booking>(`/v1/bookings/${id}`, { status: "cancelled" }),
  move: (id: string, slotId: string) => api.patch<Booking>(`/v1/bookings/${id}`, { slot_id: slotId }),
  setNotes: (id: string, notes: string) => api.patch<Booking>(`/v1/bookings/${id}`, { notes }),
};
