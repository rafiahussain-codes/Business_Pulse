/** Text of the public website. Figures come from the two sample stores. */

export const QUESTIONS = ["Why?", "What to do?", "Did it work?"] as const;

type Answer = { headline: string; detail: string };
export type SampleStore = {
  label: string;
  headline: string;
  /** Change in percent, against the period named in `comparedWith`. */
  salesChange: number;
  profitChange: number;
  /** Profit kept from every 100 rupees sold, now and before. */
  kept: number;
  keptBefore: number;
  comparedWith: string;
  answers: Answer[];
};

const CHECK_LATER: Answer = {
  headline: "You check after a month",
  detail: "Save your decision. Upload a new file later and we compare the results before and after.",
};

export const SAMPLE_STORES: SampleStore[] = [
  {
    label: "Sales are growing",
    headline: "Sales up 25%, profit up only 16%",
    salesChange: 25,
    profitChange: 16,
    kept: 39.9,
    keptBefore: 42.9,
    comparedWith: "the three months before",
    answers: [
      {
        headline: "Discounts grew, most of all on one channel",
        detail:
          "Discounts went from 7.3% to 9.4% of sales. The marketplace gives 16.1%, and 16% of its orders come back.",
      },
      {
        headline: "Cut marketplace discounts first",
        detail: "Halving them is worth about PKR 38,206 a month, if sales hold.",
      },
      CHECK_LATER,
    ],
  },
  {
    label: "Sales are falling",
    headline: "Sales down 10%, profit down 33%",
    salesChange: -10,
    profitChange: -33,
    kept: 30.2,
    keptBefore: 40.8,
    comparedWith: "the same months last year",
    answers: [
      {
        headline: "Discounts doubled and products cost more",
        detail: "Discounts went from 7.2% to 15.6% of sales. The same products cost 11.1% more to buy.",
      },
      {
        headline: "Bring discounts back down first",
        detail: "That is worth about PKR 31,532 a month, if sales hold.",
      },
      CHECK_LATER,
    ],
  },
];

export const STEPS = [
  { title: "Upload.", text: "Your column names can be different." },
  { title: "We check.", text: "Missing or wrong values are shown to you, never guessed." },
  { title: "You see it.", text: "Profit, reasons and next steps in plain words." },
];

export const FAQ = [
  {
    question: "Which files work?",
    answer:
      "A CSV with one row for each item sold: Shopify or WooCommerce exports, or your own sheet. It needs 6 to 36 months of sales and up to 5,000 rows.",
  },
  {
    question: "What if I do not have product costs?",
    answer:
      "You still see sales, products and channels. Profit stays hidden, because we never guess a cost.",
  },
  {
    question: "Does profit include delivery and ads?",
    answer:
      "In the dashboard, profit is sales minus product cost, because sales files do not hold the rest.",
  },
  {
    question: "Do I need to understand charts?",
    answer: "No. Every screen opens with a plain sentence that says what happened and what to do.",
  },
];
