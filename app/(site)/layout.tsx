import "@fontsource-variable/schibsted-grotesk";
import "@fontsource-variable/jetbrains-mono";
import "@/components/site/site.css";

/* The public landing page: its own visual world, scoped under .px-site so the app's theme is untouched. */
export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return <div className="px-site">{children}</div>;
}
