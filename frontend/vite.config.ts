import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/auth': 'http://127.0.0.1:8000',
      '/analyze-vcf': 'http://127.0.0.1:8000',
      '/civic': 'http://127.0.0.1:8000',
      '/db': 'http://127.0.0.1:8000',
      '/uploads': 'http://127.0.0.1:8000',
      '/audit': 'http://127.0.0.1:8000',
      '/admin': 'http://127.0.0.1:8000',
      '/jobs': 'http://127.0.0.1:8000',
      '/ml': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
    },
  },
});
