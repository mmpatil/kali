// Copies the pdf.js worker that matches the installed react-pdf into public/,
// so the browser can load it from /pdf.worker.min.mjs.
import { copyFileSync, mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';

const require = createRequire(import.meta.url);
try {
  const reactPdf = dirname(require.resolve('react-pdf/package.json'));
  const pdfjs = dirname(createRequire(join(reactPdf, 'index.js')).resolve('pdfjs-dist/package.json'));
  mkdirSync('public', { recursive: true });
  copyFileSync(join(pdfjs, 'build', 'pdf.worker.min.mjs'), join('public', 'pdf.worker.min.mjs'));
} catch (err) {
  console.warn('Could not copy the pdf.js worker:', err.message);
}
