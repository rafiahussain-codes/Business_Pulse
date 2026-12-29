import type { Metadata } from "next";
import { DashboardDemo } from "@/components/website/demo/dashboard-demo";
import { Faq } from "@/components/website/faq";
import { Hero } from "@/components/website/hero";
import { HowItWorks } from "@/components/website/how-it-works";
import { SiteFooter } from "@/components/website/site-footer";
import { SiteHeader } from "@/components/website/site-header";

export const metadata: Metadata = {
  title: "Selnum: see what is happening in your business, and why",
};

export default function WebsitePage() {
  return (
    <>
      <SiteHeader />
      <main>
        <Hero />
        <DashboardDemo />
        <HowItWorks />
        <Faq />
      </main>
      <SiteFooter />
    </>
  );
}
