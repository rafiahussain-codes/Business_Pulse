/**
 * Quick look at a sales file in the browser: columns and number of rows.
 * The full check is done by the data agent after the file is sent (see upload.ts).
 */

export const MAX_ROWS = 5000;

const COLUMN_PATTERNS: Record<string, RegExp> = {
  Date: /date|created/i,
  Product: /product|item|lineitem name|title/i,
  Quantity: /qty|quantity|units/i,
  Price: /price|rate/i,
  "Product cost": /cost/i,
  Discount: /discount/i,
  "Order status": /status/i,
  "Order number": /order.?(id|no|num)|^name$/i,
};

export const EXPECTED_COLUMNS = Object.keys(COLUMN_PATTERNS);

export type CsvCheck = { rowCount: number; missingColumns: string[] };

/** Splits CSV text into rows. Commas and line breaks inside quotes are kept. */
export function parseRows(text: string): string[][] {
  const clean = text.replace(/^\uFEFF/, "");
  const firstLine = clean.split(/\r?\n/, 1)[0];
  const separator = [";", "\t"].find((mark) => !firstLine.includes(",") && firstLine.includes(mark)) ?? ",";

  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;

  const endRow = () => {
    row.push(cell.trim());
    if (row.some((value) => value !== "")) rows.push(row);
    row = [];
    cell = "";
  };

  for (let i = 0; i < clean.length; i++) {
    const char = clean[i];
    if (char === '"') {
      if (quoted && clean[i + 1] === '"') {
        cell += '"';
        i++;
      } else {
        quoted = !quoted;
      }
    } else if (quoted) {
      cell += char;
    } else if (char === separator) {
      row.push(cell.trim());
      cell = "";
    } else if (char === "\n") {
      endRow();
    } else {
      cell += char;
    }
  }
  endRow();
  return rows;
}

export function checkCsv(text: string): CsvCheck {
  const [header = [], ...rows] = parseRows(text);
  return {
    rowCount: rows.length,
    missingColumns: EXPECTED_COLUMNS.filter(
      (column) => !header.some((name) => COLUMN_PATTERNS[column].test(name)),
    ),
  };
}

export function isCsvName(fileName: string): boolean {
  return /\.csv$/i.test(fileName);
}
