"use client";

import { useState } from "react";
import { Table, Td, Th, Tr } from "@/components/ui/Table";
import { ToggleGroup } from "@/components/ui/ToggleGroup";
import { Id } from "@/components/ui/Type";
import { eventLabel, eventSentence, type LedgerEvent } from "@/lib/fund";
import { formatCount, formatDate } from "@/lib/format";

type Show = "decisions" | "all";

/**
 * The fund's ledger (principle 12): append-only, hash-chained, newest first. One of the three
 * places a table is right (HANDOFF.md §5). Daily value records are most of the rows, so the
 * default view leaves them out; "Everything" shows them.
 */
export function Ledger({ events, verified }: { events: readonly LedgerEvent[]; verified: boolean }) {
  const [show, setShow] = useState<Show>("decisions");
  const [limit, setLimit] = useState(25);
  const rows = [...events].reverse().filter((e) => show === "all" || e.event_type !== "nav");
  const shown = rows.slice(0, limit);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup
          label="Ledger rows"
          value={show}
          onChange={(v) => {
            setShow(v);
            setLimit(25);
          }}
          options={[
            { value: "decisions", label: "Orders and changes" },
            { value: "all", label: "Everything" },
          ]}
        />
        <p className="text-meta text-muted" role="status">
          {formatCount(shown.length)} of {formatCount(rows.length)} records, newest first.{" "}
          {verified ? "The hash chain verifies: no record has been changed." : <span className="font-semibold text-neg">The hash chain does not verify. Run glint fund replay.</span>}
        </p>
      </div>
      <div tabIndex={0} role="group" aria-label="Ledger records, scrollable" className="max-h-[32rem] overflow-auto rounded-panel bg-paper shadow-card ring-1 ring-line">
        <Table scroll={false} caption="Fund ledger, newest first">
          <thead className="sticky top-0 z-10">
            <tr>
              <Th num>No.</Th>
              <Th>Session</Th>
              <Th>Record</Th>
              <Th>What happened</Th>
              <Th>Hash</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((e) => (
              <Tr key={e.seq}>
                <Td num className="num">
                  {formatCount(e.seq)}
                </Td>
                <Td className="num whitespace-nowrap">{e.session ? formatDate(e.session) : "—"}</Td>
                <Td crisp className="whitespace-nowrap">
                  {eventLabel(e)}
                </Td>
                <Td className="min-w-64">{eventSentence(e)}</Td>
                <Td>
                  <Id>{e.hash.slice(0, 10)}</Id>
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      </div>
      {rows.length > shown.length && (
        <button type="button" onClick={() => setLimit((n) => n + 50)} className="inline-flex h-ctl items-center rounded-control border border-line-strong bg-paper px-3 text-label text-ink-soft hover:border-ink-soft">
          Show 50 more
        </button>
      )}
    </div>
  );
}
