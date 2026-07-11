"use client";

import * as React from "react";
import { format } from "date-fns";
import { parseApiDate } from "@/lib/utils";
import { JsonView } from "@/components/ui/json-view";

/**
 * Event identity → categorical hue (fixed assignment, never cycled).
 * The event-type text label is always rendered, so color never carries
 * identity alone.
 */
function eventColor(eventType: string): string {
  if (/fail|error|corrupt/i.test(eventType)) return "var(--series-6)";
  if (/^Workflow/i.test(eventType)) return "var(--series-1)";
  if (/^Activity/i.test(eventType)) return "var(--series-2)";
  if (/timer/i.test(eventType)) return "var(--series-3)";
  if (/signal|patch/i.test(eventType)) return "var(--series-5)";
  return "var(--status-neutral)";
}

export interface TimelineEvent {
  id: string;
  seq: number;
  event_type: string;
  payload: unknown;
  created_at?: string;
}

export function EventTimeline({ events }: { events: TimelineEvent[] }) {
  if (!events?.length) {
    return (
      <div className="py-6 text-center text-sm text-[var(--text-3)]">
        No events recorded yet.
      </div>
    );
  }
  return (
    <ol className="relative ml-2 border-l border-[var(--border-strong)]">
      {events.map((e) => (
        <li key={e.id} className="relative pb-5 pl-6 last:pb-1">
          <span
            aria-hidden
            className="absolute -left-[5px] top-1.5 h-[9px] w-[9px] rounded-full ring-4 ring-[var(--surface)]"
            style={{ backgroundColor: eventColor(e.event_type) }}
          />
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-mono text-xs text-[var(--text-3)]">#{e.seq}</span>
            <span className="text-sm font-medium text-[var(--text-1)]">
              {e.event_type}
            </span>
            {e.created_at && (
              <span className="text-xs tabular-nums text-[var(--text-3)]">
                {format(parseApiDate(e.created_at), "MMM d, HH:mm:ss.SSS")}
              </span>
            )}
          </div>
          <div className="mt-1">
            <JsonView data={e.payload} label="payload" />
          </div>
        </li>
      ))}
    </ol>
  );
}
