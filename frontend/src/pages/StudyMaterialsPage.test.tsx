import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { StudyMaterialsPage } from '@/pages/StudyMaterialsPage';
import type {
  DocumentStatusResponse,
  Flashcard,
  PracticeQuestion,
  PracticeSubmitResponse,
  Profile,
  StudyDocument,
  SummaryOut,
} from '@/types/api';

const apiMocks = vi.hoisted(() => ({
  getProfile: vi.fn(),
  listDocuments: vi.fn(),
  getDocument: vi.fn(),
  getDocumentStatus: vi.fn(),
  uploadDocument: vi.fn(),
  retryDocument: vi.fn(),
  deleteDocument: vi.fn(),
  generateSummary: vi.fn(),
  listSummaries: vi.fn(),
  regenerateSummary: vi.fn(),
  deleteSummary: vi.fn(),
  generateFlashcards: vi.fn(),
  listFlashcards: vi.fn(),
  deleteFlashcard: vi.fn(),
  generatePracticeQuestions: vi.fn(),
  listPracticeQuestions: vi.fn(),
  submitPracticeAnswers: vi.fn(),
}));

vi.mock('@/services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      ...apiMocks,
    },
  };
});

vi.mock('@/context/AuthContext', () => ({
  useAuth: () => ({
    configured: true,
    initializing: false,
    session: { access_token: 'test-token' },
    userId: 'user-1',
    userEmail: 'meera@example.edu',
  }),
}));

const profile: Profile = {
  id: 'profile-1',
  email: 'meera@example.edu',
  full_name: 'Meera Raman',
  academic_level: 'undergraduate',
  programme: 'Computer Science and Engineering',
  current_year: 2,
  current_semester: 4,
  preferred_language: 'en',
  learning_style: 'visual',
  onboarding_completed: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
  interests: [],
};

function makeDocument(overrides: Partial<StudyDocument> = {}): StudyDocument {
  return {
    id: 'doc-1',
    filename: 'notes.pdf',
    file_type: 'pdf',
    mime_type: 'application/pdf',
    file_size_bytes: 4096,
    status: 'ready',
    error_code: null,
    error_message: null,
    page_count: 12,
    slide_count: null,
    chunk_count: 30,
    embedding_model: 'gemini-embedding-001',
    embedding_dimension: 768,
    processed_at: '2026-12-20T10:01:00Z',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:01:00Z',
    ...overrides,
  };
}

function makeStatus(overrides: Partial<DocumentStatusResponse> = {}): DocumentStatusResponse {
  return {
    id: 'doc-1',
    status: 'ready',
    error_code: null,
    error_message: null,
    chunk_count: 30,
    page_count: 12,
    slide_count: null,
    processed_at: '2026-12-20T10:01:00Z',
    updated_at: '2026-12-20T10:01:00Z',
    ...overrides,
  };
}

function makeList(documents: StudyDocument[], total = documents.length) {
  return { items: documents, total, limit: 20, offset: 0 };
}

function makeSummary(overrides: Partial<SummaryOut> = {}): SummaryOut {
  return {
    id: 'summary-1',
    document_id: 'doc-1',
    summary_type: 'short',
    language: 'en',
    content: {
      title: 'Cell Biology',
      overview: 'Cells are the basic unit of life.',
      key_points: ['All living things are made of cells.'],
    },
    provider: 'gemini',
    model: 'gemini-2.5-flash',
    created_at: '2026-12-20T10:02:00Z',
    updated_at: '2026-12-20T10:02:00Z',
    ...overrides,
  };
}

function makeFlashcard(overrides: Partial<Flashcard> = {}): Flashcard {
  return {
    id: 'card-1',
    document_id: 'doc-1',
    question: 'What is mitosis?',
    answer: 'Cell division that produces two identical cells.',
    explanation: 'It is used for growth and repair.',
    topic: 'Cell division',
    page_number: 12,
    slide_number: null,
    language: 'en',
    created_at: '2026-12-20T10:02:00Z',
    ...overrides,
  };
}

