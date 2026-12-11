import type { ReactNode } from "react";
import { NebulaShell } from "@/components/nebula/chat/NebulaShell";

export const metadata = { title: "Nebula · Glint" };

/** `/nebula` and `/nebula/<id>` share this shell, so the chat list stays mounted between chats (WT-72). */
export default function NebulaLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <NebulaShell />
      {children}
    </>
  );
}
