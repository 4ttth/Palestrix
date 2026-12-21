import "@fontsource-variable/schibsted-grotesk";
import "@fontsource-variable/jetbrains-mono";
import "@/components/site/site.css";
import { DotField } from "@/components/site/dot-field";

/* Auth gateway in the public site's world; each page brings its own artwork panel. */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="px-site auth">
      <DotField />
      {children}
    </div>
  );
}
