import { Button } from '../ui/Button';
import { Camera, Upload, ImageIcon, Loader2 } from 'lucide-react';
import { usePhotoPicker } from './usePhotoPicker';

interface UploadStepProps {
  onImage: (blob: Blob) => void;
  onError?: (msg: string) => void;
}

export function UploadStep({ onImage, onError }: UploadStepProps) {
  const {
    input,
    takePhoto,
    pickPhotos,
    handleDrop,
    handleDragOver,
    handleDragLeave,
    isDragging,
    preparing,
  } = usePhotoPicker(onImage, onError);

  return (
    <div
      className={`flex flex-col items-center justify-center gap-4 py-12 px-4 transition-colors ${
        isDragging ? 'bg-primary/10' : ''
      }`}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      {preparing > 0 ? (
        <div className="flex flex-col items-center gap-3 py-8 px-4" role="status">
          <Loader2 className="h-10 w-10 animate-spin text-muted-foreground" />
          <p className="text-muted-foreground text-sm">Preparing photo…</p>
          {input}
        </div>
      ) : isDragging ? (
        <div className="flex flex-col items-center gap-3 py-8 px-4 border-2 border-dashed border-primary rounded-lg">
          <Upload className="h-12 w-12 text-primary" />
          <p className="text-primary font-medium text-sm">Drop image here</p>
        </div>
      ) : (
        <>
          <ImageIcon className="h-16 w-16 text-muted-foreground" />
          <p className="text-muted-foreground text-sm text-center max-w-xs">Photos of pages</p>
          {input}
          <div className="flex gap-3">
            <Button variant="outline" onClick={pickPhotos}>
              <Upload className="h-4 w-4 mr-2" />
              Upload
            </Button>
            <Button onClick={takePhoto}>
              <Camera className="h-4 w-4 mr-2" />
              Take photo
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">or paste from clipboard (Ctrl+V)</p>
        </>
      )}
    </div>
  );
}
