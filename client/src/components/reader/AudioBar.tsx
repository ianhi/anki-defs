import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Mic, Pause, Play, Square, Trash2, Upload } from 'lucide-react';
import { RECORDING_LABEL_MAX_CHARS } from 'shared';
import type { Recording, RecordingKind, Text, TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { cn, errorMessage } from '@/lib/utils';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { useLeaveWarning } from '@/lib/leaveGuard';
import { textCache } from './openText';
import { usePlatform } from '@/hooks/useAnki';
import { OpenAndroidSettingsButton } from '../OpenAndroidSettingsButton';

type UploadKind = Exclude<RecordingKind, 'tts'>;

const KIND_LABELS: Record<RecordingKind, string> = {
  self: 'Me',
  native: 'Native speaker',
  upload: 'Audio file',
  tts: 'AI voice',
};

const clock = (ms: number) => {
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** The recorder's container: WebM/Opus where supported, else MP4 (Safari). */
function recorderMime(): string | undefined {
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find((m) =>
    MediaRecorder.isTypeSupported(m)
  );
}

/** The mic is there only in a secure context (HTTPS or localhost) with MediaRecorder. */
const CAN_RECORD =
  typeof navigator !== 'undefined' &&
  !!navigator.mediaDevices?.getUserMedia &&
  typeof MediaRecorder !== 'undefined';

/** A clip's name: its label, else its kind. */
const nameOf = (rec: Recording) => rec.label || KIND_LABELS[rec.kind];

/** An audio file's length, read locally (0 when the browser cannot tell). */
function durationOf(blob: Blob): Promise<number> {
  return new Promise((resolve) => {
    const audio = new Audio();
    const url = URL.createObjectURL(blob);
    const done = (ms: number) => {
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(ms) ? ms : 0);
    };
    audio.onloadedmetadata = () => done(audio.duration * 1000);
    audio.onerror = () => done(0);
    audio.src = url;
  });
}

interface Draft {
  blob: Blob;
  durationMs: number;
  kind: UploadKind;
  label: string;
  /** The pages (indexes) the clip covers: from the page it was started on to `toIndex`. */
  fromIndex: number;
  toIndex: number;
}

/**
 * Audio for the page shown: the clips that cover it, Record (the phone's mic) and Upload. All
 * free and local to this server. A clip covers the pages chosen when it is saved, never pages
 * added later; for a clip of several pages, "Starts here" marks where this page begins.
 */
export function AudioBar({ text, page }: { text: Text; page: TextPage }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A refused microphone: on Android the way back is the app's settings screen.
  const [micDenied, setMicDenied] = useState(false);
  const platform = usePlatform();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [recordingSince, setRecordingSince] = useState<number | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const uploadRef = useRef<HTMLInputElement>(null);

  const pageIndex = text.pages.findIndex((p) => p.id === page.id);
  const covering = text.recordings.filter((r) => r.segments.some((s) => s.pageId === page.id));
  const unlinked = text.recordings.filter((r) => r.segments.length === 0);

  // A recording keeps going while pages turn (a speaker reads on); leaving the Text with one
  // running or unsaved asks first, and the mic is released when the screen goes away.
  useLeaveWarning(recordingSince !== null || draft ? 'Leave without saving the recording?' : null);
  useEffect(
    () => () => {
      const rec = recorderRef.current;
      if (rec && rec.state !== 'inactive') {
        rec.ondataavailable = null;
        rec.onstop = null;
        rec.stop();
      }
      rec?.stream.getTracks().forEach((t) => t.stop());
    },
    []
  );
  // The page shown when the recording stops is its default last page.
  const pageIndexRef = useRef(pageIndex);
  pageIndexRef.current = pageIndex;
  const fail = (err: unknown) => setError(errorMessage(err));

  const startRecording = async () => {
    setError(null);
    setMicDenied(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = recorderMime();
      const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks: Blob[] = [];
      const started = Date.now();
      const fromIndex = pageIndex;
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecordingSince(null);
        const blob = new Blob(chunks, { type: rec.mimeType });
        setDraft({
          blob,
          durationMs: Date.now() - started,
          kind: 'self',
          label: '',
          fromIndex,
          toIndex: Math.max(fromIndex, pageIndexRef.current),
        });
        setOpen(true);
      };
      recorderRef.current = rec;
      rec.start();
      setRecordingSince(started);
    } catch (err) {
      setMicDenied(err instanceof DOMException && err.name === 'NotAllowedError');
      fail(err);
    }
  };

  const onUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setError(null);
    setMicDenied(false);
    const label = file.name.replace(/\.[^.]+$/, '');
    const durationMs = await durationOf(file);
    setDraft({
      blob: file,
      durationMs,
      kind: 'upload',
      label,
      fromIndex: pageIndex,
      toIndex: pageIndex,
    });
  };

  const save = async () => {
    if (!draft) return;
    try {
      const pageIds = text.pages.slice(draft.fromIndex, draft.toIndex + 1).map((p) => p.id);
      const recording = await textsApi.addRecording(text.id, draft.blob, {
        kind: draft.kind,
        label: draft.label.trim() || undefined,
        durationMs: draft.durationMs,
        pageIds,
      });
      textCache.recording(queryClient, text.id, recording);
      setDraft(null);
    } catch (err) {
      fail(err);
    }
  };

  const relink = (rec: Recording, segments: Array<{ pageId: string; startMs: number | null }>) =>
    textsApi
      .updateRecording(text.id, rec.id, { segments })
      .then((r) => textCache.recording(queryClient, text.id, r))
      .catch(fail);

  const remove = (rec: Recording) => {
    if (!window.confirm(`Delete the recording “${nameOf(rec)}”?`)) return;
    textsApi
      .deleteRecording(text.id, rec.id)
      .then(() => textCache.removeRecording(queryClient, text.id, rec.id))
      .catch(fail);
  };

  const count = covering.length;
  return (
    <div className="rounded-md border border-border">
      <button
        type="button"
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        <Mic className="h-4 w-4 text-muted-foreground" />
        Audio{count > 0 ? ` (${count})` : ''}
        {recordingSince !== null && <RecordingClock since={recordingSince} />}
      </button>
      {open && (
        <div className="space-y-2 border-t border-border p-3">
          {covering.map((rec) => (
            <Clip
              key={rec.id}
              text={text}
              rec={rec}
              page={page}
              onMark={(startMs) =>
                relink(
                  rec,
                  rec.segments.map((s) => ({
                    pageId: s.pageId,
                    startMs: s.pageId === page.id ? startMs : s.startMs,
                  }))
                )
              }
              onUnlink={() =>
                relink(
                  rec,
                  rec.segments.filter((s) => s.pageId !== page.id)
                )
              }
              onDelete={() => remove(rec)}
            />
          ))}
          {unlinked.map((rec) => (
            <div key={rec.id} className="flex items-center gap-2 text-sm">
              <span className="flex-1 truncate text-muted-foreground">
                {nameOf(rec)} · not linked
              </span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void relink(rec, [{ pageId: page.id, startMs: null }])}
              >
                Link to page {pageIndex + 1}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                aria-label="Delete recording"
                onClick={() => remove(rec)}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          ))}
          {draft ? (
            <DraftForm
              draft={draft}
              pageCount={text.pages.length}
              onChange={setDraft}
              onSave={() => void save()}
              onCancel={() => setDraft(null)}
            />
          ) : (
            <div className="flex flex-wrap gap-2">
              {recordingSince !== null ? (
                <Button size="sm" variant="destructive" onClick={() => recorderRef.current?.stop()}>
                  <Square className="mr-2 h-4 w-4" />
                  Stop
                </Button>
              ) : (
                <Button
                  size="sm"
                  disabled={!CAN_RECORD}
                  title={CAN_RECORD ? undefined : 'Recording needs HTTPS'}
                  onClick={() => void startRecording()}
                >
                  <Mic className="mr-2 h-4 w-4" />
                  Record
                </Button>
              )}
              <input
                ref={uploadRef}
                type="file"
                accept="audio/*"
                className="hidden"
                onChange={(e) => void onUpload(e)}
              />
              <Button
                size="sm"
                variant="outline"
                disabled={recordingSince !== null}
                onClick={() => uploadRef.current?.click()}
              >
                <Upload className="mr-2 h-4 w-4" />
                Upload
              </Button>
              {!CAN_RECORD && (
                <span className="self-center text-xs text-muted-foreground">Mic needs HTTPS</span>
              )}
            </div>
          )}
          <p className="min-h-4 text-xs text-destructive" role={error ? 'alert' : undefined}>
            {error ?? ''}
          </p>
          {micDenied && platform === 'android' && <OpenAndroidSettingsButton />}
        </div>
      )}
    </div>
  );
}

