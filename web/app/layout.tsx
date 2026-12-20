import { Analytics } from '@vercel/analytics/next';
import type { Metadata } from 'next';
import 'katex/dist/katex.min.css';
import './globals.css';

export const metadata: Metadata = {
  title: 'Kali – read research papers',
  description: 'Read, question and connect research papers.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      {/* Browser extensions (e.g. Grammarly) add attributes to <body> before React loads. */}
      <body suppressHydrationWarning>
        {children}
        {/* Vercel Web Analytics: counts visitors and page views. Does nothing when run locally. */}
        <Analytics />
      </body>
    </html>
  );
}
