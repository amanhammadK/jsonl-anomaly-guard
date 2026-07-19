import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { z } from "zod";
import { run } from "./agent.js";

export const server = new Server(
  { name: "fraud-detection-agent", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler("list_tools", async () => ({
  tools: [
    {
      name: "score_transaction",
      description: "Score a transaction for fraud risk using rules and LLM reasoning",
      inputSchema: {
        type: "object",
        properties: {
          amount: { type: "number", description: "Transaction amount" },
          currency: { type: "string", description: "Currency code" },
          country: { type: "string", description: "Origin country" },
          merchant: { type: "string", description: "Merchant name" },
          history: { type: "string", description: "Prior behavior notes" },
        },
        required: ["amount", "country", "merchant"],
      },
    },
  ],
}));

server.setRequestHandler("call_tool", async (request) => {
  const { name, arguments: args } = request.params;
  if (name === "score_transaction") {
    const result = await run(args);
    return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
  }
  throw new Error("Unknown tool");
});
