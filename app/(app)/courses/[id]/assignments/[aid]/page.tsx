import { AssignmentView } from "./view";
import { DEMO } from "@/lib/demo/api";
import { ASSIGNMENTS } from "@/lib/demo/fixtures";

/* The works.ssecka.tech demo is a static export: it pre-renders the sample assignments. A normal build renders on demand. */
export function generateStaticParams() {
  return DEMO
    ? Object.values(ASSIGNMENTS).flat().map((a) => ({ id: a.course_id, aid: a.id }))
    : [];
}

export const metadata = { title: "Assignment" };

export default async function AssignmentPage({
  params,
}: {
  params: Promise<{ id: string; aid: string }>;
}) {
  const { id, aid } = await params;
  return <AssignmentView courseId={id} assignmentId={aid} />;
}
