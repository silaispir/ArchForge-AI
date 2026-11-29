import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { rollupOptions: { output: { manualChunks: { 'react-core': ['react', 'react-dom', 'react-router-dom'] } } } },
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: process.env.ARCHFORGE_API_TARGET ?? 'http://127.0.0.1:8010', ws: true } },
  },
});
