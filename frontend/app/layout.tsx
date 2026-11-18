import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CodeAtlas — Code Intelligence & Reasoning",
  description:
    "Deterministic code intelligence, semantic retrieval, and verified LLM reasoning for software repositories.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full dark">
      <body className="min-h-full flex flex-col bg-background text-foreground antialiased font-sans">
        {children}
      </body>
    </html>
  );
}
