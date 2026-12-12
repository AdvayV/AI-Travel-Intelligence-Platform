/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      gridTemplateColumns: { 14: 'repeat(14, minmax(0, 1fr))' },
      fontFamily: {
        display: ['Fraunces', 'Georgia', 'serif'],
        sans: ['Manrope', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      colors: {
        // Existing components use indigo/purple utility classes; map them onto the brand
        // cobalt and ink scales so the whole app shares one identity.
        indigo: { 50: '#EEF4FD', 100: '#DCE8FB', 200: '#BAD1F6', 300: '#8DB3EF', 400: '#5A8FE5', 500: '#3473DB',
                  600: '#1B5FD1', 700: '#164DAA', 800: '#123F8F', 900: '#0F3374', 950: '#0A2150' },
        purple: { 50: '#F1F3F6', 100: '#E3E7EE', 200: '#C7CFDC', 300: '#9AA6BA', 400: '#6B7A93', 500: '#4A5A75',
                  600: '#34445F', 700: '#26354E', 800: '#1C2B40', 900: '#0F1B2D', 950: '#0A1220' },
        bg: 'var(--bg)',
        ink: 'var(--ink)',
        'ink-soft': 'var(--ink-soft)',
        border: 'var(--border)',
        'border-strong': 'var(--border-strong)',
        signal: 'var(--signal)',
        'signal-light': 'var(--signal-light)',
        surface: 'var(--surface)',
        'surface-raised': 'var(--surface-raised)',
        accent: 'var(--accent)',
        'accent-light': 'var(--accent-light)',
        'accent-text': 'var(--accent-text)',
        success: 'var(--success)',
        'success-light': 'var(--success-light)',
        warning: 'var(--warning)',
        'warning-light': 'var(--warning-light)',
        danger: 'var(--danger)',
        'danger-light': 'var(--danger-light)',
        'text-primary': 'var(--text-primary)',
        'text-secondary': 'var(--text-secondary)',
        'text-tertiary': 'var(--text-tertiary)',
      },
      borderRadius: {
        'sm': 'var(--radius-sm)',
        'md': 'var(--radius-md)',
        'lg': 'var(--radius-lg)',
        'xl': 'var(--radius-xl)',
      },
      boxShadow: {
        'sm': 'var(--shadow-sm)',
        'md': 'var(--shadow-md)',
        'lg': 'var(--shadow-lg)',
      }
    },
  },
  plugins: [],
}
