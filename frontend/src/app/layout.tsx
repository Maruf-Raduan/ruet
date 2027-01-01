import type { Metadata } from "next";
import "@fontsource-variable/anek-bangla/wdth.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Golden Hour",
  description: "Trace and freeze stolen money across five banks",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
