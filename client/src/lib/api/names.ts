import type { SetNameRequest, SetNameResponse } from 'shared';
import { fetchJson } from './core';

export const namesApi = {
  /** Free (no AI call): mark or unmark a passage word as a name, for the deck's language. */
  set: (body: SetNameRequest) =>
    fetchJson<SetNameResponse>('/reader/names', { method: 'PUT', body: JSON.stringify(body) }),
};
