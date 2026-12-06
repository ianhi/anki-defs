import type {
  AnkiNote,
  CreateNoteRequest,
  ComprehensibilityRequest,
  ComprehensibilityEvent,
  NoteTypeIssue,
  PlatformResponse,
} from 'shared';
import { verifyNoteAt } from '../noteVerification';
import { API_BASE, fetchJson, paidRequest, streamSSE, throwHttpError } from './core';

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
  /** Note creation may spend server-side (mcCloze distractors, card audio), so it is a paid request. */
  createNote: (note: CreateNoteRequest) =>
    paidRequest(
      (async () => {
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
        return resp.json() as Promise<{ noteId: number; modelName: string }>;
      })()
    ),
  verifyNote: (id: number, signal?: AbortSignal) =>
    verifyNoteAt(`${API_BASE}/anki/notes/${id}`, signal),
  getStatus: () => fetchJson<{ connected: boolean }>('/anki/status').then((r) => r.connected),
  getPlatform: () => fetchJson<PlatformResponse>('/platform').then((r) => r.platform),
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
    paidRequest(
      fetchJson<{ merged: string }>('/anki/merge-templates', {
        method: 'POST',
        body: JSON.stringify({ current, proposed }),
      })
    ),
};

// Language API
export const languageApi = {
  getLanguages: () =>
    fetchJson<{
      languages: Array<{ code: string; name: string; nativeName: string; script?: string }>;
    }>('/anki/languages').then((r) => r.languages),
};
