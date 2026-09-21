import type { Metadata } from "next";
import Link from "next/link";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Corrected Result Impact Triage",
  description: "Retrospective materiality triage for corrected laboratory results",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <header className="border-b">
          <nav className="mx-auto flex w-full max-w-5xl items-center gap-6 px-6 py-3 text-sm">
            <Link href="/" className="font-semibold">
              Corrected Result Impact Triage
            </Link>
            <Link href="/dashboard" className="text-muted-foreground hover:text-foreground">
              Dashboard
            </Link>
          </nav>
          <div className="border-t bg-amber-50 dark:bg-amber-950/30">
            <p className="mx-auto w-full max-w-5xl px-6 py-1.5 text-xs font-medium text-amber-900 dark:text-amber-200">
              Retrospective analysis only. No clinical recommendation.
            </p>
          </div>
        </header>
        <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
