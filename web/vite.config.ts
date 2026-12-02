import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Kodda faqat nisbiy /api/... yoziladi. Dev rejimida Vite uni serverga yo'naltiradi.
// Boshqa kompyuterdagi server: API_URL=http://192.168.x.x:8000 npm run dev
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: { '/api': process.env.API_URL ?? 'http://127.0.0.1:8000' },
    // Qonun matni data/law/ dan olinadi (web/ dan tashqarida, bitta manba).
    fs: { allow: ['..'] },
  },
})
