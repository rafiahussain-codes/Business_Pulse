import Link from "next/link";
import { buttonClass } from "@/components/ui/button";
import { Container } from "@/components/ui/container";

export function SiteHeader() {
  return (
    <header>
      <Container className="flex items-center justify-between gap-4 py-4">
        <b className="text-xl tracking-[-0.02em]">BusinessPulse</b>
        <nav aria-label="Main" className="hidden gap-[30px] sm:flex">
          <a href="#live">Live demo</a>
          <a href="#how">How it works</a>
          <a href="#faq">Questions</a>
          <Link href="/dashboard">My results</Link>
        </nav>
        <a href="#try" className={buttonClass()}>
          Upload sales file
        </a>
      </Container>
    </header>
  );
}
