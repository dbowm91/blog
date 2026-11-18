import { defineConfig } from 'vite';
import { resolve } from 'path';

// `import.meta.glob` gives every module its own chunk, and a public page
// then asks for eighteen of them: eighteen requests for thirty kilobytes.
// The modules are grouped by who asks for them instead — the ones the public
// pages share, and the ones a public page shares with the admin — so a
// reader's page asks for five files rather than eighteen, and the admin
// pages do not carry the public site's modules with them.
//
// The shared helpers keep a chunk to themselves. Everything imports them,
// so a chunk that held them would have to be fetched before any other
// chunk could run — and the admin's editor, which needs nothing else,
// would wait for the whole group to arrive before it could start.
// The Flask app the dev server proxies to. DEVLOG_BASE_URL points it at
// whichever port the app is actually running on, which is not always the
// one the project documents.
const FLASK_TARGET = process.env.DEVLOG_BASE_URL || 'http://localhost:5000';

const SHARED_UTILS = ['shared/utils.js'];

const APP_SHARED = [
  'shared/nav-dropdown.js',
  'shared/toast.js',
  'shared/color-scheme.js',
  'shared/mobile-menu.jsx',
];

const SITE = [
  'public/share.js',
  'public/lightbox.js',
  'public/toc.js',
  'public/code-copy.js',
  'public/anchor-links.js',
  'public/search.js',
  'public/command-palette.js',
  'public/shell.js',
  'shared/lazy-load.js',
  'shared/prefetch.js',
];

function chunkFor(id) {
  const marker = '/app/static/js/';
  const at = id.indexOf(marker);
  if (at === -1) return undefined;
  const rel = id.slice(at + marker.length);
  if (SHARED_UTILS.includes(rel)) return 'shared-utils';
  if (APP_SHARED.includes(rel)) return 'app-shared';
  if (SITE.includes(rel)) return 'site';
  return undefined;
}

export default defineConfig({
  base: '/static/dist/',
  root: resolve(__dirname, 'app/static'),
  build: {
    outDir: 'dist',
    assetsDir: '',
    manifest: true,
    rollupOptions: {
      input: {
        main: resolve(__dirname, 'app/static/js/main.js'),
        prism: resolve(__dirname, 'app/static/js/prism.js'),
      },
      output: {
        manualChunks: chunkFor,
      },
    },
  },
  plugins: [],
  server: {
    port: 3000,
    proxy: {
      '/': FLASK_TARGET,
    },
  },
  optimizeDeps: {
    esbuildOptions: {
      loader: {
        '.js': 'js',
        '.jsx': 'jsx',
        '.svg': 'text',
      },
      target: ['chrome100', 'edge100', 'firefox100', 'safari15'],
    },
  },
});
