import type { Metadata } from "next";
import "@fontsource-variable/schibsted-grotesk";
import "@fontsource-variable/jetbrains-mono";
import "./globals.css";
import { DEMO } from "@/lib/demo/api";

export const metadata: Metadata = {
  title: {
    default: "PalestrIX",
    template: "%s | PalestrIX",
  },
  description:
    "Gamified cybersecurity training platform built on open source: ephemeral labs, a CTF arena, and structured learning paths for classrooms.",
  // demo build only: an icon served from the export, so browsers do not ask the host root for /favicon.ico
  ...(DEMO ? { icons: { icon: `${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/demo/icon.svg` } } : {}),
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}
