import type { Metadata } from "next";
import { DotField } from "@/components/site/dot-field";
import { SiteFooter, SiteHeader } from "@/components/site/site-chrome";
import { Hero } from "@/components/site/landing/hero";
import { Lifecycle } from "@/components/site/landing/lifecycle";
import { Arena, Close, Infra, Paths, Proof } from "@/components/site/landing/sections";

export const metadata: Metadata = {
  title: { absolute: "PalestrIX · Real machines, not slides" },
};

export default function LandingPage() {
  return (
    <>
      <DotField />
      <SiteHeader />
      <main>
        <Hero />
        <div className="spacer" />
        <Lifecycle />
        <div className="spacer" />
        <Proof />
        <div className="spacer" />
        <Paths />
        <div className="spacer" />
        <Arena />
        <div className="spacer" />
        <Infra />
        <Close />
      </main>
      <SiteFooter />
    </>
  );
}
