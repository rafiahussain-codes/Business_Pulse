import { Container } from "@/components/ui/container";
import { FileDrop } from "./file-drop";
import { SampleReport } from "./sample-report";

export function Hero() {
  return (
    <section id="try" className="bg-tint">
      <Container className="grid items-center gap-x-[72px] gap-y-11 pt-[clamp(36px,5vw,72px)] pb-[clamp(44px,6vw,84px)] lg:grid-cols-[1.1fr_1fr]">
        <div className="flex min-w-0 flex-col gap-[22px]">
          <h1 className="text-[clamp(36px,4.7vw,60px)]">See what is really happening in your business, and why</h1>
          <p className="max-w-[500px] text-[19px] text-muted">
            Sales good, average or falling? Upload your sales file. We find what changed, what caused it and what to do next.
          </p>
          <FileDrop />
        </div>
        <SampleReport />
      </Container>
    </section>
  );
}
