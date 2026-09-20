import { notFound } from "next/navigation";
import { getCase, getEvidence, listResultsForCase } from "@/lib/api";
import { CaseDetail } from "@/components/CaseDetail";

export default async function CaseDetailPage({ params }: PageProps<"/cases/[caseId]">) {
  const { caseId } = await params;
  const caseRecord = await getCase(caseId);
  if (!caseRecord) notFound();

  const auditHistory = await listResultsForCase(caseId);
  const latestResult = auditHistory[0] ?? null;
  const evidence = latestResult ? await getEvidence(latestResult.id) : null;

  return <CaseDetail caseRecord={caseRecord} evidence={evidence} auditHistory={auditHistory} />;
}
