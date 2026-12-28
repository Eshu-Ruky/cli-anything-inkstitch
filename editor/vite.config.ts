/// <reference types="vitest/config" />
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import pkg from './package.json' with { type: 'json' };

// `editor install` writes each site's title and description into the built page; local work gets these.
const pageHead = (): Plugin => ({
  name: 'page-head',
  apply: 'serve',
  transformIndexHtml: (html) => html.replace('%EDITOR_TITLE%', 'Design Studio').replace('%EDITOR_DESCRIPTION%', 'Embroidery editor'),
});

// Relative base so the build runs from any GitHub Pages path (routes use the URL hash).
export default defineConfig({
  base: './',
  plugins: [react(), pageHead()],
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  server: { port: 5182, strictPort: true },
  preview: { port: 5182, strictPort: true },
  worker: { format: 'es' },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    // Engine tests do real geometry; leave headroom for a busy machine.
    testTimeout: 20000,
  },
});
