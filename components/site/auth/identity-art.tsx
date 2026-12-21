"use client";

import { useRef } from "react";
import { GLYPHS, PATHS } from "../data";
import { C, MONO, SANS, gsap, useGSAP } from "../gsap";
import { ridges } from "./ridges";

/*
 * Create-account artwork: the student's node on the range, assembled as the steps complete.
 * Step 1-2 fill the node, 3 closes the password ring, 4 attaches the passkey, 5 wires the paths.
 */
const CX = 350, CY = 430;
const SPOTS: [number, number][] = [[150, 200], [550, 200], [150, 680], [550, 680]];

export function IdentityArt({ step, name, handle, email, passkey, chosen }: {
  step: number; name: string; handle: string; email: string; passkey: boolean; chosen: number;
}) {
  const scope = useRef<SVGSVGElement>(null);
  const pk = useRef<SVGGElement>(null);
  const masked = email.trim() ? email.trim().replace(/^[^@]*/, (m) => m.slice(0, 1) + "•••") : "school email";

  useGSAP(() => {
    if (pk.current && !pk.current.childElementCount)
      ridges(pk.current, CX + 130, CY - 66, 5, 4.2, "ridge", 9).forEach((p) => { p.style.stroke = C.accent; p.style.strokeWidth = "1.3"; });
    gsap.set(".id-link", { drawSVG: 0 });
    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      gsap.from(".id-node", { opacity: 0, scale: 0.9, transformOrigin: "50% 50%", duration: 1, ease: "expo.out" });
    });
  }, { scope });

  useGSAP(() => {
    const d = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1;
    gsap.to(".id-ring", { opacity: step >= 3 ? 1 : 0, duration: 0.6 * d });
    gsap.to(".id-ring circle", { attr: { stroke: step >= 4 ? C.run : C.line, "stroke-dasharray": step >= 4 ? "1000 0" : "3 7" }, duration: 0.6 * d });
    gsap.to(".id-pk", { opacity: passkey ? 1 : 0, scale: passkey ? 1 : 0.6, transformOrigin: `${CX + 130}px ${CY - 66}px`, duration: 0.6 * d, ease: "back.out(2)" });
    gsap.to(".id-net-label", { opacity: step >= 5 ? 1 : 0, duration: 0.6 * d });
    gsap.to(".id-net", { attr: { stroke: step >= 5 ? C.line : "#1f2430" }, duration: 0.6 * d });
    gsap.to(".id-dot", { attr: { fill: step >= 5 ? C.run : C.prov }, duration: 0.4 * d });
    gsap.utils.toArray<SVGPathElement>(".id-link").forEach((l, i) =>
      gsap.to(l, { drawSVG: step >= 5 ? "100%" : 0, stroke: i === chosen ? C.accent : C.line, duration: 0.9 * d, delay: i * 0.08 * d, ease: "power2.inOut" }));
    gsap.utils.toArray<SVGGElement>(".id-path").forEach((n, i) => {
      gsap.to(n, { opacity: step >= 5 ? 1 : 0, duration: 0.5 * d, delay: (0.3 + i * 0.08) * d });
      gsap.to(n.querySelector("circle"), { attr: { stroke: i === chosen ? C.accent : C.line }, duration: 0.3 * d });
      gsap.to(n.querySelector(".gl"), { attr: { stroke: i === chosen ? C.accent : C.muted }, duration: 0.3 * d });
    });
  }, { scope, dependencies: [step, passkey, chosen] });

  return (
    <svg className="scene" ref={scope} viewBox="0 0 700 900" preserveAspectRatio="xMidYMid slice">
      <rect className="id-net" x="60" y="100" width="580" height="680" rx="24" fill="none" stroke="#1f2430" strokeDasharray="5 6" />
      <text className="id-net-label" x="84" y="130" fontFamily={MONO} fontSize="12" fill={C.faint} opacity="0">range · your labs will run in your section&apos;s network</text>
      {SPOTS.map(([x, y], i) => (
        <path key={i} className="id-link" d={`M${CX} ${CY} C${CX} ${(CY + y) / 2} ${x} ${(CY + y) / 2} ${x} ${y}`} fill="none" stroke={C.line} strokeWidth="1.3" />
      ))}
      <g className="id-ring" opacity="0">
        <circle cx={CX} cy={CY} r="175" fill="none" stroke={C.line} strokeWidth="1.4" strokeDasharray="3 7" />
        <g transform={`translate(${CX - 13} ${CY - 191})`}>
          <rect y="12" width="26" height="20" rx="4" fill={C.ink1} stroke={C.run} strokeWidth="1.6" />
          <path d="M6 12V8a7 7 0 0 1 14 0v4" fill="none" stroke={C.run} strokeWidth="1.6" />
        </g>
        <text x={CX + 26} y={CY - 182} fontFamily={MONO} fontSize="12" fill={C.faint}>fallback password</text>
      </g>
      <g className="id-node">
        <rect x={CX - 130} y={CY - 66} width="260" height="132" rx="18" fill={C.ink2} stroke={C.line} strokeWidth="1.4" />
        <circle className="id-dot" cx={CX + 106} cy={CY - 42} r="5" fill={C.prov} />
        <text x={CX - 104} y={CY - 16} fontFamily={SANS} fontSize="22" fontWeight="600" fill={C.text}>{name.trim() || "Your name"}</text>
        <text x={CX - 104} y={CY + 14} fontFamily={MONO} fontSize="15" fill={C.accent}>@{handle || "handle"}</text>
        <text x={CX - 104} y={CY + 40} fontFamily={MONO} fontSize="12" fill={C.faint}>{masked}</text>
      </g>
      <g className="id-pk" opacity="0">
        <circle cx={CX + 130} cy={CY - 66} r="30" fill={C.ink1} stroke={C.accent} strokeWidth="1.4" />
        <g ref={pk} />
        <text x={CX + 168} y={CY - 62} fontFamily={MONO} fontSize="12" fill={C.faint}>passkey</text>
      </g>
      {PATHS.map((p, i) => {
        const [x, y] = SPOTS[i];
        return (
          <g className="id-path" key={p.key} opacity="0">
            <circle cx={x} cy={y} r="36" fill={C.ink1} stroke={C.line} strokeWidth="1.3" />
            <g className="gl" transform={`translate(${x - 18} ${y - 18}) scale(.75)`} fill="none" stroke={C.muted} strokeWidth="1.6"
              strokeLinecap="round" strokeLinejoin="round" dangerouslySetInnerHTML={{ __html: GLYPHS[p.key] }} />
          </g>
        );
      })}
    </svg>
  );
}
