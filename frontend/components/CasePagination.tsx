import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { CASE_LIST_PAGE_SIZES } from "@/lib/types";
import type { MaterialityStatus } from "@/lib/types";

// Gate 31 section 1: pure URL-driven controls (no client state, no JS
// required) - matches the Server Components default used everywhere else
// in this app. Changing status or page size always resets to page 1 so a
// narrower filter never strands the viewer on an out-of-range page.
export function CasePagination({
  incidentId,
  activeStatus,
  page,
  pageSize,
  totalPages,
  filteredCount,
}: {
  incidentId: string;
  activeStatus?: MaterialityStatus;
  page: number;
  pageSize: number;
  totalPages: number;
  filteredCount: number;
}) {
  function href(overrides: { page?: number; pageSize?: number }): string {
    const params = new URLSearchParams();
    if (activeStatus) params.set("status", activeStatus);
    params.set("page", String(overrides.page ?? page));
    params.set("page_size", String(overrides.pageSize ?? pageSize));
    return `/incidents/${incidentId}/cases?${params.toString()}`;
  }

  const disabledButton = buttonVariants({ variant: "outline", size: "sm" }) + " pointer-events-none opacity-50";
  const enabledButton = buttonVariants({ variant: "outline", size: "sm" });

  return (
    <div className="flex flex-wrap items-center justify-between gap-4 text-sm">
      <p className="text-muted-foreground">
        Page {page} of {totalPages} · {filteredCount} case{filteredCount === 1 ? "" : "s"} matching this filter
      </p>
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2 text-muted-foreground">
          <span>Rows per page:</span>
          {CASE_LIST_PAGE_SIZES.map((size) => (
            <Link
              key={size}
              href={href({ pageSize: size, page: 1 })}
              className={size === pageSize ? "font-semibold text-foreground underline" : "hover:underline"}
            >
              {size}
            </Link>
          ))}
        </div>
        <div className="flex items-center gap-2">
          {page > 1 ? (
            <Link href={href({ page: page - 1 })} className={enabledButton}>
              Previous
            </Link>
          ) : (
            <span className={disabledButton}>Previous</span>
          )}
          {page < totalPages ? (
            <Link href={href({ page: page + 1 })} className={enabledButton}>
              Next
            </Link>
          ) : (
            <span className={disabledButton}>Next</span>
          )}
        </div>
      </div>
    </div>
  );
}
