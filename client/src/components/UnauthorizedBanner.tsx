import { useAuthDenied } from '@/hooks/useAnki';
import { AlertBanner } from './AlertBanner';

/** Persistent alert when the server rejects this device (HTTP 401: no/invalid API token). */
export function UnauthorizedBanner() {
  if (!useAuthDenied()) return null;
  return (
    <AlertBanner tone="critical" title="This device isn't authorized">
      <p className="opacity-90">
        The server refused requests from this address, so decks and Anki status cannot be loaded.
        Open the app on the server computer (localhost) or connect via Tailscale. Other clients must
        send the API token as an Authorization: Bearer header; it is shown in Settings when viewed
        from the server computer.
      </p>
    </AlertBanner>
  );
}
