export type MonthTotals = { sales: number; productCost: number };

/** Percentage changes, for example 5 means 5% higher. */
export type Changes = { price: number; quantity: number; cost: number };

export const NO_CHANGES: Changes = { price: 0, quantity: 0, cost: 0 };

/** Gross profit for one month after the changes: sales minus product cost. */
export function profitAfter(month: MonthTotals, changes: Changes): number {
  const sales = month.sales * (1 + changes.price / 100);
  const cost = month.productCost * (1 + changes.cost / 100);
  return (sales - cost) * (1 + changes.quantity / 100);
}
