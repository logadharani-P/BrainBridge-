export type AcademicLevel = 'undergraduate' | 'postgraduate' | 'diploma' | 'doctorate';
export type LearningStyle = 'visual' | 'auditory' | 'reading_writing' | 'kinesthetic' | 'mixed';
export type Language = 'en' | 'ta';
export type InterestCategory =
  | 'Programming'
  | 'Computer Science'
  | 'Mathematics'
  | 'Data Science'
  | 'Artificial Intelligence'
  | 'Business'
  | 'Communication Skills'
  | 'Science'
  | 'General Knowledge';

export interface Interest {
  id: string;
  category: InterestCategory;
  created_at: string;
}

export interface Profile {
  id: string;
  email: string | null;
  full_name: string | null;
  academic_level: AcademicLevel | null;
  programme: string | null;
  current_year: number | null;
  current_semester: number | null;
  preferred_language: Language;
  learning_style: LearningStyle | null;
  onboarding_completed: boolean;
  created_at: string;
  updated_at: string;
  interests: Interest[];
}

export interface DashboardMetrics {
  profile_completeness: number;
  interests_count: number;
  member_since_days: number;
}

export interface DashboardResponse {
  profile: Profile;
  metrics: DashboardMetrics;
}

export interface OnboardingPayload {
  full_name: string;
  academic_level: AcademicLevel;
  programme: string;
  current_year: number;
  current_semester: number;
  preferred_language: Language;
  learning_style: LearningStyle;
  interests: InterestCategory[];
}

export type ProfileUpdatePayload = Partial<
  Omit<OnboardingPayload, 'interests'>
>;

export interface HealthResponse {
  status: 'ok' | 'degraded';
  version: string;
  environment: string;
  database: 'connected' | 'unavailable';
  auth_configured: boolean;
  ai_configured: boolean;
}

export interface AIStatus {
  provider: string;
  model: string;
  configured: boolean;
  timeout_seconds: number;
}

export type ChatRole = 'user' | 'assistant';

export interface Citation {
  document_id: string;
  document_name: string;
  file_type: 'pdf' | 'pptx';
  page_number: number | null;
  slide_number: number | null;
  label: string;
  section_title: string | null;
  chunk_index: number | null;
}

export interface Conversation {
  id: string;
  title: string;
  language: Language;
  created_at: string;
  updated_at: string;
  message_count: number;
  /** Documents the conversation is currently grounded in (empty for plain chat). */
  active_document_ids?: string[];
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: ChatRole;
  content: string;
  position: number;
  provider: string | null;
  model: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  /** Only populated for grounded assistant replies, verified by the backend. */
  citations?: Citation[];
  sources?: Citation[];
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[];
}

