/** Text of the dashboard demo on the website. Figures come from the falling sample store. */

export const KEY_FIGURES = [
  { label: "Sales a month", value: "315,451", change: "9.8% lower" },
  { label: "Profit a month", value: "95,341", change: "33.2% lower" },
  { label: "Kept from every 100", value: "30.2", change: "was 40.8" },
  { label: "Delivered orders", value: "232", change: "was 241" },
];

export const PROBLEMS = [
  {
    title: "Discounts have doubled",
    monthlyValue: 31165,
    why: "They went from 7.2% to 15.6% of sales in a year.",
    action: "End the offers that did not bring extra orders. Keep the rest for slow products.",
  },
  {
    title: "Products cost you 11.1% more",
    monthlyValue: 22057,
    why: "All 13 products went up compared with last year.",
    action: "Get one more supplier quote. If costs stay high, raise prices in small steps.",
  },
  {
    title: "Winter Jacket earns too little",
    monthlyValue: 2503,
    why: "You keep 21.5 of every 100 on it. The store average is 40.4.",
    action: "Try a 5% higher price and check sales after two weeks.",
  },
  {
    title: "Denim Jeans earn too little",
    monthlyValue: 1806,
    why: "You keep 23.6 of every 100 on them. The store average is 40.4.",
    action: "Try a 5% higher price and check sales after two weeks.",
  },
];

type SampleAnswer = { question: string; keywords: RegExp; answer: string };

/** Checked in this order: the most specific topics come first. */
export const SAMPLE_ANSWERS: SampleAnswer[] = [
  {
    question: "Where do returns come from?",
    keywords: /return|instagram|channel|website/,
    answer:
      "Instagram. 9.3% of its orders come back, against 6.6% on the website and 5.5% on marketplaces.",
  },
  {
    question: "Which product earns the most?",
    keywords: /product|best|most|earn/,
    answer: "Printed Lawn Suit. It made PKR 760,850 of profit in 24 months.",
  },
  {
    question: "Why did my profit fall?",
    keywords: /why|fall|down|drop|less/,
    answer:
      "From September to November you kept 30.2 of every 100 rupees sold. A year earlier it was 40.8. Higher product costs took 7.0 points and bigger discounts took 5.7. Better prices gave 2.3 back.",
  },
  {
    question: "What should I do first?",
    keywords: /first|should|\bdo\b|fix|discount/,
    answer:
      "Bring discounts back to their earlier level. They went from 7.2% to 15.6% of sales. Undoing that is worth about PKR 31,165 a month.",
  },
];

export function findSampleAnswer(question: string): string {
  const text = question.trim().toLowerCase();
  if (!text) return "Type a question first.";
  const match =
    SAMPLE_ANSWERS.find((item) => item.question.toLowerCase() === text) ??
    SAMPLE_ANSWERS.find((item) => item.keywords.test(text));
  return match?.answer ?? "This demo cannot answer that yet. Try one of the questions above.";
}
