import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LocalizationKit",
  description: "Local-first localization workflow for internal projects",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased">
        {children}
      </body>
    </html>
  );
}
