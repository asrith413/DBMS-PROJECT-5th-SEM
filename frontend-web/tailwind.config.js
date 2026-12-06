/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#090b0f',
          900: '#0f131a',
          850: '#141923',
          800: '#1a212e',
          750: '#212a3a',
          700: '#2a3548',
        },
        cyan: {
          300: '#fcd34d',
          400: '#f59e0b',
          500: '#d97706',
        },
      },
      boxShadow: {
        panel: '0 10px 30px rgba(0, 0, 0, 0.28)',
        focus: '0 0 0 3px rgba(245, 158, 11, 0.2)',
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Space Grotesk"', '"IBM Plex Sans"', 'ui-sans-serif', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
}