export interface SendMessageResponse {
  conversation: Conversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export interface ConversationCreatePayload {
  title?: string;
  language?: Language;
}

export interface ConversationUpdatePayload {
  title?: string;
  language?: Language;
}

// ---------------------------------------------------------------------------
// Study documents, summaries, flashcards and practice questions (Phase 2.3)
// ---------------------------------------------------------------------------

export type DocumentFileType = 'pdf' | 'pptx';

export type DocumentStatus =
  | 'uploaded'
  | 'queued'
  | 'extracting'
  | 'chunking'
  | 'embedding'
  | 'ready'
  | 'failed'
  | 'deleting';

export interface StudyDocument {
  id: string;
  filename: string;
  file_type: DocumentFileType;
  mime_type: string;
  file_size_bytes: number;
  status: DocumentStatus;
  error_code: string | null;
  error_message: string | null;
  page_count: number | null;
  slide_count: number | null;
  chunk_count: number;
  embedding_model: string | null;
  embedding_dimension: number | null;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusResponse {
  id: string;
  status: DocumentStatus;
  error_code: string | null;
  error_message: string | null;
  chunk_count: number;
  page_count: number | null;
  slide_count: number | null;
  processed_at: string | null;
  updated_at: string;
}

export interface DocumentListResponse {
  items: StudyDocument[];
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentContentChunk {
  chunk_index: number;
  page_number: number | null;
  slide_number: number | null;
  section_title: string | null;
  content: string;
  token_count: number;
}

export interface DocumentContentResponse {
  document_id: string;
  filename: string;
  file_type: DocumentFileType;
  page_count: number | null;
  slide_count: number | null;
  total_chunks: number;
  limit: number;
  offset: number;
  chunks: DocumentContentChunk[];
}

export type SummaryType =
  | 'short'
  | 'detailed'
  | 'section'
  | 'key_points'
  | 'definitions'
  | 'revision_notes';

export interface SummarySectionItem {
  heading: string;
  summary: string;
  key_points: string[];
}

export interface SummarySourceItem {
  text: string;
  page_number: number | null;
  slide_number: number | null;
}

export interface SummaryDefinitionItem {
  term: string;
  definition: string;
  page_number: number | null;
  slide_number: number | null;
}

export interface SummaryRevisionSection {
  heading: string;
  notes: string[];
}

export interface ShortSummaryContent {
  title: string;
  overview: string;
  key_points: string[];
}

export interface DetailedSummaryContent {
  title: string;
  overview: string;
  sections: SummarySectionItem[];
}

export interface SectionSummaryContent {
  sections: SummarySectionItem[];
}

export interface KeyPointsContent {
  title: string;
  key_points: SummarySourceItem[];
}

export interface DefinitionsContent {
  title: string;
  definitions: SummaryDefinitionItem[];
}

export interface RevisionNotesContent {
  title: string;
  quick_review: string[];
  sections: SummaryRevisionSection[];
}

export interface SummaryOut {
  id: string;
  document_id: string;
  summary_type: SummaryType;
  language: Language;
  content: Record<string, unknown>;
  provider: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface SummaryListResponse {
  items: SummaryOut[];
  total: number;
}

export interface SummaryGenerateResponse {
  summary: SummaryOut;
  cached: boolean;
}

export interface Flashcard {
  id: string;
  document_id: string;
  question: string;
  answer: string;
  explanation: string | null;
  topic: string | null;
  page_number: number | null;
  slide_number: number | null;
  language: Language;
  created_at: string;
}

export interface FlashcardListResponse {
  items: Flashcard[];
  total: number;
  limit: number;
  offset: number;
}

export interface FlashcardGenerateResponse {
  flashcards: Flashcard[];
  created_count: number;
  skipped_count: number;
  total_count: number;
}

export type QuestionType = 'mcq' | 'short_answer' | 'conceptual' | 'revision';
export type Difficulty = 'easy' | 'medium' | 'hard';

export interface PracticeQuestion {
  id: string;
  document_id: string;
  question_type: QuestionType;
  question: string;
  options: string[] | null;
  difficulty: Difficulty;
  topic: string | null;
  page_number: number | null;
  slide_number: number | null;
  language: Language;
  created_at: string;
}

export interface PracticeQuestionListResponse {
  items: PracticeQuestion[];
  total: number;
  limit: number;
  offset: number;
}

export interface PracticeQuestionGenerateResponse {
  questions: PracticeQuestion[];
  created_count: number;
  skipped_count: number;
  total_count: number;
}

export interface PracticeAnswerInput {
  question_id: string;
  answer: string;
}

export interface PracticeQuestionResult {
  question_id: string;
  question_type: QuestionType;
  submitted_answer: string;
  is_correct: boolean | null;
  grading: 'auto' | 'self_review';
  correct_answer: string;
  explanation: string;
}

export interface PracticeSubmitResponse {
  total_submitted: number;
  auto_graded_total: number;
  auto_graded_correct: number;
  self_review_total: number;
  results: PracticeQuestionResult[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    request_id?: string;
    fields?: { field: string; message: string }[];
  };
}
