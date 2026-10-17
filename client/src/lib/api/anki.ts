import type {
  AnkiNote,
  CreateNoteRequest,
  ComprehensibilityRequest,
  ComprehensibilityEvent,
  NoteTypeIssue,
} from 'shared';
import { verifyNoteAt } from '../noteVerification';
import { API_BASE, fetchJson, notifyUsageChanged, streamSSE, throwHttpError } from './core';

export interface MigrationInfo {
  modelName: string;
  newFields: string[];
}

export class MigrationRequiredError extends Error {
  migrations: MigrationInfo[];
  constructor(migrations: MigrationInfo[]) {
    super('Note type migration required');
    this.name = 'MigrationRequiredError';
    this.migrations = migrations;
  }
}
// Anki API
export const ankiApi = {
  getDecks: () => fetchJson<{ decks: string[] }>('/anki/decks').then((r) => r.decks),
  search: (query: string) =>
    fetchJson<{ notes: AnkiNote[] }>('/anki/search', {
      method: 'POST',
      body: JSON.stringify({ query }),
    }).then((r) => r.notes),
  createNote: async (note: CreateNoteRequest) => {
    const resp = await fetch(`${API_BASE}/anki/notes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(note),
    });
    if (resp.status === 409) {
      const data = await resp.clone().json();
      if (data.migrationRequired) {
        throw new MigrationRequiredError(data.migrations);
      }
    }
    if (!resp.ok) await throwHttpError(resp);
    notifyUsageChanged();
    return resp.json() as Promise<{ noteId: number; modelName: string }>;
  },
  verifyNote: (id: number, signal?: AbortSignal) =>
    verifyNoteAt(`${API_BASE}/anki/notes/${id}`, signal),
  deleteNote: (id: number) =>
    fetchJson<{ success: boolean }>(`/anki/notes/${id}`, { method: 'DELETE' }),
  getStatus: () => fetchJson<{ connected: boolean }>('/anki/status').then((r) => r.connected),
  sync: () => fetchJson<{ success: boolean }>('/anki/sync', { method: 'POST' }),
  comprehensibility: (req: ComprehensibilityRequest, signal?: AbortSignal) =>
    streamSSE<ComprehensibilityEvent>('/anki/comprehensibility', req, signal),
  checkHealth: () => fetchJson<{ issues: NoteTypeIssue[] }>('/anki/health-check'),
  updateTemplates: (
    modelName: string,
    templates?: Record<string, { front: string; back: string }>,
    css?: string
  ) =>
    fetchJson<{ modelName: string; version: number; updated: boolean }>('/anki/update-templates', {
      method: 'POST',
      body: JSON.stringify({ modelName, ...(templates && { templates }), ...(css && { css }) }),
    }),
  mergeTemplates: (current: string, proposed: string) =>
    fetchJson<{ merged: string }>('/anki/merge-templates', {
      method: 'POST',
      body: JSON.stringify({ current, proposed }),
    }),
};

// Language API
export const languageApi = {
  getLanguages: () =>
    fetchJson<{
      languages: Array<{ code: string; name: string; nativeName: string; script?: string }>;
    }>('/anki/languages').then((r) => r.languages),
};
