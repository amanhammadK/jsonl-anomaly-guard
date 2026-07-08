import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { CallToolRequestSchema, ListToolsRequestSchema } from "@modelcontextprotocol/sdk/types.js";
import { detectFraudSchema } from "./schemas.js";

export class FraudDetectionServer {
    constructor() {
        this.server = new Server(
            {
                name: "fraud-detection-agent",
                version: "1.0.0"
            },
            {
                capabilities: {
                    tools: {}
                }
            }
        );

        this.setupHandlers();
    }

    setupHandlers() {
        this.server.setRequestHandler(ListToolsRequestSchema, async () => {
            return {
                tools: [
                    {
                        name: "detect_fraud",
                        description: "Simulate evaluating a transaction for fraud risk.",
                        inputSchema: {
                            type: "object",
                            properties: {
                                transactionId: { type: "string" },
                                amount: { type: "number" },
                                currency: { type: "string" },
                                merchantCategory: { type: "string" },
                                customerLocation: { type: "string" },
                                merchantLocation: { type: "string" }
                            },
                            required: [
                                "transactionId",
                                "amount",
                                "merchantCategory",
                                "customerLocation",
                                "merchantLocation"
                            ]
                        }
                    }
                ]
            };
        });

        this.server.setRequestHandler(CallToolRequestSchema, async (request) => {
            try {
                if (request.params.name === "detect_fraud") {
                    const args = detectFraudSchema.parse(request.params.arguments);

                    let riskScore = 10; // Base score
                    const riskFactors = [];

                    // Rule: Large amount
                    if (args.amount > 10000) {
                        riskScore += 40;
                        riskFactors.push("High transaction amount");
                    }

                    // Rule: Location mismatch
                    if (
                        args.customerLocation.toLowerCase() !== args.merchantLocation.toLowerCase()
                    ) {
                        riskScore += 30;
                        riskFactors.push("Customer and merchant location mismatch");
                    }

                    // Rule: High risk category
                    const highRiskCats = ["crypto", "gambling", "wire transfer"];
                    if (
                        highRiskCats.some((cat) =>
                            args.merchantCategory.toLowerCase().includes(cat)
                        )
                    ) {
                        riskScore += 25;
                        riskFactors.push("High-risk merchant category");
                    }

                    riskScore = Math.min(100, riskScore);

                    const action = riskScore > 75 ? "BLOCK" : riskScore > 40 ? "REVIEW" : "ALLOW";

                    const mockData = {
                        transactionId: args.transactionId,
                        riskScore,
                        recommendedAction: action,
                        riskFactors
                    };

                    return {
                        content: [{ type: "text", text: JSON.stringify(mockData, null, 2) }]
                    };
                }

                throw new Error(`Unknown tool: ${request.params.name}`);
            } catch (error) {
                if (error.name === "ZodError") {
                    throw new Error(`Validation Error: ${error.message}`, { cause: error });
                }
                throw error;
            }
        });
    }

    getServer() {
        return this.server;
    }
}
