"use client";

import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
} from "@dnd-kit/core";
import { restrictToWindowEdges } from "@dnd-kit/modifiers";
import { arrayMove, rectSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useId, type ReactNode } from "react";
import { Icon } from "@/components/ui/Icon";
import { closePopovers } from "@/components/ui/Popover";

// The dashboard's rearrangeable grid (WT-34 saves the order per owner through /api/me/layout).
// dnd-kit, with a keyboard sensor: focus a handle, Space to lift, arrows to move, Space to drop,
// Esc to cancel; every step is announced. Only the handle starts a drag, so text in a panel
// stays selectable and its controls stay clickable.

export type GridItem = { id: string; title: string; span?: 1 | 2; render: (handle: ReactNode) => ReactNode };

function Cell({ item }: { item: GridItem }) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: item.id });
  const handle = (
    <button
      ref={setActivatorNodeRef}
      type="button"
      aria-label={`Move ${item.title}`}
      {...attributes}
      {...listeners}
      className="inline-flex size-7 cursor-grab touch-none items-center justify-center rounded-control text-muted hover:bg-dune hover:text-ink-soft active:cursor-grabbing"
    >
      <Icon name="grip" />
    </button>
  );
  return (
    <div
      ref={setNodeRef}
      data-grid-item={item.id}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      className={`min-w-0 ${isDragging ? "relative z-10 opacity-90 shadow-overlay" : ""}`}
    >
      {item.render(handle)}
    </div>
  );
}

export function DragGrid({ items, order, onReorder, label }: { items: GridItem[]; order: string[]; onReorder: (order: string[]) => void; label: string }) {
  // A stable id keeps dnd-kit's aria-describedby the same on the server and the client.
  const dndId = useId();
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const byId = new Map(items.map((i) => [i.id, i]));
  const ordered = [...order.filter((id) => byId.has(id)), ...items.map((i) => i.id).filter((id) => !order.includes(id))];
  const title = (id: string | number) => byId.get(String(id))?.title ?? String(id);
  const position = (id: string | number) => `${ordered.indexOf(String(id)) + 1} of ${ordered.length}`;
  const announcements: Announcements = {
    onDragStart: ({ active }) => `Picked up ${title(active.id)}, position ${position(active.id)}.`,
    onDragOver: ({ active, over }) => (over ? `${title(active.id)} is over position ${position(over.id)}.` : `${title(active.id)} is no longer over a position.`),
    onDragEnd: ({ active, over }) => (over ? `Dropped ${title(active.id)} at position ${position(over.id)}.` : `Dropped ${title(active.id)}.`),
    onDragCancel: ({ active }) => `Moving ${title(active.id)} was cancelled.`,
  };
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    onReorder(arrayMove(ordered, ordered.indexOf(String(active.id)), ordered.indexOf(String(over.id))));
  };
  return (
    <DndContext
      id={dndId}
      sensors={sensors}
      collisionDetection={closestCenter}
      modifiers={[restrictToWindowEdges]}
      onDragStart={closePopovers}
      onDragEnd={onDragEnd}
      accessibility={{
        announcements,
        screenReaderInstructions: { draggable: "To move a panel, press Space, use the arrow keys, then press Space again to drop it. Esc cancels." },
      }}
    >
      <SortableContext items={ordered} strategy={rectSortingStrategy}>
        <div role="list" aria-label={label} className="grid gap-4 lg:grid-cols-2">
          {ordered.map((id) => {
            const item = byId.get(id);
            return item ? (
              <div role="listitem" key={id} className={`min-w-0 ${item.span === 2 ? "lg:col-span-2" : ""}`}>
                <Cell item={item} />
              </div>
            ) : null;
          })}
        </div>
      </SortableContext>
    </DndContext>
  );
}
