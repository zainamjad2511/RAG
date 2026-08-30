// Temporary static content for Phase 2 (visual-parity shell only).
// Replaced by real GET /sessions, GET /documents, and live SSE data in
// Phase 3/4 - see docs/frontend-implementation-checklist.md.

import type { Citation } from "@/components/CitationChip";

export interface MockConversation {
  id: string;
  title: string;
  group: "Today" | "Previous 7 days";
  question: string;
  answer: string;
  citations: Citation[];
}

export const MOCK_CONVERSATIONS: MockConversation[] = [
  {
    id: "dental",
    title: "Dental premium for employee-only coverage",
    group: "Today",
    question: "What's the monthly premium for employee-only dental coverage?",
    answer:
      "Under the standard PPO dental plan, employee-only coverage costs **$14.60 per month**, fully deducted pre-tax from your paycheck [1]. If you upgrade to the enhanced orthodontia rider, that rises to $21.35/month [2].",
    citations: [
      { n: 1, doc: "Dental & Vision Benefits Guide.pdf", page: 4 },
      { n: 2, doc: "Dental & Vision Benefits Guide.pdf", page: 6 },
    ],
  },
  {
    id: "401k",
    title: "401(k) employer matching formula",
    group: "Previous 7 days",
    question: "How does 401(k) employer matching work?",
    answer:
      "The company matches 100% of your contributions up to the first 3% of your salary, then 50% of the next 2% — meaning a full match requires you to contribute at least **5% of salary** [1]. Matching contributions vest immediately [2].",
    citations: [
      { n: 1, doc: "401(k) Plan Summary.pdf", page: 2 },
      { n: 2, doc: "401(k) Plan Summary.pdf", page: 3 },
    ],
  },
  {
    id: "remote",
    title: "Remote work eligibility requirements",
    group: "Previous 7 days",
    question: "Am I eligible for remote work?",
    answer:
      "Employees are eligible for remote work after completing a **90-day onboarding period**, provided their role is designated remote-eligible by their manager and HR [1]. Fully remote employees must maintain a reliable internet connection and be available during core hours, 10am–3pm in their local time zone [2].",
    citations: [
      { n: 1, doc: "Remote Work Policy.pdf", page: 1 },
      { n: 2, doc: "Remote Work Policy.pdf", page: 3 },
    ],
  },
  {
    id: "pto",
    title: "PTO carryover policy for 2026",
    group: "Previous 7 days",
    question: "What's the PTO carryover limit for 2026?",
    answer:
      "You can carry over up to **40 hours** of unused PTO into the next calendar year. Anything beyond that is forfeited on January 1st, unless your state requires otherwise [1].",
    citations: [{ n: 1, doc: "PTO Policy 2026.pdf", page: 2 }],
  },
  {
    id: "acme",
    title: "Vendor contract renewal terms",
    group: "Previous 7 days",
    question: "Summarize the Acme Supply contract renewal terms.",
    answer:
      "I couldn't find enough information to answer that confidently. The uploaded contract appears to be a scanned image with no extractable text, so it isn't searchable yet — try re-uploading a text-based PDF, or ask about a different document.",
    citations: [],
  },
];

export interface MockDocument {
  name: string;
  type: "pdf" | "csv";
  status: "ready" | "processing" | "failed";
  size: string;
  uploaded: string;
  error?: string;
}

export const MOCK_DOCUMENTS: MockDocument[] = [
  { name: "Employee Handbook 2026.pdf", type: "pdf", status: "ready", size: "2.4 MB", uploaded: "Aug 12" },
  { name: "Dental & Vision Benefits Guide.pdf", type: "pdf", status: "ready", size: "1.1 MB", uploaded: "Aug 12" },
  { name: "401(k) Plan Summary.csv", type: "csv", status: "ready", size: "860 KB", uploaded: "Aug 14" },
  { name: "Remote Work Policy.pdf", type: "pdf", status: "processing", size: "640 KB", uploaded: "just now" },
  {
    name: "Vendor Contract – Acme Supply.pdf",
    type: "pdf",
    status: "failed",
    size: "3.2 MB",
    uploaded: "Aug 15",
    error: "Could not parse PDF (scanned image, no extractable text)",
  },
];
