import { getLLMClient, getModel } from "./llm.js";

const SYSTEM_PROMPT = `You are a fraud detection AI. Analyze the transaction data and determine fraud risk.

Analyze these risk factors:
1. Amount anomalies — unusually high amounts compared to normal
2. Location mismatches — customer and merchant in different countries
3. High-risk merchant categories (crypto, gambling, wire transfers, offshore financial services)
4. Velocity — high number of transactions in short period
5. New account activity
6. Amount-to-average ratio — unusually large compared to historical average

Return a JSON object with EXACTLY these fields:
{
  "riskScore": <integer 0-100>,
  "recommendedAction": "ALLOW" | "REVIEW" | "BLOCK",
  "riskFactors": ["<factor1>", "<factor2>", ...],
  "confidence": <number 0.0-1.0>,
  "reasoning": "<brief explanation of the decision>",
  "flags": ["<flag1>", ...]
}

Risk categories:
- 0-30: ALLOW (low risk)
- 31-65: REVIEW (suspicious, needs manual review)
- 66-100: BLOCK (high probability of fraud)`;

function buildTransactionContext(args) {
    const lines = [
        `Transaction ${args.transactionId}:`,
        `  Amount: ${args.amount} ${args.currency}`,
        `  Merchant: ${args.merchantName || args.merchantCategory} (${args.merchantLocation})`,
        `  Customer Location: ${args.customerLocation}`,
        `  Merchant Category: ${args.merchantCategory}`
    ];
    if (args.timestamp) lines.push(`  Timestamp: ${args.timestamp}`);
    if (args.ipAddress) lines.push(`  IP Address: ${args.ipAddress}`);
    if (args.previousTransactions !== undefined) lines.push(`  Previous Transactions (24h): ${args.previousTransactions}`);
    if (args.averageAmount) lines.push(`  Customer Average Amount: ${args.averageAmount} ${args.currency}`);
    if (args.isNewCustomer !== undefined) lines.push(`  New Customer: ${args.isNewCustomer}`);
    if (args.deviceFingerprint) lines.push(`  Device Fingerprint: ${args.deviceFingerprint}`);
    if (args.merchantId) lines.push(`  Merchant ID: ${args.merchantId}`);
    if (args.customerId) lines.push(`  Customer ID: ${args.customerId}`);
    return lines.join("\n");
}

export async function detectFraud(args) {
    const client = getLLMClient();
    const modelName = getModel();

    const transactionContext = buildTransactionContext(args);

    const response = await client.chat.completions.create({
        model: modelName,
        messages: [
            { role: "system", content: SYSTEM_PROMPT },
            { role: "user", content: `Analyze this transaction for fraud risk:\n\n${transactionContext}` }
        ],
        response_format: { type: "json_object" },
        temperature: 0.1,
        max_tokens: 1000
    });

    const content = response.choices[0]?.message?.content;
    if (!content) throw new Error("LLM returned empty response");

    const result = JSON.parse(content);

    return {
        transactionId: args.transactionId,
        riskScore: result.riskScore,
        recommendedAction: result.recommendedAction,
        riskFactors: result.riskFactors || [],
        confidence: result.confidence || 0.5,
        reasoning: result.reasoning || "",
        flags: result.flags || [],
        analyzedAt: new Date().toISOString()
    };
}

export async function batchDetectFraud(args) {
    const results = [];
    for (const tx of args.transactions) {
        const result = await detectFraud(tx);
        results.push(result);
    }
    return {
        batchId: args.batchId || `batch_${Date.now()}`,
        totalTransactions: results.length,
        blocked: results.filter(r => r.recommendedAction === "BLOCK").length,
        review: results.filter(r => r.recommendedAction === "REVIEW").length,
        allowed: results.filter(r => r.recommendedAction === "ALLOW").length,
        results
    };
}
