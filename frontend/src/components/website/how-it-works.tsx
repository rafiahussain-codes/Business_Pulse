import { Container } from "@/components/ui/container";
import { STEPS } from "@/content/website";
import { EXPECTED_COLUMNS } from "@/lib/check-csv";

export function HowItWorks() {
  return (
    <section id="how" className="bg-ink text-white">
      <Container className="grid items-center gap-x-[72px] gap-y-10 py-[clamp(56px,8vw,104px)] md:grid-cols-2">
        <div className="flex flex-col gap-6">
          <h2 className="text-[clamp(30px,4vw,50px)]">Your shop already has the file</h2>
          <p className="text-[19px] text-line">
            Export your orders from Shopify, WooCommerce or your own sheet. That one file is all we need. You do not have to type any numbers.
          </p>
          <ol className="flex list-decimal flex-col gap-3.5 pl-[22px] text-line">
            {STEPS.map((step) => (
              <li key={step.title}>
                <b className="text-white">{step.title}</b> {step.text}
              </li>
            ))}
          </ol>
        </div>
        <div className="flex flex-col gap-4 rounded-[18px] bg-white p-[clamp(20px,3vw,32px)] text-ink">
          <h3 className="text-[22px]">What we look for in your file</h3>
          <ul className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-x-6">
            {EXPECTED_COLUMNS.map((column) => (
              <li key={column} className="border-t border-line py-[11px]">
                {column}
              </li>
            ))}
          </ul>
          <p className="text-muted">
            No product cost in your file? You still see sales, products and channels. Only profit stays hidden.
          </p>
        </div>
      </Container>
    </section>
  );
}
