import { describe, expect, it } from 'vitest';

import {
  forgotPasswordSchema,
  loginSchema,
  onboardingSchema,
  registerSchema,
  resetPasswordSchema,
} from '@/utils/validation';

const validOnboarding = {
  full_name: 'Meera Raman',
  academic_level: 'undergraduate',
  programme: 'Computer Science and Engineering',
  current_year: 2,
  current_semester: 4,
  preferred_language: 'en',
  learning_style: 'visual',
  interests: ['Programming', 'Mathematics'],
};

describe('onboardingSchema', () => {
  it('accepts a complete onboarding payload', () => {
    expect(onboardingSchema.safeParse(validOnboarding).success).toBe(true);
  });

  it('rejects a name shorter than two characters', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, full_name: ' A ' });
    expect(result.success).toBe(false);
  });

  it('rejects a year outside 1-6', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, current_year: 9 });
    expect(result.success).toBe(false);
  });

  it('rejects a semester of 0', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, current_semester: 0 });
    expect(result.success).toBe(false);
  });

  it('requires at least one interest', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, interests: [] });
    expect(result.success).toBe(false);
  });

  it('rejects an unknown interest category', () => {
    const result = onboardingSchema.safeParse({
      ...validOnboarding,
      interests: ['Underwater Basket Weaving'],
    });
    expect(result.success).toBe(false);
  });

  it('rejects an unsupported language', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, preferred_language: 'fr' });
    expect(result.success).toBe(false);
  });

  it('accepts Tamil as a preferred language', () => {
    const result = onboardingSchema.safeParse({ ...validOnboarding, preferred_language: 'ta' });
    expect(result.success).toBe(true);
  });
});

describe('loginSchema', () => {
  it('rejects an invalid email', () => {
    expect(loginSchema.safeParse({ email: 'not-an-email', password: 'secret' }).success).toBe(
      false,
    );
  });

  it('requires a password', () => {
    expect(loginSchema.safeParse({ email: 'a@b.com', password: '' }).success).toBe(false);
  });

  it('accepts valid credentials', () => {
    expect(loginSchema.safeParse({ email: 'a@b.com', password: 'secret' }).success).toBe(true);
  });
});

describe('registerSchema', () => {
  const base = {
    fullName: 'Meera Raman',
    email: 'meera@example.edu',
    password: 'strongpass123',
    confirmPassword: 'strongpass123',
  };

  it('accepts matching passwords', () => {
    expect(registerSchema.safeParse(base).success).toBe(true);
  });

  it('rejects mismatched passwords and reports the confirm field', () => {
    const result = registerSchema.safeParse({ ...base, confirmPassword: 'different123' });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues[0].path).toEqual(['confirmPassword']);
    }
  });

  it('rejects short passwords', () => {
    const result = registerSchema.safeParse({
      ...base,
      password: 'short',
      confirmPassword: 'short',
    });
    expect(result.success).toBe(false);
  });
});

describe('password reset schemas', () => {
  it('validates forgot-password emails', () => {
    expect(forgotPasswordSchema.safeParse({ email: 'student@example.edu' }).success).toBe(true);
    expect(forgotPasswordSchema.safeParse({ email: 'student' }).success).toBe(false);
  });

  it('requires matching new passwords on reset', () => {
    expect(
      resetPasswordSchema.safeParse({ password: 'newpass123', confirmPassword: 'newpass123' })
        .success,
    ).toBe(true);
    expect(
      resetPasswordSchema.safeParse({ password: 'newpass123', confirmPassword: 'otherpass1' })
        .success,
    ).toBe(false);
  });
});
