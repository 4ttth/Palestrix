import { AuthorSessionView } from "./view";
import { DEMO } from "@/lib/demo/api";

/* The works demo is a static export: it pre-renders one sample session. A normal build renders on demand. */
export function generateStaticParams() {
  return DEMO ? [{ id: "demo-author-1" }] : [];
}

export const metadata = { title: "Lab authoring" };

export default async function AuthorSessionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AuthorSessionView sessionId={id} />;
}
