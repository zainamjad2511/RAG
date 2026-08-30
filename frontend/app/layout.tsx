import type { Metadata } from "next";
import { Inter, Outfit, JetBrains_Mono } from "next/font/google";
import Script from "next/script";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-inter" });
const outfit = Outfit({ subsets: ["latin"], weight: ["500", "600", "700"], variable: "--font-outfit" });
const jetbrainsMono = JetBrains_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-jbmono" });

export const metadata: Metadata = {
  title: "Aura",
  description: "Ask Aura about any document in your workspace.",
};

// Runs before React hydrates so a dark-default app never flashes light on
// load. Kept as a tiny inline script (not a React effect) specifically to
// run pre-paint - an effect only runs after the first paint, which is
// exactly the flash this exists to avoid.
const themeInitScript = `
(function () {
  try {
    var stored = localStorage.getItem("aura-theme");
    if (stored === "light" || stored === "dark") {
      document.documentElement.setAttribute("data-theme", stored);
    }
  } catch (e) {}
})();
`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${outfit.variable} ${jetbrainsMono.variable}`}
      // The pre-paint script below sets data-theme on this element from
      // localStorage before React hydrates - the server can never know
      // that value, so this attribute legitimately differs between server
      // and client render. Scoped to this one element/attribute only, not
      // a blanket suppression.
      suppressHydrationWarning
    >
      <body>
        <Script id="theme-init" strategy="beforeInteractive" dangerouslySetInnerHTML={{ __html: themeInitScript }} />
        {children}
      </body>
    </html>
  );
}
