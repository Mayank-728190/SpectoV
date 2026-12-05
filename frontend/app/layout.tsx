import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "NeuroRoute · Inference control plane",
  description:
    "Inspect actual adaptive computational pathways, evidence and resource usage.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
