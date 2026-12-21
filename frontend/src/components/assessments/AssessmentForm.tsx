import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { FileText, Sparkles, X } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { ErrorState } from '@/components/common/ErrorState';
import { Input } from '@/components/common/Input';
import { Select } from '@/components/common/Select';
import { useGenerateAssessment } from '@/hooks/useAssessments';
import type {
  AssessmentDashboardOut,
  AssessmentDifficulty,
  AssessmentGenerateRequest,
  AssessmentQuestionType,
  Language,
} from '@/types/api';
import {
  DIFFICULTY_OPTIONS,
  QUESTION_TYPE_LABELS,
  QUESTION_TYPE_OPTIONS,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';

const ALL_QUESTION_TYPES: AssessmentQuestionType[] = [
  'mcq',
  'multiple_select',
  'true_false',
  'short_answer',
];

const LANGUAGE_OPTIONS: readonly { value: Language; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'ta', label: 'Tamil' },
];

const MAX_TOPICS = 6;
const MAX_TOPIC_LENGTH = 80;
const MIN_QUESTIONS = 1;
const MAX_QUESTIONS = 15;
const MAX_MATERIAL_CHARS = 6000;

function cleanTopic(value: string): string | null {
  const cleaned = value.trim().replace(/\s+/g, ' ');
  if (!cleaned || cleaned.length > MAX_TOPIC_LENGTH) return null;
  return cleaned;
}

interface AssessmentFormProps {
  dashboard: AssessmentDashboardOut;
  onGenerated: (assessmentId: string) => void;
  initialTopic?: string | null;
}

