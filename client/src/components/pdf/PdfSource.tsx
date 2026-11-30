import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from '@/lib/router';
import { textQueryKey, textsApi } from '@/lib/api/texts';
import { Button } from '../ui/Button';
import { showText } from '../reader/openText';
import { usePdfSource } from '../reader/sourceStore';
import { PdfUploadStep } from './PdfUploadStep';
import { PdfChapterStep } from './PdfChapterStep';

/**
 * `/reader/pdf`: pick a PDF (it becomes a Text), then read it from where it was left or
 * from a chapter's first page, or make cards from chapters. Nothing here is paid.
 */
export function PdfSource() {
  const pdf = usePdfSource((s) => s.pdf);
  const navigate = useRouter((s) => s.navigate);
  const queryClient = useQueryClient();
  const { data: text } = useQuery({
    queryKey: textQueryKey(pdf?.textId ?? ''),
    queryFn: () => textsApi.get(pdf?.textId ?? ''),
    enabled: !!pdf,
    staleTime: Infinity,
  });

  if (!pdf) return <PdfUploadStep />;

  const readPages = text?.pages.filter((p) => p.content !== null).length ?? 0;
  const hasChapters = pdf.textLayer && pdf.outline.chapters.length > 0;

  return (
    <div className="space-y-3">
      <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
        <span className="min-w-0 truncate text-sm font-medium">{pdf.name}</span>
        <Button variant="ghost" size="sm" onClick={() => usePdfSource.getState().clear()}>
          Change PDF
        </Button>
      </div>
      <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
        <span className="min-h-5 text-xs text-muted-foreground">
          {text ? `${readPages}/${pdf.numPages} pages read` : ''}
        </span>
        <Button size="sm" disabled={!text} onClick={() => text && showText(queryClient, text)}>
          Read
        </Button>
      </div>
      {hasChapters && (
        <PdfChapterStep
          outline={pdf.outline}
          onRead={(chapterId) => {
            const chapter = pdf.outline.chapters.find((c) => c.id === chapterId);
            const start = chapter && text?.pages[chapter.pageStart - 1];
            if (text && start) showText(queryClient, text, start.id);
          }}
          onCards={(ids) => {
            usePdfSource.getState().setChapterIds(ids);
            navigate('/reader/pdf/cards');
          }}
        />
      )}
    </div>
  );
}
