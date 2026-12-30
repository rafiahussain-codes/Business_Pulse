# AI agent for the Ask page

## Goal

The owner asks in their own words (English, Urdu or Roman Urdu) and gets a short answer to
that question only. Gemini chooses which Python function to call. Python calculates every
figure.

## Features

Simple questions (the suggested buttons, months, totals) are answered by built-in rules first,
so they use no tokens. The agent handles the rest.

1. Understands free wording and replies in the language of the question.
2. Answers only what was asked, in one to three sentences.
3. Looks up results with tools: overview, months, products / channels / categories, problems.
4. Runs a what-if (price, discount, quantity, cost) from the chat.
5. Understands follow-ups such as "and why?" from the last few messages.
6. Rejects an answer with a number that is not in the results.
7. Falls back to the built-in answer when there is no key, an error or a rejected answer.
8. Limits each browser to 30 AI questions an hour.
9. Tells the owner that questions and results are sent to Google Gemini.

## Implementation

| Step | File |
| :--- | :--- |
| Tools, the tool-calling loop, the number check | `backend/ai_agent.py` (new) |
| Route: AI first, built-in answer as fallback, hourly limit | `backend/app.py` |
| Better built-in answer for "which product made a loss?" | `backend/answers.py` |
| History, privacy note, "built-in answer" label | `frontend/src/components/dashboard/ask-page.tsx` |
| Tests with a fake model; live calls switched off in tests | `tests/test_ai_agent.py`, `tests/conftest.py` |

## Settings

The agent is on when `.env` has `GEMINI_API_KEY`. Set `BUSINESSPULSE_ASK_AI=off` to turn it off.

## Not included

Forecasts, net profit, changing prices and sending messages.