function makeQuestion(overrides: Partial<PracticeQuestion> = {}): PracticeQuestion {
  return {
    id: 'q1',
    document_id: 'doc-1',
    question_type: 'mcq',
    question: 'Which organelle produces most of the cell ATP?',
    options: ['Nucleus', 'Mitochondria', 'Ribosome', 'Golgi apparatus'],
    difficulty: 'easy',
    topic: 'Cell organelles',
    page_number: 12,
    slide_number: null,
    language: 'en',
    created_at: '2026-12-20T10:02:00Z',
    ...overrides,
  };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={['/materials']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <StudyMaterialsPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

async function openReadyDocument(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Study notes.pdf' }));
  await screen.findByRole('tab', { name: /summary/i });
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getProfile.mockResolvedValue(profile);
  apiMocks.listDocuments.mockResolvedValue(makeList([]));
  apiMocks.getDocumentStatus.mockImplementation((_token: string, id: string) =>
    Promise.resolve(makeStatus({ id })),
  );
  apiMocks.listSummaries.mockResolvedValue({ items: [], total: 0 });
  apiMocks.listFlashcards.mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
  apiMocks.listPracticeQuestions.mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
});

describe('StudyMaterialsPage', () => {
  it('shows the empty library and uploads a validated file with real progress', async () => {
    const user = userEvent.setup();
    const uploaded = makeDocument({ status: 'queued', page_count: null, chunk_count: 0 });
    apiMocks.uploadDocument.mockResolvedValue(uploaded);

    renderPage();

    expect(await screen.findByText('No study materials yet')).toBeInTheDocument();
    expect(
      screen.getByText(/scanned\s+PDFs without a text layer are not supported/i),
    ).toBeInTheDocument();

    const file = new File(['%PDF-1.4 test'], 'notes.pdf', { type: 'application/pdf' });
    await user.upload(screen.getByLabelText(/choose a pdf or pptx file/i), file);
    expect(screen.getByText('notes.pdf')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /upload document/i }));

    await waitFor(() => {
      expect(apiMocks.uploadDocument).toHaveBeenCalledWith(
        'test-token',
        file,
        expect.objectContaining({ onProgress: expect.any(Function) }),
      );
    });

    expect(
      await screen.findByRole('heading', { name: 'notes.pdf' }),
    ).toBeInTheDocument();
    expect(await screen.findByRole('tab', { name: /summary/i })).toBeInTheDocument();
  });

  it('shows a failed document with its safe error and retries processing', async () => {
    const user = userEvent.setup();
    const failed = makeDocument({
      status: 'failed',
      error_code: 'document_no_text',
      error_message: 'No selectable text was found in this PDF. OCR is not supported.',
      chunk_count: 0,
    });
    apiMocks.listDocuments.mockResolvedValue(makeList([failed]));
    apiMocks.retryDocument.mockResolvedValue(makeDocument({ status: 'queued' }));

    renderPage();

    expect(await screen.findByText(/processing failed/i)).toBeInTheDocument();
    expect(screen.getByText(/OCR is not supported/i)).toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: 'Retry processing notes.pdf' }),
    );
    await waitFor(() => {
      expect(apiMocks.retryDocument).toHaveBeenCalledWith('test-token', 'doc-1');
    });
  });

  it('deletes a document only after confirmation and refreshes the list', async () => {
    const user = userEvent.setup();
    const document = makeDocument();
    apiMocks.listDocuments
      .mockResolvedValueOnce(makeList([document]))
      .mockResolvedValue(makeList([]));
    apiMocks.deleteDocument.mockResolvedValue(undefined);

    renderPage();

    await user.click(await screen.findByRole('button', { name: 'Delete notes.pdf' }));
    expect(
      screen.getByRole('alertdialog', { name: /confirm deleting notes\.pdf/i }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /confirm delete/i }));

    await waitFor(() => {
      expect(apiMocks.deleteDocument).toHaveBeenCalledWith('test-token', 'doc-1');
    });
    expect(await screen.findByText('No study materials yet')).toBeInTheDocument();
  });

  it('generates and displays a grounded short summary', async () => {
    const user = userEvent.setup();
    const summary = makeSummary();
    apiMocks.listDocuments.mockResolvedValue(makeList([makeDocument()]));
    apiMocks.listSummaries
      .mockResolvedValueOnce({ items: [], total: 0 })
      .mockResolvedValue({ items: [summary], total: 1 });
    apiMocks.generateSummary.mockResolvedValue({ summary, cached: false });

    renderPage();
    await openReadyDocument(user);

    expect(await screen.findByText(/no short summary in english yet/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /generate short summary/i }));

    await waitFor(() => {
      expect(apiMocks.generateSummary).toHaveBeenCalledWith('test-token', 'doc-1', {
        summary_type: 'short',
        language: 'en',
        regenerate: false,
      });
    });
    expect(
      await screen.findByText('Cells are the basic unit of life.'),
    ).toBeInTheDocument();
    expect(screen.getByText('All living things are made of cells.')).toBeInTheDocument();
  });

  it('studies flashcards one at a time and reveals answers only on request', async () => {
    const user = userEvent.setup();
    const cards = [
      makeFlashcard(),
      makeFlashcard({
        id: 'card-2',
        question: 'What is meiosis?',
        answer: 'Cell division that produces gametes.',
      }),
    ];
    apiMocks.listDocuments.mockResolvedValue(makeList([makeDocument()]));
    apiMocks.listFlashcards.mockResolvedValue({
      items: cards,
      total: 2,
      limit: 100,
      offset: 0,
    });

    renderPage();
    await openReadyDocument(user);
    await user.click(screen.getByRole('tab', { name: /flashcards/i }));

    expect(await screen.findByText('What is mitosis?')).toBeInTheDocument();
    expect(
      screen.queryByText('Cell division that produces two identical cells.'),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /show answer/i }));
    expect(
      screen.getByText('Cell division that produces two identical cells.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /next flashcard/i }));
    expect(screen.getByText('What is meiosis?')).toBeInTheDocument();
    expect(
      screen.queryByText('Cell division that produces gametes.'),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/card 2 of 2/i)).toBeInTheDocument();
  });

  it('submits practice answers and shows the real score with explanations', async () => {
    const user = userEvent.setup();
    const question = makeQuestion();
    const result: PracticeSubmitResponse = {
      total_submitted: 1,
      auto_graded_total: 1,
      auto_graded_correct: 1,
      self_review_total: 0,
      results: [
        {
          question_id: 'q1',
          question_type: 'mcq',
          submitted_answer: 'Mitochondria',
          is_correct: true,
          grading: 'auto',
          correct_answer: 'Mitochondria',
          explanation: 'Mitochondria carry out oxidative phosphorylation.',
        },
      ],
    };
    apiMocks.listDocuments.mockResolvedValue(makeList([makeDocument()]));
    apiMocks.listPracticeQuestions.mockResolvedValue({
      items: [question],
      total: 1,
      limit: 100,
      offset: 0,
    });
    apiMocks.submitPracticeAnswers.mockResolvedValue(result);

    renderPage();
    await openReadyDocument(user);
    await user.click(screen.getByRole('tab', { name: /practice questions/i }));

    expect(
      await screen.findByText('Which organelle produces most of the cell ATP?'),
    ).toBeInTheDocument();
    expect(
      screen.queryByText('Mitochondria carry out oxidative phosphorylation.'),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Mitochondria' }));
    await user.click(screen.getByRole('button', { name: /submit answers/i }));

    await waitFor(() => {
      expect(apiMocks.submitPracticeAnswers).toHaveBeenCalledWith('test-token', 'doc-1', [
        { question_id: 'q1', answer: 'Mitochondria' },
      ]);
    });
    expect(await screen.findByTestId('auto-score')).toHaveTextContent('1 / 1 correct');
    expect(
      screen.getByText('Mitochondria carry out oxidative phosphorylation.'),
    ).toBeInTheDocument();
  });
});
