import { svgEl } from "../gsap";

/* Fingerprint ridges: broken elliptical arcs, seeded so server and client draw the same print. */
export function ridges(g: Element, cx: number, cy: number, n: number, gap: number, cls = "ridge", seed = 3) {
  let s = seed;
  const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const out: SVGPathElement[] = [];
  for (let i = 0; i < n; i++) {
    const ry = 6 + i * gap, rx = ry * 0.8;
    let a = -Math.PI * (0.55 + rnd() * 0.2);
    const end = Math.PI * (i < 3 ? 1.5 : 1.15 + rnd() * 0.25);
    while (a < end) {
      const b = Math.min(end, a + 0.5 + rnd() * 1.3);
      const p = (t: number) => `${(cx + rx * Math.cos(t)).toFixed(1)} ${(cy + ry * Math.sin(t) * (t > 0 && t < Math.PI ? 1.12 : 1)).toFixed(1)}`;
      let d = `M${p(a)}`;
      for (let t = a + 0.08; t < b; t += 0.08) d += `L${p(t)}`;
      out.push(svgEl("path", { d: d + `L${p(b)}`, class: cls }, g));
      a = b + 0.14 + rnd() * 0.3;
    }
  }
  return out;
}
