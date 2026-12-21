/*
 * Content for the public site. Path facts mirror backend/palestrix/academy_catalog.py
 * (module counts include the capstone); people and scores are the demo fixtures' sample data.
 */
export type PathKey = "soc" | "web" | "net" | "dfir";

export const GLYPHS: Record<PathKey, string> = {
  soc: `<circle cx="24" cy="24" r="18"/><circle cx="24" cy="24" r="10"/><path d="M24 24 L37 11"/><path d="M24 6v4M24 38v4M6 24h4M38 24h4"/><circle cx="31" cy="29" r="1.6"/>`,
  web: `<rect x="5" y="9" width="38" height="30" rx="3"/><path d="M5 16h38"/><path d="M17 23l-5 4 5 4M31 23l5 4-5 4M26 21l-4 12"/>`,
  net: `<path d="M10 12 L24 24 L38 12 M10 36 L24 24 L38 36 M10 12 V36"/><circle cx="10" cy="12" r="3"/><circle cx="38" cy="12" r="3"/><circle cx="24" cy="24" r="3"/><circle cx="10" cy="36" r="3"/><circle cx="38" cy="36" r="3"/><path d="M31 5 V43" stroke-dasharray="2 3"/>`,
  dfir: `<circle cx="20" cy="21" r="15"/><circle cx="20" cy="21" r="3.5"/><path d="M8 17a13 13 0 0 1 9-8"/><circle cx="33" cy="33" r="7"/><path d="M38 38 L44 44"/>`,
};

export const PATHS: { key: PathKey; slug: string; title: string; blurb: string; short: string; modules: number; hours: number }[] = [
  { key: "soc", slug: "soc-analyst", title: "SOC Analyst", blurb: "From the first alert of a shift to a 48-hour incident capstone.", short: "Alerts, triage and the life of an incident", modules: 14, hours: 38 },
  { key: "web", slug: "web-exploitation", title: "Web Exploitation", blurb: "HTTP, injection and access control, ending in a four-bug chain to a shell.", short: "Find and fix the bugs behind web apps", modules: 12, hours: 30 },
  { key: "net", slug: "network-defense", title: "Network Defense", blurb: "Segmentation, Suricata and NetFlow, then hold a live network for 24 hours.", short: "Segment, filter and watch a network", modules: 10, hours: 26 },
  { key: "dfir", slug: "digital-forensics", title: "Digital Forensics", blurb: "Evidence handling to memory analysis, closing on a full case from image to report.", short: "Disks, memory and logs", modules: 11, hours: 32 },
];

/** The academy view reads this to open the path chosen during onboarding. */
export const START_PATH_KEY = "palestrix.academy.start";

export function Glyph({ k, className, size = 48 }: { k: PathKey; className?: string; size?: number }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: GLYPHS[k] }} />
  );
}
