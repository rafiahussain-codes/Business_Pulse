/** The admin page's tables. Every figure comes from the backend. */

export type Account = {
  email: string;
  joined: string;
  confirmed: boolean;
  decisions: number;
  files: { name: string; uploadedAt: string }[];
  signIns: number;
  lastSignIn: string | null;
  questions: number;
  inputTokens: number;
  outputTokens: number;
};

export type Event = {
  at: string;
  email: string | null;
  kind: string;
  detail: string;
  inputTokens: number;
  outputTokens: number;
  loginTokens: number;
};

export const day = (value: string) =>
  new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

const time = (value: string) =>
  new Date(value).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const number = (value: number) => value.toLocaleString("en-US");

const KINDS: Record<string, string> = {
  sign_up: "Signed up",
  sign_in: "Signed in",
  sign_in_failed: "Sign-in failed",
  sign_out: "Signed out",
  password_reset: "Changed password",
  upload: "Uploaded a file",
  ask: "Asked a question",
  data_deleted: "Deleted their data",
  account_deleted: "An account was deleted",
  error: "Error",
};

function Table({ head, rows, empty }: { head: string[]; rows: (string | number)[][]; empty: string }) {
  if (rows.length === 0) return <p className="text-muted">{empty}</p>;
  return (
    <div className="overflow-x-auto rounded-2xl border border-line-strong">
      <table className="w-full min-w-[640px] text-left text-[15px]">
        <thead className="bg-tint">
          <tr>
            {head.map((title) => (
              <th key={title} scope="col" className="px-4 py-3 font-medium">
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-t border-line align-top">
              {row.map((cell, column) => (
                <td key={column} className="px-4 py-3 whitespace-pre-line wrap-anywhere">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function UsersTable({ users }: { users: Account[] }) {
  return (
    <Table
      head={["Email", "Joined", "Last sign-in", "Sign-ins", "Files", "Decisions"]}
      empty="No accounts yet."
      rows={users.map((user) => [
        user.confirmed ? user.email : `${user.email}\n(email not confirmed)`,
        day(user.joined),
        user.lastSignIn ? time(user.lastSignIn) : "Not recorded",
        user.signIns,
        user.files.map((file) => `${file.name} (${day(file.uploadedAt)})`).join("\n") || "None",
        user.decisions,
      ])}
    />
  );
}

export function SignInsTable({ events }: { events: Event[] }) {
  return (
    <Table
      head={["When", "Email", "What happened", "Note", "AI tokens in this login"]}
      empty="No sign-ins recorded yet."
      rows={events.map((event) => [
        time(event.at),
        event.email ?? "Unknown",
        KINDS[event.kind] ?? event.kind,
        event.detail,
        event.kind === "sign_in" ? number(event.loginTokens) : "",
      ])}
    />
  );
}

export function TokensTables({ users, questions }: { users: Account[]; questions: Event[] }) {
  return (
    <>
      <h2 className="text-2xl">By user</h2>
      <Table
        head={["Email", "Questions", "Input tokens", "Output tokens", "Total"]}
        empty="No accounts yet."
        rows={users.map((user) => [
          user.email,
          user.questions,
          number(user.inputTokens),
          number(user.outputTokens),
          number(user.inputTokens + user.outputTokens),
        ])}
      />
      <h2 className="text-2xl">Each question</h2>
      <Table
        head={["When", "Email", "Answered by", "Input tokens", "Output tokens"]}
        empty="No questions recorded yet."
        rows={questions.map((event) => [
          time(event.at),
          event.email ?? "Unknown",
          event.detail,
          number(event.inputTokens),
          number(event.outputTokens),
        ])}
      />
    </>
  );
}

export function ActivityTable({ events }: { events: Event[] }) {
  return (
    <Table
      head={["When", "Email", "What happened", "Note"]}
      empty="Nothing recorded yet."
      rows={events.map((event) => [time(event.at), event.email ?? "—", KINDS[event.kind] ?? event.kind, event.detail])}
    />
  );
}
