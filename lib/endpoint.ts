import type { InstanceOut } from "@/lib/api/types";

/* How a student reaches a running lab. Web labs are an address to open, shell
 * labs a command to paste, anything else its address. Null until the lab has
 * somewhere to connect to. */
export function labEndpoint(
  inst: Pick<InstanceOut, "state" | "proto" | "host" | "port">
): { text: string; href: string | null; kind: "web" | "shell" | "address" } | null {
  if (inst.state !== "running" || !inst.host) return null;
  if (inst.proto === "http" || inst.proto === "https") {
    const url = `${inst.proto}://${inst.host}:${inst.port}`;
    return { text: url, href: url, kind: "web" };
  }
  if (inst.proto === "ssh") return { text: `ssh student@${inst.host} -p ${inst.port}`, href: null, kind: "shell" };
  if (inst.proto === "tcp") return { text: `${inst.host}:${inst.port}`, href: null, kind: "address" };
  return { text: `${inst.proto}://${inst.host}:${inst.port}`, href: null, kind: "address" };
}
