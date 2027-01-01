import type { CaseDetail, TimelineItem } from "@/lib/types";

/** Checks that only matter when they fail. */
const ROUTINE = ["WATCH_ACCOUNT", "LIST_REQUESTS"];

/** The steps an officer needs first. The service looks at a case again every few minutes, so
 * most of a long timeline repeats a decision or a check without any change. */
export function mainSteps({ timeline, decisions }: CaseDetail): TimelineItem[] {
  const corrected = new Set(decisions.filter((one) => one.corrections.length > 0).map((one) => one.id));
  const last = new Map<string, string>(); // The latest decision on each account, and the latest trace

  function isNews(subject: string, text: string): boolean {
    const changed = last.get(subject) !== text;
    last.set(subject, text);
    return changed;
  }

  return timeline.filter((item) => {
    if (item.kind === "TRACE") return isNews("trace", item.text);
    if (item.kind === "DECISION") {
      const changed = isNews(`decision ${item.subject}`, item.text);
      return changed || corrected.has(item.decision_id ?? 0);
    }
    if (item.failed) return true;
    return !item.is_empty && !ROUTINE.includes(item.type ?? "");
  });
}
