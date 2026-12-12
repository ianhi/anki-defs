import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ankiApi, languageApi } from '@/lib/api/anki';
import { isUnauthorizedError } from '@/lib/api/core';
import type { CreateNoteRequest, Platform } from 'shared';

export function useAnkiStatus() {
  return useQuery({
    queryKey: ['anki', 'status'],
    queryFn: ankiApi.getStatus,
    refetchInterval: (query) => (isUnauthorizedError(query.state.error) ? false : 10000),
    retry: (count, err) => !isUnauthorizedError(err) && count < 1, // a 401 never fixes itself
  });
}

/** The backend serving this client, fixed for the session; undefined until it answers. */
export function usePlatform(): Platform | undefined {
  return useQuery({
    queryKey: ['platform'],
    queryFn: ankiApi.getPlatform,
    staleTime: Infinity,
    retry: false,
  }).data;
}

/** How to get Anki connected on [platform]: AnkiDroid on the phone, AnkiConnect on a computer. */
export function ankiConnectionHint(platform: Platform | undefined): string {
  return platform === 'android'
    ? 'AnkiDroid must be installed and Defs allowed to use it (Android asks when Defs starts; after a refusal, allow it in Android settings, Permissions).'
    : 'Anki Desktop must be running with AnkiConnect installed.';
}

/** True when the server answered 401: the device is unauthorized, not Anki disconnected. */
export function useAuthDenied() {
  return isUnauthorizedError(useAnkiStatus().error);
}

export function useDecks() {
  return useQuery({
    queryKey: ['anki', 'decks'],
    queryFn: ankiApi.getDecks,
  });
}

export function useCreateNote() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (note: CreateNoteRequest) => ankiApi.createNote(note),
    onSuccess: () => {
      // Invalidate search queries to reflect new card
      queryClient.invalidateQueries({ queryKey: ['anki', 'notes', 'search'] });
    },
  });
}

export function useAnkiSync() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => ankiApi.sync(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['anki'] });
    },
  });
}

export function useLanguages() {
  return useQuery({
    queryKey: ['languages'],
    queryFn: languageApi.getLanguages,
    staleTime: Infinity, // Language list doesn't change at runtime
  });
}

export function useNoteTypeHealth() {
  const { data: connected } = useAnkiStatus();

  return useQuery({
    queryKey: ['anki', 'health'],
    queryFn: ankiApi.checkHealth,
    enabled: !!connected,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useUpdateTemplates() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (args: {
      modelName: string;
      templates?: Record<string, { front: string; back: string }>;
      css?: string;
    }) => ankiApi.updateTemplates(args.modelName, args.templates, args.css),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['anki', 'health'] });
    },
  });
}
