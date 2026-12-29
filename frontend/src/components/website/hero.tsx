import { Container } from "@/components/ui/container";
import { FileDrop } from "./file-drop";
import { SampleReport } from "./sample-report";

export function Hero() {
  return (
    <section id="try" className="bg-tint">
      <Container className="grid items-center gap-x-[72px] gap-y-11 pt-[clamp(20px,3vw,40px)] pb-[clamp(44px,6vw,84px)] lg:grid-cols-[1.1fr_1fr]">
        <div className="flex min-w-0 flex-col gap-4">
          <h1 className="text-[clamp(34px,4.2vw,54px)]">
            See what is really happening in your business, <span className="text-brand">and why</span>
          </h1>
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
