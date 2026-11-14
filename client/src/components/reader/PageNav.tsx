import { Button } from '../ui/Button';

interface PageNavProps {
  /** Current page, 0-based. */
  page: number;
  pageCount: number;
  onGo: (page: number) => void;
}

/** Previous/Next over a Text's pages (shown when there is more than one). Free: moving only
 *  changes the page shown. */
export function PageNav({ page, pageCount, onGo }: PageNavProps) {
  return (
    <div className="flex items-center justify-between gap-2">
      <Button variant="outline" size="sm" disabled={page <= 0} onClick={() => onGo(page - 1)}>
        Previous
      </Button>
      <span className="text-xs text-muted-foreground">
        Page {page + 1} of {pageCount}
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={page >= pageCount - 1}
        onClick={() => onGo(page + 1)}
      >
        Next
      </Button>
    </div>
  );
}
