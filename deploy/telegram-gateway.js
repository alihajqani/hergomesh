// Cloudflare Worker: the way to Telegram for a server that cannot reach api.telegram.org.
// Not a public proxy: it needs the secret, and passes only the calls of this bot. Set GATEWAY_SECRET as a
// Secret of the Worker, and keep Workers Logs off: the address of a request contains the bot's token.
const METHODS = new Set([
  "answerCallbackQuery", "answerInlineQuery", "editMessageMedia", "editMessageText", "getChatMember", "getMe",
  "getUpdates", "sendDice", "sendDocument", "sendMessage", "sendPhoto", "setChatMenuButton", "setChatPermissions", "setMyCommands",
]);
const CALL = /^\/bot[\w:-]+\/(\w+)$/;

export default {
  async fetch(request, env) {
    const secret = env.GATEWAY_SECRET;
    if (!secret || request.headers.get("x-gateway-secret") !== secret) {
      return new Response("Unauthorized", { status: 401 });
    }
    const { pathname: path } = new URL(request.url);
    if (request.method !== "POST" || !METHODS.has(CALL.exec(path)?.[1])) {
      return new Response("Not found", { status: 404 });
    }
    let answer;
    try {
      answer = await fetch(`https://api.telegram.org${path}`, {
        method: "POST",
        headers: { "content-type": request.headers.get("content-type") ?? "application/json" },
        body: request.body,
        duplex: "half",
        redirect: "manual",
        cache: "no-store",
      });
    } catch {
      // In the form of Telegram, so that the bot tries again. The error itself may name the token.
      return Response.json({ ok: false, error_code: 502, description: "Bad Gateway: no answer from Telegram" },
                           { status: 502 });
    }
    const reply = new Response(answer.body, answer);
    reply.headers.set("cache-control", "no-store");
    return reply;
  },
};
