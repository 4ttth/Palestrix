import Link from "next/link";

export function BrandMark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 26 26" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
      <path d="M6 2.5H3.5a1 1 0 0 0-1 1v19a1 1 0 0 0 1 1H6M20 2.5h2.5a1 1 0 0 1 1 1v19a1 1 0 0 1-1 1H20" />
      <path d="M8 8l10 10M18 8L8 18" stroke="#8f9bff" />
      <circle cx="13" cy="13" r="2.2" fill="#07080b" stroke="#8f9bff" />
    </svg>
  );
}

export function Brand({ className = "brand", mark = true }: { className?: string; mark?: boolean }) {
  return (
    <Link className={className} href="/" aria-label="PalestrIX home">
      {mark && <BrandMark />}
      <span>Palestr<b>IX</b></span>
    </Link>
  );
}
