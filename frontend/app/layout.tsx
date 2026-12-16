import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "HireSight AI | Intelligent Recruitment",
  description:
    "AI-powered recruitment platform for resume management and candidate matching.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
