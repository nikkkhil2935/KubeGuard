import { proxyRequest } from "@/lib/backend";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  return proxyRequest("/api/actions/crash", { method: "POST", headers: { Authorization: request.headers.get("authorization") || "" } });
}
