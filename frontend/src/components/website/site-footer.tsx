import { buttonClass } from "@/components/ui/button";
import { Container } from "@/components/ui/container";

/** Last call to action, then the footer. */
export function SiteFooter() {
  return (
    <footer>
      <div className="bg-brand text-white">
        <Container className="flex flex-wrap items-center justify-between gap-x-12 gap-y-6 py-[clamp(48px,6vw,84px)]">
          <h2 className="max-w-[700px] flex-[1_1_300px] text-[clamp(30px,4vw,50px)]">Stop guessing. Let your sales file tell you.</h2>
          <a href="#try" className={buttonClass("white", "text-lg")}>
            Upload sales file
          </a>
        </Container>
      </div>
      <Container className="flex flex-wrap justify-between gap-x-8 gap-y-2.5 pt-7 pb-9 text-[15px] text-muted">
        <b className="text-ink">Selnum</b>
        <span>Sample data: two test stores, amounts in PKR.</span>
        <a href="/privacy">Privacy</a>
      </Container>
    </footer>
  );
}
