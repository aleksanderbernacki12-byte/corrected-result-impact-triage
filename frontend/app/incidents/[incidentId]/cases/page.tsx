import { notFound } from "next/navigation";
import { getCasesPage, getIncident } from "@/lib/api";
import { CaseFilterBar, CaseTable } from "@/components/CaseTable";
import { CasePagination } from "@/components/CasePagination";
import { buttonVariants } from "@/components/ui/button";
import type { CaseListPageSize, MaterialityStatus } from "@/lib/types";
import { CASE_LIST_PAGE_SIZES, MATERIALITY_STATUSES } from "@/lib/types";

function firstParam(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export default async function CaseListPage({ params, searchParams }: PageProps<"/incidents/[incidentId]/cases">) {
  const { incidentId } = await params;
  const { status: rawStatus, page: rawPage, page_size: rawPageSize } = await searchParams;

  const status = firstParam(rawStatus);
  const activeStatus = MATERIALITY_STATUSES.includes(status as MaterialityStatus) ? (status as MaterialityStatus) : undefined;

  const parsedPage = Number(firstParam(rawPage));
  const page = Number.isInteger(parsedPage) && parsedPage > 0 ? parsedPage : 1;

  const parsedPageSize = Number(firstParam(rawPageSize));
  const pageSize: CaseListPageSize = CASE_LIST_PAGE_SIZES.includes(parsedPageSize as CaseListPageSize)
    ? (parsedPageSize as CaseListPageSize)
    : 50;

  const incident = await getIncident(incidentId);
  if (!incident) notFound();

  // Server-side pagination + filtering (Gate 31 section 1): this fetches
  // exactly one page of case+result rows, never the full incident
  // population, no matter how large the incident is.
  const casePage = await getCasesPage(incidentId, { status: activeStatus, page, pageSize });

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Cases</h1>
          <p className="text-muted-foreground">
            {incident.name} · {casePage.total_count} cases
          </p>
        </div>
        <a
          href={`/incidents/${incidentId}/results/export${activeStatus ? `?status=${activeStatus}` : ""}`}
          download
          className={buttonVariants({ variant: "outline" })}
        >
          Export CSV
        </a>
      </div>
      <CaseFilterBar incidentId={incidentId} activeStatus={activeStatus} />
      <div className="overflow-x-auto rounded-md border">
        <CaseTable incident={incident} items={casePage.items} />
      </div>
      <CasePagination
        incidentId={incidentId}
        activeStatus={activeStatus}
        page={casePage.page}
        pageSize={casePage.page_size}
        totalPages={casePage.total_pages}
        filteredCount={casePage.filtered_count}
      />
    </div>
  );
}
