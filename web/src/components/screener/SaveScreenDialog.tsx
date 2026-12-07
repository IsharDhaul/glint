"use client";

import Link from "next/link";
import { type FormEvent, useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { notify } from "@/components/ui/Toast";
import { ApiError } from "@/lib/api/client";
import { useSaveScreen } from "@/lib/api/hooks";
import type { components } from "@/lib/api/types";
import type { Screen } from "@/lib/screen/types";

/** Save the screen on the page under a name. A saved screen runs again on every new build. */
export function SaveScreenDialog({ open, onOpenChange, screen }: { open: boolean; onOpenChange: (open: boolean) => void; screen: Screen }) {
  const [name, setName] = useState(screen.name ?? "");
  const save = useSaveScreen();
  const id = useId();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || save.isPending) return;
    save.mutate(
      { name: trimmed, screen: { ...screen, name: trimmed } as components["schemas"]["Screen"] },
      {
        onSuccess: () => {
          onOpenChange(false);
          notify(`Saved ${trimmed}`, { description: "It is in Library, under Saved." });
        },
      },
    );
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Save this screen" description="A saved screen runs again on every new build and shows who joined and who dropped out.">
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor={id} className="text-label text-ink">
          Name
        </label>
        <input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" className="h-ctl w-full rounded-control border border-line-strong bg-well px-3 text-label text-ink" />
        {save.error && (
          <p role="alert" className="text-label text-neg">
            {save.error instanceof ApiError ? save.error.message : "The screen wasn't saved. Try again."}
          </p>
        )}
        <div className="flex items-center justify-end gap-2">
          <Link href="/saved" className="mr-auto text-label text-brand underline underline-offset-2">
            See saved screens
          </Link>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={!name.trim() || save.isPending}>
            Save screen
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
