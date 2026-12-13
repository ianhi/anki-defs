import { Files } from 'lucide-react';
import { Button } from '../ui/Button';

interface PageNavProps {
  /** Current page, 0-based. */
  page: number;
  pageCount: number;
  onGo: (page: number) => void;
  /** Opens the Pages sheet (a Text whose pages can be added). */
  onPages?: () => void;
}

/** Previous/Next over a Text's pages, and the Pages sheet. Free: moving only changes the page
 *  shown. */
export function PageNav({ page, pageCount, onGo, onPages }: PageNavProps) {
  const label = `Page ${page + 1} of ${pageCount}`;
  return (
    <div className="flex items-center justify-between gap-2">
      <Button variant="outline" size="sm" disabled={page <= 0} onClick={() => onGo(page - 1)}>
        Previous
      </Button>
      {onPages ? (
        <Button variant="outline" size="sm" onClick={onPages}>
          <Files className="mr-2 h-4 w-4" />
          {label}
        </Button>
      ) : (
        <span className="text-xs text-muted-foreground">{label}</span>
      )}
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
