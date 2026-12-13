import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "InfraPilot",
  description: "Plain-English infrastructure requests to reviewed Terraform plans",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-stone-50 text-stone-900 antialiased">
        <nav className="mx-auto flex max-w-3xl items-center gap-6 px-6 pt-6 text-sm">
          <span className="font-semibold">InfraPilot</span>
          <Link href="/">Chat</Link>
          <Link href="/history">History</Link>
          <Link href="/status">Status</Link>
          <Link href="/metrics">Metrics</Link>
        </nav>
        {children}
      </body>
    </html>
  );
}
