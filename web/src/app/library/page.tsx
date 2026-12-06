import Link from "next/link";
import { LIBRARY_DOORS } from "@/components/layout/nav";
import { Backdrop } from "@/components/ui/Backdrop";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata = { title: "Library · Glint" };

// The Library's four doors (docs/design/HANDOFF.md §5). WT-51 adds recently opened items.
export default function LibraryPage() {
  return (
    <main>
      <PageHeader photo="library-old-growth" title="Library" lead="Your saved work, and the reference pages behind every number Glint shows." />
      <ul className="mx-auto grid w-full max-w-290 gap-5 px-4 pb-16 sm:grid-cols-2 sm:px-10">
        {LIBRARY_DOORS.map((d) => (
          <li key={d.href}>
            <Link href={d.href} className="group block rounded-tile">
              <Backdrop photo={d.photo} shade="side" sizes="(min-width: 40rem) 50vw, 100vw" className="rounded-tile ring-1 ring-line transition-shadow duration-150 ease-out group-hover:ring-line-strong">
                <div className="flex min-h-56 max-w-96 flex-col justify-end p-7">
                  <h2 className="font-display text-headline font-medium text-ink">{d.label}</h2>
                  <p className="mt-2 text-label text-ink">{d.what}</p>
                </div>
              </Backdrop>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
