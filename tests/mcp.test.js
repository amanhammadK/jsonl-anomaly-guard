import { jest } from "@jest/globals";

const mockCreate = jest.fn();

jest.unstable_mockModule("../src/llm.js", () => {
    const mockClient = {
        chat: { completions: { create: mockCreate } }
    };
    return {
        getLLMClient: jest.fn(() => mockClient),
        getModel: jest.fn(() => "gpt-4o-mini")
    };
});

const { testToolCall, TOOL_DEFINITIONS } = await import("../src/mcpServer.js");

describe("Fraud Detection MCP Server", () => {
    afterEach(() => {
        jest.clearAllMocks();
    });

    it("lists available tools", () => {
        expect(TOOL_DEFINITIONS).toHaveLength(2);
        expect(TOOL_DEFINITIONS[0].name).toBe("detect_fraud");
        expect(TOOL_DEFINITIONS[1].name).toBe("detect_fraud_batch");
    });

    it("calls detect_fraud with valid args", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        riskScore: 75,
                        recommendedAction: "BLOCK",
                        riskFactors: ["Suspicious pattern"],
                        confidence: 0.88,
                        reasoning: "High risk detected.",
                        flags: ["SUSPICIOUS"]
                    })
                }
            }]
        });

        const response = await testToolCall("detect_fraud", {
            transactionId: "TXN-001",
            amount: 5000,
            currency: "USD",
            merchantCategory: "wire_transfer",
            customerLocation: "US",
            merchantLocation: "RU"
        });

        expect(response.content[0].type).toBe("text");
        const data = JSON.parse(response.content[0].text);
        expect(data.riskScore).toBe(75);
        expect(data.recommendedAction).toBe("BLOCK");
    });

    it("rejects detect_fraud with missing required fields", async () => {
        await expect(testToolCall("detect_fraud", {
            transactionId: "TXN-001"
        })).rejects.toThrow(/Required/);
    });

    it("rejects detect_fraud with negative amount", async () => {
        await expect(testToolCall("detect_fraud", {
            transactionId: "TXN-001",
            amount: -100,
            currency: "USD",
            merchantCategory: "retail",
            customerLocation: "US",
            merchantLocation: "US"
        })).rejects.toThrow(/positive/);
    });

    it("rejects unknown tool", async () => {
        await expect(testToolCall("unknown_tool", {})).rejects.toThrow("Unknown tool");
    });

    it("calls detect_fraud_batch with valid args", async () => {
        mockCreate
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({
                            riskScore: 90, recommendedAction: "BLOCK", riskFactors: ["High risk"], confidence: 0.95, reasoning: "Fraud", flags: ["FRAUD"]
                        })
                    }
                }]
            })
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({
                            riskScore: 5, recommendedAction: "ALLOW", riskFactors: [], confidence: 0.99, reasoning: "Safe", flags: []
                        })
                    }
                }]
            });

        const response = await testToolCall("detect_fraud_batch", {
            transactions: [
                {
                    transactionId: "T1", amount: 10000, currency: "USD",
                    merchantCategory: "crypto", customerLocation: "US", merchantLocation: "NG"
                },
                {
                    transactionId: "T2", amount: 20, currency: "USD",
                    merchantCategory: "coffee", customerLocation: "US", merchantLocation: "US"
                }
            ]
        });

        const data = JSON.parse(response.content[0].text);
        expect(data.totalTransactions).toBe(2);
        expect(data.blocked).toBe(1);
        expect(data.allowed).toBe(1);
    });
});
