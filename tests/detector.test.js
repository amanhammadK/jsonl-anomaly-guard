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

const { detectFraud, batchDetectFraud } = await import("../src/detector.js");

const validTx = {
    transactionId: "TXN-001",
    amount: 15000,
    currency: "USD",
    merchantCategory: "crypto_exchange",
    merchantName: "CryptoKing",
    customerLocation: "US",
    merchantLocation: "NG",
    timestamp: "2026-07-15T10:30:00Z",
    ipAddress: "192.168.1.1",
    previousTransactions: 0,
    averageAmount: 200,
    isNewCustomer: true
};

describe("Fraud Detector", () => {
    afterEach(() => {
        jest.clearAllMocks();
    });

    it("analyzes a transaction and returns structured risk assessment", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        riskScore: 85,
                        recommendedAction: "BLOCK",
                        riskFactors: ["High-risk merchant category", "Country mismatch", "New customer with large transaction"],
                        confidence: 0.92,
                        reasoning: "High amount to a crypto exchange in a different country from a new customer.",
                        flags: ["HIGH_AMOUNT", "CROSS_BORDER", "NEW_CUSTOMER"]
                    })
                }
            }]
        });

        const result = await detectFraud(validTx);

        expect(result.transactionId).toBe("TXN-001");
        expect(result.riskScore).toBe(85);
        expect(result.recommendedAction).toBe("BLOCK");
        expect(result.riskFactors).toHaveLength(3);
        expect(result.confidence).toBe(0.92);
    });

    it("handles LLM returning empty content", async () => {
        mockCreate.mockResolvedValue({
            choices: [{ message: { content: null } }]
        });

        await expect(detectFraud(validTx)).rejects.toThrow("LLM returned empty response");
    });

    it("handles malformed JSON from LLM", async () => {
        mockCreate.mockResolvedValue({
            choices: [{ message: { content: "not valid json" } }]
        });

        await expect(detectFraud(validTx)).rejects.toThrow(SyntaxError);
    });

    it("handles API errors", async () => {
        mockCreate.mockRejectedValue(new Error("Insufficient quota"));

        await expect(detectFraud(validTx)).rejects.toThrow("Insufficient quota");
    });

    it("classifies low-risk transactions as ALLOW", async () => {
        mockCreate.mockResolvedValue({
            choices: [{
                message: {
                    content: JSON.stringify({
                        riskScore: 10,
                        recommendedAction: "ALLOW",
                        riskFactors: [],
                        confidence: 0.95,
                        reasoning: "Routine transaction, matches customer profile.",
                        flags: []
                    })
                }
            }]
        });

        const result = await detectFraud({
            ...validTx,
            amount: 25,
            merchantCategory: "grocery",
            merchantLocation: "US",
            previousTransactions: 45,
            averageAmount: 30,
            isNewCustomer: false
        });

        expect(result.recommendedAction).toBe("ALLOW");
        expect(result.riskScore).toBeLessThanOrEqual(30);
    });

    it("processes batch transactions", async () => {
        mockCreate
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({
                            riskScore: 85, recommendedAction: "BLOCK", riskFactors: ["High risk"], confidence: 0.9, reasoning: "Fraud pattern", flags: ["FRAUD"]
                        })
                    }
                }]
            })
            .mockResolvedValueOnce({
                choices: [{
                    message: {
                        content: JSON.stringify({
                            riskScore: 10, recommendedAction: "ALLOW", riskFactors: [], confidence: 0.95, reasoning: "Normal transaction", flags: []
                        })
                    }
                }]
            });

        const result = await batchDetectFraud({
            transactions: [validTx, { ...validTx, transactionId: "TXN-002", amount: 30 }]
        });

        expect(result.totalTransactions).toBe(2);
        expect(result.blocked).toBe(1);
        expect(result.allowed).toBe(1);
        expect(result.results).toHaveLength(2);
    });

    it("handles batch with empty array gracefully", async () => {
        const result = await batchDetectFraud({ transactions: [] });
        expect(result.totalTransactions).toBe(0);
        expect(result.results).toHaveLength(0);
    });
});
