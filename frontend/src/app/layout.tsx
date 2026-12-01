import type { Metadata, Viewport } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "./globals.css";
import { Providers } from "@/components/providers/Providers";
import { Toaster } from "sonner";

export const metadata: Metadata = {
  title: "ServerMind — Control Room",
  description: "Local-first SSH control plane and MCP gateway for AI agents",
  applicationName: "ServerMind",
  icons: {
    icon: [{ url: "/favicon.svg", type: "image/svg+xml" }],
  },
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, statusBarStyle: "default", title: "ServerMind" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#F7F6F2",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="h-full overflow-hidden bg-canvas font-sans text-ink">
        <Providers>
          {children}
          <Toaster
            position="bottom-right"
            toastOptions={{
              className:
                "!rounded-2xl !border !border-line !bg-surface !text-ink !shadow-lift !font-sans",
            }}
          />
        </Providers>
      </body>
    </html>
  );
}
