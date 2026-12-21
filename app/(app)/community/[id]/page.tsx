import { WriteupView } from "./view";
import { DEMO } from "@/lib/demo/api";
import { WRITEUP_IDS } from "@/lib/demo/fixtures";

/* The works.ssecka.tech demo is a static export: it pre-renders the sample writeups. A normal build renders on demand. */
export function generateStaticParams() {
  return DEMO ? WRITEUP_IDS.map((id) => ({ id })) : [];
}

export const metadata = { title: "Writeup" };

export default async function WriteupPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <WriteupView id={id} />;
}
