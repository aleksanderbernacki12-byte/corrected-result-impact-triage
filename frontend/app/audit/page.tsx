import Link from "next/link";
import { notFound } from "next/navigation";
import { buttonVariants } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { auditFilterParams, listAuditEntries } from "@/lib/api";
import { fetchCurrentUser } from "@/lib/auth-api";
import { fieldClassName, formatUtcTimestamp } from "@/lib/utils";

function firstValue(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

export default async function AuditLogPage({ searchParams }: PageProps<"/audit">) {
  const user = await fetchCurrentUser();
  if (user?.role !== "admin") notFound();

  const params = await searchParams;
  const action = firstValue(params.action);
  const actorEmail = firstValue(params.actor_email);
  const page = Math.max(1, Number.parseInt(firstValue(params.page), 10) || 1);

  const auditPage = await listAuditEntries({ action, actorEmail, page });
  const filters = auditFilterParams({ action, actorEmail });
  const pageHref = (target: number) => {
    const query = new URLSearchParams(filters);
    query.set("page", String(target));
    return `/audit?${query}`;
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Audit log</h1>
          <p className="text-muted-foreground">
            {auditPage.total_count} entries · newest first · check the chain with{" "}
            <code className="font-mono">python -m app.cli verify-audit</code>
          </p>
        </div>
        <a href={`/audit/export?${filters}`} className={buttonVariants({ variant: "outline" })}>
          Export CSV
        </a>
      </div>

      <form className="flex flex-wrap items-end gap-3">
        <label className="space-y-1.5">
          <span className="text-sm font-medium">Action</span>
          <input name="action" defaultValue={action} placeholder="e.g. case.view" className={fieldClassName} />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium">User email</span>
          <input name="actor_email" defaultValue={actorEmail} className={fieldClassName} />
        </label>
        <button type="submit" className={buttonVariants()}>
          Filter
        </button>
      </form>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>#</TableHead>
            <TableHead>Time</TableHead>
            <TableHead>User</TableHead>
            <TableHead>Action</TableHead>
            <TableHead>Target</TableHead>
            <TableHead>Outcome</TableHead>
            <TableHead>IP</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {auditPage.items.map((entry) => (
            <TableRow key={entry.seq}>
              <TableCell className="font-mono">{entry.seq}</TableCell>
              <TableCell>{formatUtcTimestamp(entry.occurred_at)}</TableCell>
              <TableCell>{entry.actor_email}</TableCell>
              <TableCell className="font-mono">{entry.action}</TableCell>
              <TableCell>{entry.target_id ?? "—"}</TableCell>
              <TableCell>{entry.outcome}</TableCell>
              <TableCell className="font-mono">{entry.ip ?? "—"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>

      <div className="flex items-center gap-4 text-sm">
        {page > 1 && <Link href={pageHref(page - 1)}>← Newer</Link>}
        <span className="text-muted-foreground">
          Page {auditPage.page} of {auditPage.total_pages}
        </span>
        {page < auditPage.total_pages && <Link href={pageHref(page + 1)}>Older →</Link>}
      </div>
    </div>
  );
}
