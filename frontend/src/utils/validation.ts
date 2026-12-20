import { z } from 'zod';

const academicLevelSchema = z.enum(
  ['undergraduate', 'postgraduate', 'diploma', 'doctorate'],
  { errorMap: () => ({ message: 'Select your academic level.' }) },
);

const learningStyleSchema = z.enum(
  ['visual', 'auditory', 'reading_writing', 'kinesthetic', 'mixed'],
  { errorMap: () => ({ message: 'Select your preferred learning style.' }) },
);

const languageSchema = z.enum(['en', 'ta'], {
  errorMap: () => ({ message: 'Select English or Tamil.' }),
});

const interestSchema = z.enum(
  [
    'Programming',
    'Computer Science',
    'Mathematics',
    'Data Science',
    'Artificial Intelligence',
    'Business',
    'Communication Skills',
    'Science',
    'General Knowledge',
  ],
  { errorMap: () => ({ message: 'Choose a valid interest category.' }) },
);

const fullNameSchema = z
  .string()
  .trim()
  .min(2, 'Enter your full name (at least 2 characters).')
  .max(120, 'Name must be 120 characters or fewer.');

const programmeSchema = z
  .string()
  .trim()
  .min(2, 'Enter your degree or programme.')
  .max(160, 'Programme must be 160 characters or fewer.');

const yearSchema = z
  .number({ invalid_type_error: 'Select your current year.' })
  .int('Year must be a whole number.')
  .min(1, 'Year must be between 1 and 6.')
  .max(6, 'Year must be between 1 and 6.');

const semesterSchema = z
  .number({ invalid_type_error: 'Select your current semester.' })
  .int('Semester must be a whole number.')
  .min(1, 'Semester must be between 1 and 12.')
  .max(12, 'Semester must be between 1 and 12.');

const interestsSchema = z
  .array(interestSchema)
  .min(1, 'Choose at least one interest.')
  .max(9, 'Choose no more than 9 interests.');

export const profileDetailsSchema = z.object({
  full_name: fullNameSchema,
  academic_level: academicLevelSchema,
  programme: programmeSchema,
  current_year: yearSchema,
  current_semester: semesterSchema,
  preferred_language: languageSchema,
  learning_style: learningStyleSchema,
});

export const onboardingSchema = profileDetailsSchema.extend({
  interests: interestsSchema,
});

export const interestsUpdateSchema = z.object({
  interests: interestsSchema,
});

export const loginSchema = z.object({
  email: z.string().trim().min(1, 'Email is required.').email('Enter a valid email address.'),
  password: z.string().min(1, 'Password is required.'),
});

export const registerSchema = z
  .object({
    fullName: fullNameSchema,
    email: z.string().trim().min(1, 'Email is required.').email('Enter a valid email address.'),
    password: z.string().min(8, 'Password must be at least 8 characters.'),
    confirmPassword: z.string().min(1, 'Confirm your password.'),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: 'Passwords do not match.',
    path: ['confirmPassword'],
  });

export const forgotPasswordSchema = z.object({
  email: z.string().trim().min(1, 'Email is required.').email('Enter a valid email address.'),
});

export const resetPasswordSchema = z
  .object({
    password: z.string().min(8, 'Password must be at least 8 characters.'),
    confirmPassword: z.string().min(1, 'Confirm your password.'),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: 'Passwords do not match.',
    path: ['confirmPassword'],
  });

export type OnboardingValues = z.infer<typeof onboardingSchema>;
export type ProfileDetailsValues = z.infer<typeof profileDetailsSchema>;
export type InterestsUpdateValues = z.infer<typeof interestsUpdateSchema>;
export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;
