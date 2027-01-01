import type { Metadata } from "next";
import "@fontsource-variable/noto-sans-bengali";
import "@fontsource-variable/plus-jakarta-sans";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Golden Hour",
  description: "Trace and freeze stolen money across five banks",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
