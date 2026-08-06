import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "DocSight MENA — Review",
  description: "Bilingual Arabic-English invoice extraction review UI.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" dir="ltr">
      <body>
        <a href="#main-content" className="skip-link">
          Skip to content
        </a>
        <div className="app-shell">
          <header className="app-header">
            <h1>
              <Link href="/">DocSight MENA</Link>
            </h1>
            <span className="tagline">Invoice extraction review — v0.1 demo</span>
          </header>
          <main id="main-content" className="app-main">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