export function AssessmentForm({
  dashboard,
  onGenerated,
  initialTopic,
}: AssessmentFormProps) {
  const generate = useGenerateAssessment();
  const initialCleanTopic = initialTopic ? cleanTopic(initialTopic) : null;

  const [title, setTitle] = useState('');
  const [programme, setProgramme] = useState('');
  const [topics, setTopics] = useState<string[]>(
    initialCleanTopic ? [initialCleanTopic] : [],
  );
  const [topicDraft, setTopicDraft] = useState('');
  const [documentId, setDocumentId] = useState('');
  const [studyMaterial, setStudyMaterial] = useState('');
  const [difficulty, setDifficulty] = useState<AssessmentDifficulty>('medium');
  const [questionCount, setQuestionCount] = useState('5');
  const [questionTypes, setQuestionTypes] =
    useState<AssessmentQuestionType[]>(ALL_QUESTION_TYPES);
  const [language, setLanguage] = useState<Language>('en');
  const [formError, setFormError] = useState<string | null>(null);

  const documentOptions = [
    { value: '', label: 'No document (use topics and/or pasted material)' },
    ...dashboard.ready_documents.map((doc) => ({
      value: doc.id,
      label: `${doc.filename} (${doc.file_type.toUpperCase()})`,
    })),
  ];

  // Recommendations can link to /assessments?topic=... and prefill the topic.
  useEffect(() => {
    const cleaned = initialTopic ? cleanTopic(initialTopic) : null;
    if (!cleaned) return;
    setTopics((current) => {
      if (current.length >= MAX_TOPICS) return current;
      if (current.some((topic) => topic.toLowerCase() === cleaned.toLowerCase())) {
        return current;
      }
      return [...current, cleaned];
    });
  }, [initialTopic]);

  const addTopic = (raw: string) => {
    const cleaned = raw.trim().replace(/\s+/g, ' ');
    if (!cleaned) return;
    if (cleaned.length > MAX_TOPIC_LENGTH) {
      setFormError(`Topics must be at most ${MAX_TOPIC_LENGTH} characters.`);
      return;
    }
    if (topics.length >= MAX_TOPICS) {
      setFormError(`You can select up to ${MAX_TOPICS} topics.`);
      return;
    }
    if (topics.some((topic) => topic.toLowerCase() === cleaned.toLowerCase())) {
      setFormError(`"${cleaned}" is already added.`);
      return;
    }
    setTopics((current) => [...current, cleaned]);
    setTopicDraft('');
    setFormError(null);
  };

  const removeTopic = (topic: string) => {
    setTopics((current) => current.filter((item) => item !== topic));
    setFormError(null);
  };

  const toggleQuestionType = (type: AssessmentQuestionType, checked: boolean) => {
    setQuestionTypes((current) => {
      if (checked) {
        return ALL_QUESTION_TYPES.filter(
          (item) => item === type || current.includes(item),
        );
      }
      return current.filter((item) => item !== type);
    });
    setFormError(null);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);

    const pendingDraft = topicDraft.trim();
    let finalTopics = topics;
    if (pendingDraft) {
      if (pendingDraft.length > MAX_TOPIC_LENGTH) {
        setFormError(`Topics must be at most ${MAX_TOPIC_LENGTH} characters.`);
        return;
      }
      if (topics.length >= MAX_TOPICS) {
        setFormError(`You can select up to ${MAX_TOPICS} topics.`);
        return;
      }
      if (!topics.some((topic) => topic.toLowerCase() === pendingDraft.toLowerCase())) {
        finalTopics = [...topics, pendingDraft.replace(/\s+/g, ' ')];
        setTopics(finalTopics);
        setTopicDraft('');
      }
    }

    if (finalTopics.length === 0 && !documentId) {
      setFormError('Add at least one topic or select a study document.');
      return;
    }
    if (finalTopics.length > MAX_TOPICS) {
      setFormError(`You can select up to ${MAX_TOPICS} topics.`);
      return;
    }

    const count = Number(questionCount);
    if (
      !Number.isInteger(count) ||
      count < MIN_QUESTIONS ||
      count > MAX_QUESTIONS
    ) {
      setFormError(`Question count must be a whole number from ${MIN_QUESTIONS} to ${MAX_QUESTIONS}.`);
      return;
    }
    if (questionTypes.length === 0) {
      setFormError('Select at least one question type.');
      return;
    }
    if (studyMaterial.length > MAX_MATERIAL_CHARS) {
      setFormError(`Study material must be at most ${MAX_MATERIAL_CHARS} characters.`);
      return;
    }

    const payload: AssessmentGenerateRequest = {
      topics: finalTopics,
      difficulty,
      question_count: count,
      question_types: ALL_QUESTION_TYPES.filter((type) =>
        questionTypes.includes(type),
      ),
      language,
    };
    const cleanedTitle = title.trim();
    if (cleanedTitle) payload.title = cleanedTitle;
    const cleanedProgramme = programme.trim();
    if (cleanedProgramme) payload.programme = cleanedProgramme;
    if (documentId) payload.document_id = documentId;
    const cleanedMaterial = studyMaterial.trim();
    if (cleanedMaterial) payload.study_material = cleanedMaterial;

    try {
      const created = await generate.mutateAsync(payload);
      onGenerated(created.id);
    } catch {
      // The mutation state renders the sanitised API error below.
    }
  };

  const generating = generate.isPending;

  return (
    <Card>
      <CardHeader
        title="Generate a new assessment"
        description="Choose topics or ground the questions in one of your uploaded PDF/PPTX study documents."
      />

      {!dashboard.can_generate && (
        <div className="mb-4">
          <ErrorState
            title="AI assessment generation is unavailable"
            message="The server does not have an AI provider configured right now. Existing assessments and history remain available, but new assessments cannot be generated until the server configuration is completed."
          />
        </div>
      )}

      <form
        onSubmit={(event) => void handleSubmit(event)}
        noValidate
        aria-label="Generate a new assessment"
        className="space-y-5"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Input
            label="Title (optional)"
            name="assessment-title"
            value={title}
            maxLength={160}
            placeholder="e.g. Algebra check-in"
            onChange={(event) => setTitle(event.target.value)}
            disabled={generating}
          />
          <Input
            label="Programme (optional)"
            name="assessment-programme"
            value={programme}
            maxLength={160}
            placeholder="Defaults to your profile programme"
            hint="Used to make question context relevant to your course."
            onChange={(event) => setProgramme(event.target.value)}
            disabled={generating}
          />
        </div>

        <fieldset disabled={generating} className="space-y-2">
          <legend className="label-base">Topics</legend>
          {topics.length > 0 ? (
            <ul className="flex flex-wrap gap-2" aria-label="Selected topics">
              {topics.map((topic) => (
                <li
                  key={topic}
                  className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 py-1 pl-3 pr-1.5 text-sm font-medium text-primary"
                >
                  <span>{topic}</span>
                  <button
                    type="button"
                    onClick={() => removeTopic(topic)}
                    aria-label={`Remove topic ${topic}`}
                    className="rounded-full p-0.5 transition-colors hover:bg-primary/20"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No topics added yet.</p>
          )}

          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="min-w-0 flex-1">
              <Input
                label="Add a topic"
                name="assessment-topic"
                value={topicDraft}
                maxLength={MAX_TOPIC_LENGTH}
                placeholder="e.g. Algebra"
                onChange={(event) => setTopicDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    addTopic(topicDraft);
                  }
                }}
                disabled={generating || topics.length >= MAX_TOPICS}
                hint={`Up to ${MAX_TOPICS} topics. Topics are also used for topic-level review.`}
              />
            </div>
            <div className="sm:pt-[26px]">
              <Button
                type="button"
                variant="secondary"
                onClick={() => addTopic(topicDraft)}
                disabled={generating || topics.length >= MAX_TOPICS || !topicDraft.trim()}
              >
                Add topic
              </Button>
            </div>
          </div>

          {dashboard.recommended_topics.length > 0 && (
            <div className="pt-1">
              <p className="mb-1.5 text-xs font-medium text-muted">
                Recommended topics from your profile and real assessment history
              </p>
              <div className="flex flex-wrap gap-2">
                {dashboard.recommended_topics.map((topic) => {
                  const selected = topics.some(
                    (item) => item.toLowerCase() === topic.toLowerCase(),
                  );
                  return (
                    <button
                      key={topic}
                      type="button"
                      onClick={() => addTopic(topic)}
                      disabled={selected || topics.length >= MAX_TOPICS || generating}
                      aria-pressed={selected}
                      className="inline-flex items-center gap-1 rounded-full border border-border bg-card px-3 py-1 text-xs font-medium text-fg transition-colors hover:border-primary/50 hover:bg-surface disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {selected ? `${topic} ✓` : `+ ${topic}`}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Select
              label="Study document (optional)"
              name="assessment-document"
              value={documentId}
              options={documentOptions}
              onChange={(event) => setDocumentId(event.target.value)}
              disabled={generating || dashboard.ready_documents.length === 0}
            />
            {dashboard.ready_documents.length === 0 ? (
              <p className="mt-1.5 text-xs text-muted">
                No ready study documents yet.{' '}
                <Link to="/materials" className="font-medium text-primary hover:underline">
                  Upload a PDF or PPTX
                </Link>{' '}
                to generate document-grounded assessments with page or slide references.
              </p>
            ) : (
              <p className="mt-1.5 text-xs text-muted">
                When selected, questions are grounded in this document and keep page/slide
                references.
              </p>
            )}
          </div>
          <Select
            label="Content language"
            name="assessment-language"
            value={language}
            options={LANGUAGE_OPTIONS}
            onChange={(event) => setLanguage(event.target.value as Language)}
            disabled={generating}
          />
        </div>

        <div>
          <label htmlFor="assessment-material" className="label-base">
            Or paste study material (optional)
          </label>
          <textarea
            id="assessment-material"
            name="assessment-material"
            rows={3}
            maxLength={MAX_MATERIAL_CHARS}
            value={studyMaterial}
            onChange={(event) => setStudyMaterial(event.target.value)}
            disabled={generating}
            placeholder="Paste notes or a passage to base the questions on."
            className="input-base resize-y"
            aria-describedby="assessment-material-hint"
          />
          <p id="assessment-material-hint" className="mt-1.5 text-xs text-muted">
            {studyMaterial.length}/{MAX_MATERIAL_CHARS} characters. Only the supplied
            text is used as grounding material.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Select
            label="Difficulty"
            name="assessment-difficulty"
            value={difficulty}
            options={DIFFICULTY_OPTIONS}
            onChange={(event) =>
              setDifficulty(event.target.value as AssessmentDifficulty)
            }
            disabled={generating}
          />
          <Input
            label="Number of questions"
            name="assessment-count"
            type="number"
            min={MIN_QUESTIONS}
            max={MAX_QUESTIONS}
            step={1}
            value={questionCount}
            onChange={(event) => setQuestionCount(event.target.value)}
            disabled={generating}
            hint={`${MIN_QUESTIONS}–${MAX_QUESTIONS} questions.`}
          />
        </div>

        <fieldset disabled={generating}>
          <legend className="label-base">Question types</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {QUESTION_TYPE_OPTIONS.map((option) => (
              <label
                key={option.value}
                htmlFor={`question-type-${option.value}`}
                className="inline-flex cursor-pointer items-center gap-2 text-sm text-fg"
              >
                <input
                  id={`question-type-${option.value}`}
                  type="checkbox"
                  name="question-types"
                  value={option.value}
                  checked={questionTypes.includes(option.value)}
                  onChange={(event) =>
                    toggleQuestionType(option.value, event.target.checked)
                  }
                  className="h-4 w-4 rounded border-border text-primary focus:ring-primary"
                />
                {QUESTION_TYPE_LABELS[option.value]}
              </label>
            ))}
          </div>
          <p className="mt-1.5 text-xs text-muted">
            Objective types are graded deterministically on the server. Short answers
            use exact-match grading first and AI semantic evaluation when confident;
            uncertain answers are flagged for review rather than given an invented
            score.
          </p>
        </fieldset>

        {formError && (
          <p role="alert" className="rounded-xl border border-error/30 bg-error/5 p-3 text-sm text-error">
            {formError}
          </p>
        )}

        {generate.isError && (
          <ErrorState
            title={learningErrorTitle(
              generate.error,
              "We couldn't generate this assessment",
            )}
            message={learningErrorMessage(generate.error)}
          />
        )}

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-muted">
            <FileText className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />
            Generated questions are validated and stored on the server before you start.
          </p>
          <Button
            type="submit"
            loading={generating}
            disabled={!dashboard.can_generate || generating}
            leftIcon={<Sparkles className="h-4 w-4" aria-hidden="true" />}
          >
            {generating ? 'Generating assessment…' : 'Generate assessment'}
          </Button>
        </div>
        {generating && (
          <p role="status" className="text-xs text-muted">
            Generating your assessment with AI. This can take a few moments.
          </p>
        )}
      </form>
    </Card>
  );
}
