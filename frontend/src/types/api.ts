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
  /** Real Phase 4/5 additions; older mocked payloads may omit them. */
  gamification?: GamificationSummaryOut | null;
  insights?: DashboardInsightsOut | null;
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

// ---------------------------------------------------------------------------
// Books, videos, saved resources, history and recommendations (Phase 3.2)
// ---------------------------------------------------------------------------

export type BookProvider = 'google_books' | 'open_library';
export type ResourceType = 'book' | 'video';
export type MediaType = 'all' | 'books' | 'videos';
export type HistoryAction = 'searched' | 'viewed' | 'saved' | 'unsaved';

export interface BookOut {
  provider: BookProvider;
  provider_id: string;
  title: string;
  authors: string[];
  description: string | null;
  cover_url: string | null;
  publisher: string | null;
  published_date: string | null;
  isbn_10: string | null;
  isbn_13: string | null;
  language: string | null;
  subjects: string[];
  provider_url: string | null;
  attribution: string;
}

export interface BookSearchResponse {
  query: string;
  provider: BookProvider;
  provider_name: string;
  attribution: string;
  items: BookOut[];
  total: number | null;
  limit: number;
  offset: number;
  next_offset: number | null;
  fallback_from?: BookProvider | null;
  fallback_reason?: string | null;
}

export interface VideoOut {
  provider: 'youtube';
  provider_id: string;
  title: string;
  description: string | null;
  channel_id: string | null;
  channel_title: string | null;
  channel_url: string | null;
  thumbnail_url: string | null;
  published_at: string | null;
  duration_iso8601: string | null;
  duration_seconds: number | null;
  video_url: string;
  attribution: string;
}

export interface VideoSearchResponse {
  query: string;
  provider: 'youtube';
  provider_name: string;
  attribution: string;
  items: VideoOut[];
  total: number | null;
  limit: number;
  page_token: string | null;
  next_page_token: string | null;
}

export interface SavedBook extends BookOut {
  resource_type: 'book';
  id: string;
  created_at: string;
  updated_at: string;
}

export interface SavedVideo extends VideoOut {
  resource_type: 'video';
  id: string;
  created_at: string;
  updated_at: string;
}

export type SavedResource = SavedBook | SavedVideo;

export interface SavedResourceListResponse {
  items: SavedResource[];
  total: number;
  limit: number;
  offset: number;
}

export interface ResourceHistoryItem {
  id: string;
  resource_type: ResourceType;
  provider: string;
  provider_id: string | null;
  action: HistoryAction;
  query: string | null;
  created_at: string;
}

export interface ResourceHistoryListResponse {
  items: ResourceHistoryItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface RecommendationActivity {
  kind: 'searched' | 'viewed' | 'saved';
  label: string;
  resource_type: ResourceType | null;
  provider: string | null;
  provider_id: string | null;
}

export interface RecommendationScoreFields {
  score: number;
  matched_interests: string[];
  matched_activity: string[];
  matched_terms: string[];
  score_breakdown: Record<string, number>;
  previously_viewed: boolean;
  reason: string;
}

export interface RecommendedBook extends BookOut, RecommendationScoreFields {}

export interface RecommendedVideo extends VideoOut, RecommendationScoreFields {}

export interface RecommendationsResponse {
  media_type: MediaType;
  limit: number;
  interests: string[];
  basis: string[];
  activity: RecommendationActivity[];
  books: RecommendedBook[];
  videos: RecommendedVideo[];
  message: string | null;
  fallback_from?: BookProvider | null;
  fallback_reason?: string | null;
}

export interface SaveBookPayload {
  provider: BookProvider;
  provider_id: string;
}

export interface SaveVideoPayload {
  video_id: string;
}

export interface HistoryCreatePayload {
  resource_type: ResourceType;
  provider: string;
  provider_id?: string;
  action: 'searched' | 'viewed';
  query?: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    request_id?: string;
    fields?: { field: string; message: string }[];
  };
}

