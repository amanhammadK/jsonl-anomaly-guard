import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { CallToolRequestSchema, ListToolsRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import { detectFraudSchema, batchDetectFraudSchema } from "./schemas.js";
import { detectFraud, batchDetectFraud } from "./detector.js";

export const SERVER_NAME = "fraud-detection-agent";
export const SERVER_VERSION = "2.0.0";

export const TOOL_DEFINITIONS = [
    {
        name: "detect_fraud",
        description: "Analyze a single transaction for fraud risk using AI — returns risk score (0-100), recommended action (ALLOW/REVIEW/BLOCK), risk factors, confidence, and reasoning.",
        inputSchema: {
            type: "object",
            properties: {
                transactionId: { type: "string", description: "Unique transaction ID" },
                amount: { type: "number", description: "Transaction amount" },
                currency: { type: "string", description: "Currency code (e.g. USD, EUR)" },
                merchantCategory: { type: "string", description: "Merchant category (e.g. retail, crypto, gambling)" },
                merchantName: { type: "string", description: "Merchant name" },
                customerLocation: { type: "string", description: "Customer country" },
                merchantLocation: { type: "string", description: "Merchant country" },
                timestamp: { type: "string", description: "Transaction timestamp (ISO 8601)" },
                ipAddress: { type: "string", description: "Customer IP address" },
                previousTransactions: { type: "number", description: "Transactions by customer in last 24h" },
                averageAmount: { type: "number", description: "Customer's average transaction amount" },
                isNewCustomer: { type: "boolean", description: "Account less than 30 days old" }
            },
            required: ["transactionId", "amount", "currency", "merchantCategory", "customerLocation", "merchantLocation"]
        }
    },
    {
        name: "detect_fraud_batch",
        description: "Analyze multiple transactions for fraud risk in batch. Returns summary statistics plus per-transaction analysis.",
        inputSchema: {
            type: "object",
            properties: {
                transactions: {
                    type: "array",
                    items: { type: "object" },
                    description: "Array of transaction objects (same structure as detect_fraud)"
                },
                batchId: { type: "string", description: "Optional batch identifier" }
            },
            required: ["transactions"]
        }
    }
];

export function createServer() {
    return new Server(
        { name: SERVER_NAME, version: SERVER_VERSION },
        { capabilities: { tools: {} } }
    );
}

export async function handleToolCall(name, args) {
    if (name === "detect_fraud") {
        const parsed = detectFraudSchema.parse(args);
        return await detectFraud(parsed);
    }

    if (name === "detect_fraud_batch") {
        const parsed = batchDetectFraudSchema.parse(args);
        return await batchDetectFraud(parsed);
    }

    throw new Error(`Unknown tool: ${name}`);
}

export function setupServer() {
    const server = createServer();

    server.setRequestHandler(ListToolsRequestSchema, async () => ({
        tools: TOOL_DEFINITIONS
    }));

    server.setRequestHandler(CallToolRequestSchema, async (request) => {
        try {
            const { name, arguments: args } = request.params;
            const result = await handleToolCall(name, args);
            return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
        } catch (error) {
            if (error.name === "ZodError") {
                throw new Error(`Validation Error: ${error.message}`, { cause: error });
            }
            throw error;
        }
    });

    return server;
}

export async function testToolCall(name, args) {
    const result = await handleToolCall(name, args);
    return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
}
