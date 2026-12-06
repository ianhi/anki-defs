import type {
  PdfExtractEvent,
  PdfScoutRequest,
  PdfScoutResponse,
  PdfExtractRequest,
  PlannedCallsResponse,
} from 'shared';
import { fetchJson, paidRequest, streamSSE } from './core';

// PDF API
export const pdfApi = {
  scout: (req: PdfScoutRequest, signal?: AbortSignal) =>
    paidRequest(
      fetchJson<PdfScoutResponse>('/pdf/scout', {
        method: 'POST',
        body: JSON.stringify(req),
        signal,
      })
    ),

  extract: (req: PdfExtractRequest, signal?: AbortSignal) =>
    streamSSE<PdfExtractEvent>('/pdf/extract', req, signal),

  /** AI calls extracting this section will make (no AI call itself). */
  estimateExtract: (req: PdfExtractRequest, signal?: AbortSignal) =>
    fetchJson<PlannedCallsResponse>('/pdf/extract', {
      method: 'POST',
      body: JSON.stringify({ ...req, estimateOnly: true }),
      signal,
    }),
};
