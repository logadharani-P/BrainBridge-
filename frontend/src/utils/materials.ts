import { ApiError } from '@/services/api';
import type {
  DocumentFileType,
  DocumentStatus,
  Language,
  QuestionType,
  SummaryType,
} from '@/types/api';

export const MAX_UPLOAD_MB = 25;

export const SUMMARY_TYPE_LABELS: Record<SummaryType, string> = {
  short: 'Short summary',
  detailed: 'Detailed summary',
  section: 'Section summary',
  key_points: 'Key points',
  definitions: 'Definitions',
  revision_notes: 'Revision notes',
};

export const QUESTION_TYPE_LABELS: Record<QuestionType, string> = {
  mcq: 'Multiple choice (MCQ)',
  short_answer: 'Short answer',
  conceptual: 'Conceptual',
  revision: 'Revision',
};

export const LANGUAGE_LABELS: Record<Language, string> = {
  en: 'English',
  ta: 'தமிழ் (Tamil)',
};

const STATUS_LABELS: Record<DocumentStatus, string> = {
  uploaded: 'Uploaded',
  queued: 'Queued',
  extracting: 'Extracting text',
  chunking: 'Chunking',
  embedding: 'Creating embeddings',
  ready: 'Ready',
  failed: 'Failed',
  deleting: 'Deleting',
};

export function statusLabel(status: DocumentStatus): string {
  return STATUS_LABELS[status] ?? status;
}

export function isProcessingStatus(status: DocumentStatus): boolean {
  return (
    status === 'uploaded' ||
    status === 'queued' ||
    status === 'extracting' ||
    status === 'chunking' ||
    status === 'embedding'
  );
}

export function statusTone(
  status: DocumentStatus,
): 'success' | 'danger' | 'warning' | 'neutral' {
  if (status === 'ready') return 'success';
  if (status === 'failed') return 'danger';
  if (status === 'deleting') return 'neutral';
  return 'warning';
}

/** The ordered processing stages shown while a document is being prepared. */
export const PROCESSING_STAGES: { key: DocumentStatus; label: string }[] = [
  { key: 'uploaded', label: 'Uploaded' },
  { key: 'extracting', label: 'Extracting text' },
  { key: 'chunking', label: 'Chunking' },
  { key: 'embedding', label: 'Creating embeddings' },
  { key: 'ready', label: 'Ready' },
];

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

/** Build a citation-style label such as `[biology.pdf, Page 12]`. */
export function citationLabel(
  documentName: string,
  fileType: DocumentFileType,
  pageNumber: number | null,
  slideNumber: number | null,
): string {
  if (fileType === 'pptx' && slideNumber != null) {
    return `[${documentName}, Slide ${slideNumber}]`;
  }
  if (pageNumber != null) return `[${documentName}, Page ${pageNumber}]`;
  if (slideNumber != null) return `[${documentName}, Slide ${slideNumber}]`;
  return `[${documentName}]`;
}

/** Human-readable source location without brackets: `Page 12` or `Slide 8`. */
export function sourceLocation(
  fileType: DocumentFileType | null,
  pageNumber: number | null,
  slideNumber: number | null,
): string | null {
  if (fileType === 'pptx' && slideNumber != null) return `Slide ${slideNumber}`;
  if (pageNumber != null) return `Page ${pageNumber}`;
  if (slideNumber != null) return `Slide ${slideNumber}`;
  return null;
}

export function errorMessage(error: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

export function validateUploadFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!name.endsWith('.pdf') && !name.endsWith('.pptx')) {
    return 'Only PDF (.pdf) and PowerPoint (.pptx) files are supported.';
  }
  if (file.size === 0) return 'This file is empty.';
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `This file is larger than the ${MAX_UPLOAD_MB} MB upload limit.`;
  }
  return null;
}
