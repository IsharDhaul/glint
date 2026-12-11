"use client";

// The free path (CHAT.md C6): under the composer, where the rule router (`ask()`, WT-59) would
// open the request with no model, as a link. With no key or the month's budget spent it is the
// answer. Reading it costs nothing: the presets, the stored pitches and the company search.

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import { ask, destination } from "@/lib/ask";

export type FreePath = { text: string; href: string; link: string };

/** The link's words: "Opens Adobe’s research report." becomes "Open Adobe’s research report". */
export function freeLink(says: string): string {
  const first = says.split(/(?<=\.)\s/)[0]!.replace(/\.$/, "");
  return first.startsWith("Opens ") ? `Open ${first.slice(6)}` : first;
}

const PREVIEW_MS = 280;

/** Where the text would open with no model, once typing pauses; null when the router has nowhere to send it. */
export function useFreePath(text: string): FreePath | null {
  const client = useQueryClient();
  const [path, setPath] = useState<FreePath | null>(null);
  const load = useRef(async () => {
    const [presets, pitches] = await Promise.all([
      client.fetchQuery({ queryKey: queryKeys.presets, queryFn: () => unwrap(api.GET("/api/presets")), staleTime: Infinity }).then((r) => r.presets),
      client
        .fetchQuery({ queryKey: queryKeys.pitches, queryFn: () => unwrap(api.GET("/api/pitches")), staleTime: Infinity })
        .then((r) => r.pitches)
        .catch(() => []),
    ]);
    const search = (q: string) => client.fetchQuery({ queryKey: queryKeys.search(q), queryFn: () => unwrap(api.GET("/api/search", { params: { query: { q } } })), staleTime: 60_000 }).then((r) => r.results);
    return { presets, pitches, search };
  });
  const t = text.trim();
  useEffect(() => {
    if (!t) return;
    let live = true;
    const timer = window.setTimeout(() => {
      void (async () => {
        const s = await load.current();
        const d = destination(await ask(t, s), s.pitches);
        if (live) setPath(d.href ? { text: t, href: d.href, link: freeLink(d.says) } : { text: t, href: "", link: "" });
      })().catch(() => undefined);
    }, PREVIEW_MS);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [t]);
  return path && path.text === t && path.href ? path : null;
}
