// Worker da Cloudflare que roda o Store Copilot num Container.
//
// Por que não um Worker "puro"? Workers só executam JavaScript/WebAssembly com
// pouca memória; o nosso app precisa de Python com bibliotecas nativas
// (onnxruntime para os embeddings) e ~710 MB de RAM. O Container roda a mesma
// imagem Docker do projeto, e este Worker só encaminha as requisições para ela.
//
// Uma instância só (getByName("main")): as conversas e os limites de uso ficam
// em memória no app, então todos os visitantes precisam cair no mesmo container.

import { DurableObject } from "cloudflare:workers";

interface Env {
  STORE_COPILOT: DurableObjectNamespace<StoreCopilotContainer>;
  ANTHROPIC_API_KEY: string; // secret: npx wrangler secret put ANTHROPIC_API_KEY
  DAILY_BUDGET_USD: string;
}

const PORT = 8080;
const INACTIVITY_TIMEOUT_MS = 10 * 60 * 1000; // dorme após 10 min sem uso (não cobra parado)

export class StoreCopilotContainer extends DurableObject<Env> {
  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
  }

  async fetch(request: Request): Promise<Response> {
    const container = this.ctx.container!;

    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "basic", // 1 GiB: o app usa ~710 MB. Se faltar memória, troque por "standard-1".
        enableInternet: true, // precisa sair para a internet para chamar a API do Claude
        env: {
          PORT: String(PORT),
          ANTHROPIC_API_KEY: this.env.ANTHROPIC_API_KEY,
          DAILY_BUDGET_USD: this.env.DAILY_BUDGET_USD ?? "1.00",
        },
      });
      this.ctx.waitUntil(
        container.monitor().catch((err: unknown) => console.error("container saiu:", err)),
      );
    }
    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);

    const port = container.getTcpPort(PORT);
    // start() volta antes do app estar pronto: espera o /api/health responder (até ~20 s).
    for (let i = 0; i < 100; i++) {
      try {
        const health = await port.fetch("http://container/api/health", { signal: AbortSignal.timeout(1000) });
        if (health.ok) break;
      } catch {
        // ainda subindo
      }
      await new Promise((resolve) => setTimeout(resolve, 200));
    }

    const url = new URL(request.url);
    const forwarded = new Request(`http://container${url.pathname}${url.search}`, request);
    // O app limita perguntas por IP; repassa o IP real do visitante.
    forwarded.headers.set("x-forwarded-for", request.headers.get("cf-connecting-ip") ?? "");
    return port.fetch(forwarded);
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    return env.STORE_COPILOT.getByName("main").fetch(request);
  },
};
