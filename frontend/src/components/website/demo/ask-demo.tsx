"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { findSampleAnswer, SAMPLE_ANSWERS } from "@/content/demo";

export function AskDemo() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");

  function ask(text: string) {
    setQuestion(text);
    setAnswer(findSampleAnswer(text));
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    ask(question);
  }

  return (
    <div className="flex max-w-[780px] flex-col gap-[18px]">
      <h3 className="text-2xl">Ask in your own words</h3>
      <form onSubmit={handleSubmit} className="flex flex-wrap gap-2.5">
        <input
          type="text"
          autoComplete="off"
          aria-label="Your question"
          placeholder="Why did my profit fall?"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          className="h-[50px] min-w-0 flex-[1_1_260px] rounded-[10px] border border-field px-3.5 text-lg"
        />
        <Button type="submit">Ask</Button>
      </form>
      <div className="flex flex-wrap gap-2">
        {SAMPLE_ANSWERS.map((item) => (
          <Button key={item.question} variant="soft" className="text-left" onClick={() => ask(item.question)}>
            {item.question}
          </Button>
        ))}
      </div>
      <p aria-live="polite" className="pt-2 text-xl leading-normal">
        {answer}
      </p>
    </div>
  );
}
