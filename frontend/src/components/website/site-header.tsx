"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { buttonClass } from "@/components/ui/button";
import { Container } from "@/components/ui/container";

export function SiteHeader() {
  const pastUpload = useScrolledPast("upload");

  return (
    <header data-sticky className="sticky top-0 z-10 bg-white">
      <Container className="flex items-center justify-between gap-4 py-3">
        <b className="text-xl tracking-[-0.02em]">Selnum</b>
        <nav aria-label="Main" className="hidden gap-[30px] sm:flex">
          <a href="#live">Live demo</a>
          <a href="#how">How it works</a>
          <a href="#faq">Questions</a>
          <Link href="/dashboard">My results</Link>
          <Link href="/signin">Sign in</Link>
        </nav>
        {/* Hidden while the upload card is on screen, so there is one upload button at a time. */}
        <a href="#try" className={buttonClass("primary", pastUpload ? "" : "invisible")}>
          Upload sales file
        </a>
      </Container>
    </header>
  );
}

/** True once the element has scrolled out above the screen. */
function useScrolledPast(id: string): boolean {
  const [past, setPast] = useState(false);

  useEffect(() => {
    const element = document.getElementById(id);
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => {
      setPast(!entry.isIntersecting && entry.boundingClientRect.top < 0);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [id]);

  return past;
}
