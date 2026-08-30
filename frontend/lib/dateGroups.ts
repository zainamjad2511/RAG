export type RecencyGroup = "Today" | "Previous 7 days" | "Older";

export function recencyGroup(iso: string): RecencyGroup {
  const now = new Date();
  const d = new Date(iso);
  if (d.toDateString() === now.toDateString()) return "Today";
  const diffDays = (now.getTime() - d.getTime()) / 86_400_000;
  return diffDays <= 7 ? "Previous 7 days" : "Older";
}
