import { proxyRequest } from "@/lib/backend";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  return proxyRequest("/api/integrations/test-discord", { method: "POST", headers: { Authorization: request.headers.get("authorization") || "" } });
}
