/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: 'rgb(var(--bb-bg) / <alpha-value>)',
        card: 'rgb(var(--bb-card) / <alpha-value>)',
        surface: 'rgb(var(--bb-surface) / <alpha-value>)',
        primary: 'rgb(var(--bb-primary) / <alpha-value>)',
        'primary-hover': 'rgb(var(--bb-primary-hover) / <alpha-value>)',
        'primary-fg': 'rgb(var(--bb-primary-fg) / <alpha-value>)',
        fg: 'rgb(var(--bb-fg) / <alpha-value>)',
        muted: 'rgb(var(--bb-muted) / <alpha-value>)',
        border: 'rgb(var(--bb-border) / <alpha-value>)',
        success: 'rgb(var(--bb-success) / <alpha-value>)',
        warning: 'rgb(var(--bb-warning) / <alpha-value>)',
        error: 'rgb(var(--bb-error) / <alpha-value>)',
      },
      fontFamily: {
        sans: ['Inter', 'Plus Jakarta Sans', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.05)',
        raised: '0 4px 12px -2px rgb(15 23 42 / 0.08)',
      },
      borderRadius: {
        xl: '0.875rem',
        '2xl': '1.125rem',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(4px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 160ms ease-out both',
      },
    },
  },
  plugins: [],
};
