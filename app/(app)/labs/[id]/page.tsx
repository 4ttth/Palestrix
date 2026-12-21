import { LabView } from "./view";
import { DEMO } from "@/lib/demo/api";
import { LAB_IDS } from "@/lib/demo/fixtures";

/* The works.ssecka.tech demo is a static export: it pre-renders the sample instances. A normal build renders on demand. */
export function generateStaticParams() {
  return DEMO ? LAB_IDS.map((id) => ({ id })) : [];
}

export const metadata = { title: "Active lab" };

export default async function LabPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <LabView instanceId={id} />;
}