function Clip({
  text,
  rec,
  page,
  onMark,
  onUnlink,
  onDelete,
}: {
  text: Text;
  rec: Recording;
  page: TextPage;
  onMark: (startMs: number) => void;
  onUnlink: () => void;
  onDelete: () => void;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const position = rec.segments.findIndex((s) => s.pageId === page.id);
  const segment = rec.segments[position];
  const multi = rec.segments.length > 1;
  const stale = segment !== undefined && segment.pageRevision < page.revision;

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!audio.paused) {
      audio.pause();
      return;
    }
    // Starting fresh on a page with a start mark jumps to it.
    if (segment?.startMs != null && (audio.currentTime === 0 || audio.ended)) {
      audio.currentTime = segment.startMs / 1000;
    }
    void audio.play();
  };

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2 text-sm">
        <Button
          size="sm"
          variant="outline"
          aria-label={playing ? 'Pause' : 'Play'}
          onClick={toggle}
        >
          {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </Button>
        <span className="min-w-0 flex-1 truncate">
          {nameOf(rec)}
          <span className="text-muted-foreground">
            {' · '}
            {rec.label ? `${KIND_LABELS[rec.kind]} · ` : ''}
            {clock(rec.durationMs)}
            {multi && ` · page ${position + 1} of ${rec.segments.length}`}
          </span>
        </span>
        {multi && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => onMark(Math.round((audioRef.current?.currentTime ?? 0) * 1000))}
          >
            Starts here
          </Button>
        )}
        <Button size="sm" variant="ghost" aria-label="Delete recording" onClick={onDelete}>
          <Trash2 className="h-4 w-4" />
        </Button>
      </div>
      <p className={cn('text-xs text-muted-foreground', !stale && !multi && 'hidden')}>
        {stale && 'Recorded before the page was edited · '}
        {multi && (
          <button type="button" className="underline" onClick={onUnlink}>
            Not this page
          </button>
        )}
      </p>
      <audio
        ref={audioRef}
        src={textsApi.recordingUrl(text.id, rec.id)}
        preload="none"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
    </div>
  );
}

