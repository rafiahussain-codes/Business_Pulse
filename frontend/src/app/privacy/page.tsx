import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Privacy | Selnum" };

const PARTS = [
  {
    title: "What we keep",
    text: "Your email, your password in scrambled form (it cannot be read back), the sales files you upload, the results worked out from them and the decisions you write down.",
  },
  {
    title: "Your sales file",
    text: "It is kept as you uploaded it. Remove customer names, phone numbers and addresses before uploading: Selnum does not need them.",
  },
  {
    title: "Who can see it",
    text: "Other users cannot. A Selnum administrator sees your email, when you joined, your file names and dates, how many decisions you saved, and the activity record. The people who run Selnum can also access the database where your data is kept. We do not sell your data.",
  },
  {
    title: "Other services",
    text: "Your data is stored with Neon, a database service, in Singapore. When the Ask page uses AI, your question, earlier answers and calculated results, with product names, are sent to Google Gemini.",
  },
  {
    title: "Activity record",
    text: "We note when you sign in or out, failed sign-ins, the kind of browser, uploads, and how many AI tokens each question used. We do not record what you asked. It is kept for 90 days, and removed with your account.",
  },
  {
    title: "Cookies",
    text: "One cookie keeps you signed in. It ends after 7 days, or after one day without use. No advertising or tracking cookies.",
  },
  {
    title: "Deleting",
    text: "In Settings you can delete your files and decisions, or your whole account. Copies the database service keeps for recovery can last a little longer. Data already sent to Google follows Google's own rules.",
  },
];

export default function PrivacyPage() {
  return (
    <main className="mx-auto flex w-full max-w-[680px] flex-col gap-7 px-5 py-10">
      <Link href="/" className="text-xl font-bold tracking-[-0.02em]">
        Selnum
      </Link>
      <h1 className="text-[36px]">Privacy</h1>
      {PARTS.map((part) => (
        <section key={part.title} className="flex flex-col gap-2">
          <h2 className="text-2xl">{part.title}</h2>
          <p className="text-muted">{part.text}</p>
        </section>
      ))}
    </main>
  );
}
