import { useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import { FileText, FileUp, Presentation, UploadCloud, X } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { api } from '@/services/api';
import type { StudyDocument } from '@/types/api';
import { errorMessage, formatBytes, validateUploadFile } from '@/utils/materials';

interface DocumentUploaderProps {
  onUploaded: (document: StudyDocument) => void;
}

const ACCEPT = '.pdf,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation';

export function DocumentUploader({ onUploaded }: DocumentUploaderProps) {
  const { session } = useAuth();
  const token = session?.access_token ?? null;
  const toast = useToast();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);

  const pickFile = (candidate: File | undefined | null) => {
    if (!candidate) return;
    const problem = validateUploadFile(candidate);
    if (problem) {
      setError(problem);
      setFile(null);
      return;
    }
    setError(null);
    setProgress(0);
    setFile(candidate);
  };

  const handleInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0]);
    // Allow picking the same file again after removing it.
    event.target.value = '';
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    if (uploading) return;
    pickFile(event.dataTransfer.files?.[0]);
  };

  const handleUpload = async () => {
    if (!file || !token || uploading) return;
    setUploading(true);
    setProgress(0);
    setError(null);
    try {
      const document = await api.uploadDocument(token, file, {
        onProgress: (percent) => setProgress(percent),
      });
      setFile(null);
      setProgress(0);
      toast.success('Document uploaded', `${document.filename} is being prepared for study.`);
      onUploaded(document);
    } catch (uploadError) {
      if (uploadError instanceof DOMException && uploadError.name === 'AbortError') return;
      const message = errorMessage(uploadError, 'The upload failed. Please try again.');
      setError(message);
      toast.error('Upload failed', message);
    } finally {
      setUploading(false);
    }
  };

  const isPdf = file?.name.toLowerCase().endsWith('.pdf');
  const FileIcon = isPdf ? FileText : Presentation;

  return (
    <section aria-labelledby="upload-heading" className="surface-card p-5 sm:p-6">
      <div className="mb-4">
        <h2 id="upload-heading" className="text-base font-semibold text-fg">
          Add study material
        </h2>
        <p className="mt-0.5 text-sm text-muted">
          Upload a text-based PDF or PowerPoint (.pptx) file to extract, summarise and
          practise from your own notes.
        </p>
      </div>

      <div
        onDragOver={(event) => {
          event.preventDefault();
          if (!uploading) setDragActive(true);
        }}
        onDragLeave={(event) => {
          if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
          setDragActive(false);
        }}
        onDrop={handleDrop}
        data-testid="upload-dropzone"
        className={[
          'flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-4 py-7 text-center transition-colors',
          dragActive
            ? 'border-primary bg-primary/5'
            : 'border-border bg-surface/50 hover:border-primary/40',
        ].join(' ')}
      >
        <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
          <UploadCloud className="h-5 w-5" aria-hidden="true" />
        </span>
        <p className="text-sm font-medium text-fg">
          {dragActive ? 'Drop your file to select it' : 'Drag and drop a PDF or PPTX here'}
        </p>
        <p className="mt-1 text-xs text-muted">or choose a file from your device</p>

        <input
          ref={inputRef}
          id="document-file-input"
          type="file"
          accept={ACCEPT}
          onChange={handleInputChange}
          disabled={uploading}
          className="sr-only"
          aria-label="Choose a PDF or PPTX file"
        />
        <Button
          type="button"
          variant="secondary"
          size="sm"
          className="mt-4"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
          leftIcon={<FileUp className="h-4 w-4" aria-hidden="true" />}
        >
          Choose file
        </Button>
        <p className="mt-3 text-[11px] text-muted">
          PDF &amp; PPTX only · up to 25 MB · legacy .ppt files are not supported · scanned
          PDFs without a text layer are not supported (no OCR)
        </p>
      </div>

      {file && (
        <div className="mt-4 rounded-xl border border-border bg-card p-3.5">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <FileIcon className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-fg">{file.name}</p>
              <p className="mt-0.5 text-xs text-muted">
                {isPdf ? 'PDF document' : 'PowerPoint presentation'} · {formatBytes(file.size)}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setFile(null);
                setError(null);
                setProgress(0);
              }}
              disabled={uploading}
              aria-label="Remove selected file"
              className="rounded-lg p-1.5 text-muted transition-colors hover:bg-surface hover:text-fg disabled:cursor-not-allowed disabled:opacity-50"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {uploading && (
            <div className="mt-3">
              <div
                role="progressbar"
                aria-label="Upload progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={progress}
                className="h-2 w-full overflow-hidden rounded-full bg-surface"
              >
                <div
                  className="h-full rounded-full bg-primary transition-[width] duration-200"
                  style={{ width: `${progress}%` }}
                />
              </div>
              <p className="mt-1.5 text-xs text-muted" role="status">
                {progress >= 100 ? 'Processing upload…' : `Uploading… ${progress}%`}
              </p>
            </div>
          )}

          <div className="mt-3 flex justify-end">
            <Button
              type="button"
              onClick={() => void handleUpload()}
              disabled={!token || uploading}
              loading={uploading}
              leftIcon={!uploading ? <UploadCloud className="h-4 w-4" aria-hidden="true" /> : undefined}
            >
              {uploading ? 'Uploading…' : 'Upload document'}
            </Button>
          </div>
        </div>
      )}

      {error && (
        <p
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-xl border border-error/30 bg-error/5 px-3.5 py-2.5 text-sm text-error"
        >
          {error}
        </p>
      )}
    </section>
  );
}