// ---------------------------------------------------------------------------
// Assessments (Phase 4)
// ---------------------------------------------------------------------------

export type AssessmentSourceType = 'ai' | 'document';
export type AssessmentDifficulty = 'easy' | 'medium' | 'hard';
export type AssessmentQuestionType =
  | 'mcq'
  | 'multiple_select'
  | 'true_false'
  | 'short_answer';
export type AttemptStatus = 'in_progress' | 'submitted';
export type GradingStatus = 'correct' | 'incorrect' | 'unanswered' | 'needs_review';
export type GradingMethod = 'auto' | 'ai' | 'review' | 'none';

export interface SourceReferenceOut {
  document_id: string | null;
  filename: string | null;
  page_number: number | null;
  slide_number: number | null;
  label: string;
  excerpt?: string | null;
}

export interface AssessmentQuestionPublicOut {
  id: string;
  position: number;
  question_type: AssessmentQuestionType;
  prompt: string;
  options: string[] | null;
  topic: string | null;
  difficulty: AssessmentDifficulty;
  points: number;
  source_reference: SourceReferenceOut | null;
}

export interface AssessmentOut {
  id: string;
  title: string;
  description: string | null;
  instructions: string;
  source_type: AssessmentSourceType;
  document_id: string | null;
  document_filename: string | null;
  programme: string | null;
  topics: string[];
  difficulty: AssessmentDifficulty;
  language: Language;
  question_count: number;
  provider: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface AssessmentDetailOut extends AssessmentOut {
  questions: AssessmentQuestionPublicOut[];
}

export interface AssessmentListOut {
  items: AssessmentOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AssessmentGenerateRequest {
  title?: string;
  topics: string[];
  programme?: string;
  difficulty: AssessmentDifficulty;
  question_count: number;
  question_types?: AssessmentQuestionType[];
  language?: Language;
  document_id?: string;
  study_material?: string;
}

export interface AttemptTakeOut {
  id: string;
  assessment_id: string;
  status: AttemptStatus;
  started_at: string;
  submitted_at: string | null;
  total_questions: number;
  title: string;
  instructions: string;
  difficulty: AssessmentDifficulty;
  topics: string[];
  source_type: AssessmentSourceType;
  document_filename: string | null;
  questions: AssessmentQuestionPublicOut[];
}

export interface TopicPerformanceOut {
  topic: string;
  total_questions: number;
  answered: number;
  correct: number;
  incorrect: number;
  needs_review: number;
  unanswered: number;
  graded: number;
  accuracy: number | null;
}

export interface AchievementBriefOut {
  id: string;
  name: string;
  description: string;
  icon: string;
}

export interface AttemptRewardOut {
  xp_awarded: number;
  total_xp: number;
  previous_level: number;
  level: number;
  level_title: string;
  leveled_up: boolean;
  new_achievements: AchievementBriefOut[];
}

export type AnswerValue = string | string[] | null;

export interface AttemptAnswerReviewOut {
  question_id: string;
  position: number;
  question_type: AssessmentQuestionType;
  prompt: string;
  options: string[] | null;
  topic: string | null;
  points: number;
  submitted_answer: AnswerValue;
  grading_status: GradingStatus;
  is_correct: boolean | null;
  awarded_points: number;
  grading_method: GradingMethod;
  correct_answer: AnswerValue;
  explanation: string;
  feedback: string | null;
  source_reference: SourceReferenceOut | null;
}

export interface AttemptResultOut {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  title: string;
  source_type: AssessmentSourceType;
  topics: string[];
  status: 'submitted';
  started_at: string;
  submitted_at: string;
  completion_time_seconds: number;
  total_questions: number;
  answered_count: number;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  needs_review_count: number;
  score_points: number;
  max_points: number;
  percentage: number | null;
  topic_performance: TopicPerformanceOut[];
  answers: AttemptAnswerReviewOut[];
  gamification: AttemptRewardOut;
}

export interface AttemptHistoryItemOut {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  source_type: AssessmentSourceType;
  difficulty: AssessmentDifficulty;
  topics: string[];
  status: AttemptStatus;
  question_count: number;
  answered_count: number;
  correct_count: number;
  incorrect_count: number;
  needs_review_count: number;
  score_points: number;
  max_points: number;
  percentage: number | null;
  started_at: string;
  submitted_at: string | null;
  completion_time_seconds: number | null;
  xp_awarded: number;
}

export interface AttemptHistoryOut {
  items: AttemptHistoryItemOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface AssessmentStatsOut {
  total_assessments: number;
  total_attempts: number;
  completed_attempts: number;
  in_progress_attempts: number;
  average_percentage: number | null;
  best_percentage: number | null;
  total_questions_answered: number;
  total_correct: number;
  needs_review_count: number;
}

export interface DocumentChoiceOut {
  id: string;
  filename: string;
  file_type: 'pdf' | 'pptx';
  page_count: number | null;
  slide_count: number | null;
  created_at: string;
}

export interface AssessmentDashboardOut {
  stats: AssessmentStatsOut;
  recommended_topics: string[];
  ready_documents: DocumentChoiceOut[];
  recent_attempts: AttemptHistoryItemOut[];
  in_progress_attempts: AttemptHistoryItemOut[];
  can_generate: boolean;
  ai_configured: boolean;
  insights_note: string;
}

export interface MistakeExplanationResponse {
  question_id: string;
  explanation: string;
  next_step: string;
  provider: string;
  model: string;
  grounded_in_source: boolean;
}

export interface AttemptSubmitAnswer {
  question_id: string;
  answer: AnswerValue;
}

export interface AttemptSubmitRequest {
  answers: AttemptSubmitAnswer[];
  idempotency_key?: string;
}

// ---------------------------------------------------------------------------
// Gamification (Phase 5)
// ---------------------------------------------------------------------------

export interface AchievementOut {
  id: string;
  name: string;
  description: string;
  icon: string;
  condition_type: string;
  condition_value: number;
  earned: boolean;
  unlocked_at: string | null;
  progress_current: number;
  progress_target: number;
  progress_percent: number;
}

export interface LevelInfoOut {
  level: number;
  title: string;
  total_xp: number;
  current_level_xp: number;
  next_level_xp: number | null;
  xp_to_next_level: number | null;
  progress_percent: number;
  is_max_level: boolean;
}

export interface XpRuleOut {
  event_type: string;
  label: string;
  amount: number;
}

export interface XpTransactionOut {
  id: string;
  amount: number;
  event_type: string;
  source_type: string;
  source_id: string | null;
  description: string;
  created_at: string;
}

export interface LearningActivityOut {
  id: string;
  activity_type: string;
  activity_date: string;
  occurred_at: string;
  reference_type: string;
  reference_id: string | null;
  description: string;
}

export interface GamificationStatsOut {
  assessments_completed: number;
  total_answered: number;
  total_correct: number;
  accuracy: number | null;
}

export interface GamificationSummaryOut {
  total_xp: number;
  level: LevelInfoOut;
  current_streak: number;
  best_streak: number;
  last_activity_date: string | null;
  active_today: boolean;
  badges_earned: number;
  badges_total: number;
}

export interface GamificationDashboardOut {
  summary: GamificationSummaryOut;
  achievements: AchievementOut[];
  xp_rules: XpRuleOut[];
  recent_xp: XpTransactionOut[];
  recent_activities: LearningActivityOut[];
  stats: GamificationStatsOut;
  streak_note: string;
  generated_at: string;
}

export interface XpHistoryOut {
  items: XpTransactionOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface GamificationActivityListOut {
  items: LearningActivityOut[];
  total: number;
  limit: number;
  offset: number;
}

// ---------------------------------------------------------------------------
// Personalization: insights, recommendations and study plans (Phase 5)
// ---------------------------------------------------------------------------

export type TopicStatus = 'strength' | 'developing' | 'needs_improvement';
export type TrendLabel = 'improving' | 'stable' | 'declining' | 'not_enough_data';
export type RecommendationKind =
  | 'revisit_mistakes'
  | 'practice_weak_topic'
  | 'review_material'
  | 'try_assessment'
  | 'explore_resource'
  | 'continue_routine'
  | 'resume_attempt';
export type PlanPriority = 'high' | 'medium' | 'low';
export type PlanActivityType = 'assessment' | 'review' | 'resource';
export type PlanCompletionRule =
  | 'assessment_completed_on_topic'
  | 'assessment_completed_any'
  | 'none';

export interface TopicInsightOut {
  topic: string;
  total_questions: number;
  answered: number;
  correct: number;
  incorrect: number;
  needs_review: number;
  unanswered: number;
  graded: number;
  accuracy: number | null;
  assessments_count: number;
  status: TopicStatus;
  evidence_note: string;
}

export interface RepeatedMistakeOut {
  topic: string;
  incorrect_count: number;
  assessments_count: number;
  accuracy: number | null;
  question_types: string[];
  last_missed_at: string;
}

export interface WeakQuestionTypeOut {
  question_type: string;
  answered: number;
  correct: number;
  incorrect: number;
  needs_review: number;
  accuracy: number | null;
  status: 'developing' | 'needs_improvement';
  evidence_note: string;
}

export interface OverallPerformanceOut {
  total_attempts: number;
  completed_attempts: number;
  in_progress_attempts: number;
  average_percentage: number | null;
  best_percentage: number | null;
  latest_percentage: number | null;
  total_answered: number;
  total_correct: number;
  total_incorrect: number;
  total_needs_review: number;
  accuracy: number | null;
  trend: TrendLabel;
  trend_delta_points: number | null;
}

export interface RecommendationEvidenceOut {
  label: string;
  value: string;
}

export interface RecommendationOut {
  id: string;
  kind: RecommendationKind;
  title: string;
  what: string;
  why: string;
  evidence: RecommendationEvidenceOut[];
  action_label: string;
  action_route: string;
  topic: string | null;
  priority: PlanPriority;
}

export interface TrendPointOut {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  percentage: number | null;
  submitted_at: string;
}

export interface LearningInsightsOut {
  overall: OverallPerformanceOut;
  topics: TopicInsightOut[];
  strengths: TopicInsightOut[];
  focus_topics: TopicInsightOut[];
  repeated_mistakes: RepeatedMistakeOut[];
  weak_question_types: WeakQuestionTypeOut[];
  trend_points: TrendPointOut[];
  recommendations: RecommendationOut[];
  insufficient_data: string[];
  has_assessment_data: boolean;
  generated_at: string;
}

export interface StudyPlanItemOut {
  id: string;
  position: number;
  title: string;
  reason: string;
  topic: string | null;
  activity_type: PlanActivityType;
  priority: PlanPriority;
  target_type: string;
  target_id: string | null;
  target_label: string | null;
  completion_rule: PlanCompletionRule;
  can_mark_complete: boolean;
  completed: boolean;
  completed_at: string | null;
  completion_reference_id: string | null;
}

export interface StudyPlanOut {
  id: string;
  week_start: string;
  week_end: string;
  signals: Record<string, unknown> | null;
  items: StudyPlanItemOut[];
  completed_count: number;
  total_count: number;
  completion_percent: number;
  created_at: string;
  updated_at: string;
}

export interface StudyPlanResponse {
  plan: StudyPlanOut | null;
  week_start: string;
  week_end: string;
  can_generate: boolean;
  note: string;
}

export interface DashboardRecentAttemptOut {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  status: AttemptStatus;
  percentage: number | null;
  submitted_at: string | null;
}

export interface DashboardInsightsOut {
  overall: OverallPerformanceOut;
  strongest_topics: TopicInsightOut[];
  topics_to_revisit: TopicInsightOut[];
  repeated_mistakes_count: number;
  suggested_next_activity: RecommendationOut | null;
  recent_attempts: DashboardRecentAttemptOut[];
  insufficient_data: string[];
}
