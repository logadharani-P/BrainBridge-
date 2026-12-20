export const ACADEMIC_LEVELS = [
  { value: 'undergraduate', label: 'Undergraduate' },
  { value: 'postgraduate', label: 'Postgraduate' },
  { value: 'diploma', label: 'Diploma' },
  { value: 'doctorate', label: 'Doctorate' },
] as const;

export const LEARNING_STYLES = [
  { value: 'visual', label: 'Visual — diagrams and videos' },
  { value: 'auditory', label: 'Auditory — listening and discussion' },
  { value: 'reading_writing', label: 'Reading & writing — notes and texts' },
  { value: 'kinesthetic', label: 'Kinesthetic — practice and doing' },
  { value: 'mixed', label: 'Mixed — a blend of styles' },
] as const;

export const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'ta', label: 'Tamil (தமிழ்)' },
] as const;

export const INTEREST_CATEGORIES = [
  'Programming',
  'Computer Science',
  'Mathematics',
  'Data Science',
  'Artificial Intelligence',
  'Business',
  'Communication Skills',
  'Science',
  'General Knowledge',
] as const;

export type AcademicLevel = (typeof ACADEMIC_LEVELS)[number]['value'];
export type LearningStyle = (typeof LEARNING_STYLES)[number]['value'];
export type Language = (typeof LANGUAGES)[number]['value'];
export type InterestCategory = (typeof INTEREST_CATEGORIES)[number];

export function labelFor(
  options: readonly { value: string; label: string }[],
  value: string | null | undefined,
): string {
  if (!value) return 'Not set';
  return options.find((option) => option.value === value)?.label ?? value;
}