function DraftForm({
  draft,
  pageCount,
  onChange,
  onSave,
  onCancel,
}: {
  draft: Draft;
  pageCount: number;
  onChange: (d: Draft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const { fromIndex } = draft;
  const kinds: UploadKind[] =
    draft.kind === 'upload' ? ['upload', 'native', 'self'] : ['self', 'native'];
  return (
    <div className="space-y-2 rounded-md bg-muted/40 p-2 text-sm">
      <div className="flex flex-wrap gap-1">
        {kinds.map((k) => (
          <Button
            key={k}
            size="sm"
            variant={draft.kind === k ? 'default' : 'outline'}
            onClick={() => onChange({ ...draft, kind: k })}
          >
            {KIND_LABELS[k]}
          </Button>
        ))}
      </div>
      <Input
        value={draft.label}
        onChange={(e) => onChange({ ...draft, label: e.target.value })}
        placeholder={`Name (${KIND_LABELS[draft.kind]})`}
        maxLength={RECORDING_LABEL_MAX_CHARS}
      />
      <label className="flex items-center gap-2">
        Pages {fromIndex + 1} to
        <Select
          value={draft.toIndex}
          onChange={(e) => onChange({ ...draft, toIndex: Number(e.target.value) })}
          className="w-20"
        >
          {Array.from({ length: pageCount - fromIndex }, (_, i) => fromIndex + i).map((i) => (
            <option key={i} value={i}>
              {i + 1}
            </option>
          ))}
        </Select>
        <span className="text-muted-foreground">· {clock(draft.durationMs)}</span>
      </label>
      <div className="flex gap-2">
        <Button size="sm" onClick={onSave}>
          Save
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Discard
        </Button>
      </div>
    </div>
  );
}

/** The running recording's length; ticks on its own, so the clips above do not re-render. */
function RecordingClock({ since }: { since: number }) {
  const [now, setNow] = useState(since);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);
  return <span className="ml-auto text-xs text-destructive">● {clock(now - since)}</span>;
}
