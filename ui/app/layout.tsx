import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "InfraPilot",
  description: "Plain-English infrastructure requests to reviewed Terraform plans",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-stone-50 text-stone-900 antialiased">{children}</body>
    </html>
  );
}
