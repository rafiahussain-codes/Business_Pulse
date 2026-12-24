import type { Metadata } from "next";
import { DashboardNav } from "@/components/dashboard/dashboard-nav";
import { ReportProvider } from "@/components/dashboard/report-provider";

export const metadata: Metadata = { title: { default: "Overview | BusinessPulse", template: "%s | BusinessPulse" } };

export default function DashboardLayout({ children }: LayoutProps<"/dashboard">) {
  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <DashboardNav />
      <main className="flex w-full max-w-[1180px] min-w-0 flex-col gap-7 p-[clamp(18px,3vw,44px)] lg:gap-[34px]">
        <ReportProvider>{children}</ReportProvider>
      </main>
    </div>
  );
}
