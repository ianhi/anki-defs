/**
 * The Android app's free on-device voice. The WebView has no `speechSynthesis`; the app
 * injects a message channel (named in `shared/data/android-host.json`) into our own origin
 * only, and its host speaks with Android's TextToSpeech. Elsewhere the channel is absent.
 *
 * Messages: `{op: 'speak', id, text, lang}` and `{op: 'stop'}`; each speak is answered once
 * with `{id, event: 'ended' | 'interrupted' | 'error', message?}`.
 */

import androidHost from '../../../shared/data/android-host.json' with { type: 'json' };

export type SpeechOutcome = 'ended' | 'interrupted';

interface HostChannel {
  postMessage(message: string): void;
  addEventListener(type: 'message', listener: (event: MessageEvent<string>) => void): void;
}

interface HostReply {
  id: string;
  event: 'ended' | 'interrupted' | 'error';
  message?: string;
}

function channel(): HostChannel | undefined {
  return (window as unknown as Record<string, HostChannel | undefined>)[androidHost.speechBridge];
}

const pending = new Map<
  string,
  { resolve: (o: SpeechOutcome) => void; reject: (e: Error) => void }
>();
let nextId = 0;
// Ids are unique across page loads, so a late answer for a speak of an earlier page matches nothing.
const pageId = Math.random().toString(36).slice(2);
let listening = false;

function listen(host: HostChannel): void {
  if (listening) return;
  listening = true;
  host.addEventListener('message', (event) => {
    let reply: HostReply;
    try {
      reply = JSON.parse(event.data) as HostReply;
    } catch {
      return;
    }
    const waiter = pending.get(reply.id);
    if (!waiter) return;
    pending.delete(reply.id);
    if (reply.event === 'error')
      waiter.reject(new Error(reply.message ?? 'The phone voice failed.'));
    else waiter.resolve(reply.event);
  });
}

/** Whether the Android app's phone voice is reachable from this page. */
export function hasPhoneSpeech(): boolean {
  return channel() !== undefined;
}

/** Speaks with the phone voice; settles when it ends, is interrupted, or fails (rejects). */
export function phoneSpeak(text: string, lang: string): Promise<SpeechOutcome> {
  const host = channel();
  if (!host) return Promise.reject(new Error('No phone voice in this app.'));
  listen(host);
  const id = `${pageId}-${++nextId}`;
  const done = new Promise<SpeechOutcome>((resolve, reject) =>
    pending.set(id, { resolve, reject })
  );
  host.postMessage(JSON.stringify({ op: 'speak', id, text, lang }));
  return done;
}

/** Stops the phone voice; the speak it interrupts resolves 'interrupted'. */
export function phoneStop(): void {
  channel()?.postMessage(JSON.stringify({ op: 'stop' }));
}
