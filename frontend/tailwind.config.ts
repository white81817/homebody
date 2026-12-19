import type { Config } from 'tailwindcss'

const config: Config = {
  darkMode: 'class',
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        primary: {
          50:  '#F5F7F9',
          100: '#E8ECF0',
          200: '#CBD2DA',
          300: '#A4AFBC',
          400: '#758294',
          500: '#536173',
          600: '#3B4553',
          700: '#303A47',
          800: '#26303D',
          900: '#1B222C',
          950: '#111821',
          DEFAULT: '#3B4553',
        },
        sand: '#EBE4D7',
        accent: '#6F1710',
        stripe: '#FAF8F4',
        'data-border': '#CFC6B7',
        background: '#F7F4EE',
        surface: '#FFFFFF',
        border: '#D8D0C2',
        text: {
          DEFAULT: '#1B222C',
          muted: '#3B4553',
        },
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
      },
      borderRadius: {
        xl: '0.75rem',
        '2xl': '1rem',
        '3xl': '1.5rem',
      },
      boxShadow: {
        card: '0 1px 3px 0 rgb(0 0 0 / 0.08), 0 1px 2px -1px rgb(0 0 0 / 0.06)',
        'card-hover': '0 4px 12px 0 rgb(0 0 0 / 0.10), 0 2px 4px -1px rgb(0 0 0 / 0.06)',
        panel: '0 0 0 1px rgb(0 0 0 / 0.05), 0 4px 16px 0 rgb(0 0 0 / 0.08)',
      },
      animation: {
        'fade-in': 'fadeIn 0.15s ease-out',
        'slide-up': 'slideUp 0.2s ease-out',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
      },
    },
  },
  plugins: [],
}

export default config
